"""Urban Traffic Analytics - main pipeline orchestration.

Runs the full research pipeline on local Spark + Delta Lake:
    Bronze (raw CSV ingestion) -> Silver (cleaned) -> Gold (engineered features)
    -> Random Forest (15-min-ahead speed) vs persistence baseline
    -> chronological train/validation/test evaluation
    -> scalability measurement (real timings, no writes)
and writes:
    traffic_analytics_report.json  (project root; consumed by backend.main)
    predictions_sample.json        (project root; up to 2000 test predictions)

Run from anywhere:
    python -m src.main
"""
import json
import logging
import os
import sys
import time
from datetime import datetime

from pyspark.sql.functions import col

# Project root = parent of this file's directory (.../src/main.py -> .../<root>)
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(PROJECT_ROOT, "src")
for _p in (PROJECT_ROOT, SRC_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from src.spark_session import create_spark_session, data_root  # noqa: E402
from src.traffic_analytics_config import TrafficAnalyticsConfig  # noqa: E402
from src.ingestion import DataIngestion  # noqa: E402
from src.cleaning import DataCleaning  # noqa: E402
from src.feature_engineering import FeatureEngineering  # noqa: E402
from src.model_training import ModelTraining  # noqa: E402

logger = logging.getLogger(__name__)

REPORT_PATH = os.path.join(PROJECT_ROOT, "traffic_analytics_report.json")
PREDICTIONS_PATH = os.path.join(PROJECT_ROOT, "predictions_sample.json")


def _fmt_ts(value) -> str:
    if value is None:
        return None
    try:
        return value.strftime("%Y-%m-%d %H:%M:%S")
    except AttributeError:
        return str(value)


def main() -> dict:
    """Run the complete Urban Traffic Analytics pipeline. Returns the report dict."""
    os.chdir(PROJECT_ROOT)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logger.info("Urban Traffic Analytics pipeline starting (project_root=%s)", PROJECT_ROOT)

    cfg = TrafficAnalyticsConfig()
    dataset = getattr(cfg, "PRIMARY_DATASET", "METR-LA")
    spark = create_spark_session(
        getattr(cfg, "APP_NAME", "UrbanTrafficAnalytics"),
        getattr(cfg, "MASTER", "local[*]"),
    )

    try:
        data_root_dir = data_root()
        raw_csv = os.path.join(PROJECT_ROOT, data_root_dir, "raw", f"{dataset}.csv")
        if not os.path.exists(raw_csv):
            raw_csv = os.path.join(data_root_dir, "raw", f"{dataset}.csv")
        if not os.path.exists(raw_csv):
            raise FileNotFoundError(f"Raw dataset not found: {raw_csv}")

        # ---- Bronze ----
        ingestion = DataIngestion(spark, cfg)
        t0 = time.time()
        bronze_df = ingestion.load_metr_la_data(raw_csv)
        ingestion_seconds = time.time() - t0
        data_summary = ingestion.validate_data_quality(bronze_df)

        # ---- Silver ----
        cleaning = DataCleaning(spark, cfg)
        silver_df = cleaning.create_silver_layer(bronze_df)
        silver_quality = cleaning.validate_silver_quality(silver_df)

        # ---- Gold ----
        fe = FeatureEngineering(spark, cfg)
        gold_start = time.time()
        train_df, val_df, test_df = fe.create_gold_layer(silver_df, is_training=True)
        gold_seconds = time.time() - gold_start
        gold_count = train_df.count() + val_df.count() + test_df.count()

        # ---- Feature vectors (scaler fit on train, applied to val/test) ----
        train_scaled, scaler_pipeline = fe.create_feature_vector(train_df)
        val_scaled = scaler_pipeline.transform(val_df)
        test_scaled = scaler_pipeline.transform(test_df)

        # ---- Model ----
        mt = ModelTraining(cfg)
        rf_model, train_metrics, val_metrics = mt.train_random_forest(train_scaled, val_scaled)
        test_predictions = rf_model.transform(test_scaled)
        test_metrics = mt._calculate_metrics(test_predictions, "test")
        baseline_predictions, baseline_metrics = mt.persistence_baseline(test_scaled)

        # ---- Predictions sample ----
        pred_rows = (
            test_predictions.select(
                col("timestamp"), col("sensor_id"), col("target_speed"), col("prediction")
            ).limit(2000).collect()
        )
        predictions = [
            {
                "timestamp": _fmt_ts(row["timestamp"]),
                "sensor_id": row["sensor_id"],
                "actual": float(row["target_speed"]) if row["target_speed"] is not None else None,
                "predicted": float(row["prediction"]) if row["prediction"] is not None else None,
            }
            for row in pred_rows
        ]
        predictions_doc = {
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "count": len(predictions),
            "predictions": predictions,
        }
        with open(PREDICTIONS_PATH, "w", encoding="utf-8") as f:
            json.dump(predictions_doc, f, indent=2)

        # ---- Honest scalability measurement (real timing, no Delta writes) ----
        scalability_results = _measure_scalability(fe, silver_df, cfg)

        train_count = train_df.count()
        val_count = val_df.count()
        test_count = test_df.count()

        report = {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "dataset": dataset,
            "data_summary": data_summary,
            "silver_quality": silver_quality,
            "gold_summary": {
                "total_records": gold_count,
                "train_records": train_count,
                "val_records": val_count,
                "test_records": test_count,
                "feature_engineering_seconds": gold_seconds,
            },
            "model_performance": {
                "random_forest": {
                    "train_mae": train_metrics["mae"],
                    "val_mae": val_metrics["mae"],
                    "val_r2": val_metrics["r2"],
                    "test_mae": test_metrics["mae"],
                    "test_rmse": test_metrics["rmse"],
                    "test_r2": test_metrics["r2"],
                    "test_mape": test_metrics["mape"],
                },
                "persistence_baseline": {
                    "mae": baseline_metrics["mae"],
                    "rmse": baseline_metrics["rmse"],
                    "r2": baseline_metrics["r2"],
                },
            },
            "scalability_results": scalability_results,
            "compute_results": [],
            "compute_results_note": (
                "Local Spark mode cannot vary executor counts/memory; no synthetic "
                "compute-configuration results are reported. Use UTA_SPARK_MODE=databricks "
                "to benchmark cluster compute configurations."
            ),
            "ingestion_results": {
                "num_files_tested": 1,
                "average_ingestion_latency_seconds": ingestion_seconds,
                "p95_ingestion_latency_seconds": ingestion_seconds,
                "max_ingestion_latency_seconds": ingestion_seconds,
                "files_per_second": (1.0 / ingestion_seconds) if ingestion_seconds > 0 else 0,
                "measured": True,
            },
        }
        with open(REPORT_PATH, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)

        logger.info("Pipeline complete. Report -> %s ; Predictions -> %s", REPORT_PATH, PREDICTIONS_PATH)
        logger.info(
            "RF test_mae=%.4f test_r2=%.4f | persistence mae=%.4f r2=%.4f",
            test_metrics["mae"] or float("nan"), test_metrics["r2"] or float("nan"),
            baseline_metrics["mae"] or float("nan"), baseline_metrics["r2"] or float("nan"),
        )
        return report
    finally:
        spark.stop()


def _measure_scalability(fe: FeatureEngineering, silver_df, cfg) -> list:
    """Real wall-clock timing of feature engineering on subsets; no Delta writes."""
    results = []
    sizes = list(getattr(cfg, "EXPERIMENT_SIZES", ["small", "medium", "large"]))
    ratios = {"small": 0.1, "medium": 0.5, "large": 1.0}
    seed = getattr(cfg, "RANDOM_SEED", 42)
    for size in sizes:
        ratio = ratios.get(size, 1.0)
        sampled = silver_df.sample(withReplacement=False, fraction=ratio, seed=seed) if ratio < 1.0 else silver_df
        t0 = time.time()
        featured = fe._engineer_features(sampled)
        feature_count = featured.count()
        processing_time = time.time() - t0
        throughput = feature_count / processing_time if processing_time > 0 else 0
        results.append({
            "data_size": size,
            "sample_ratio": ratio,
            "total_records": sampled.count(),
            "feature_records": feature_count,
            "processing_time_seconds": processing_time,
            "throughput_records_per_second": throughput,
            "records_per_second": throughput,
            "measured": True,
        })
    return results


if __name__ == "__main__":
    main()
