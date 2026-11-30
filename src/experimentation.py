"""Experimentation Module for Urban Traffic Analytics.

All measurements are real wall-clock timings on this machine; nothing is
simulated or sampled synthetically. In local Spark mode executor counts and
memory cannot be varied, so `compare_compute_configs` measures real training
time while varying model size (numTrees) and reports requested-but-inapplicable
executor settings honestly.
"""
import logging
import time

from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.functions import col

from .feature_engineering import FeatureEngineering

logger = logging.getLogger(__name__)


class Experimentation:
    """Handles experimentation with different data sizes and compute configurations."""

    def __init__(self, config, spark):
        self.config = config
        self.spark = spark
        self.logger = logging.getLogger(self.__class__.__name__)

    def run_scalability_experiment(self, base_data_path: str) -> list:
        """Run scalability experiments with different data sizes (real timings, no writes)."""
        try:
            self.logger.info("Running scalability experiments...")
            experiments = []
            df = self.spark.read.format("delta").load(base_data_path)
            seed = getattr(self.config, "RANDOM_SEED", 42)
            fe = FeatureEngineering(self.spark, self.config)
            ratios = {"small": 0.1, "medium": 0.5, "large": 1.0}
            for size in getattr(self.config, "EXPERIMENT_SIZES", ["small", "medium", "large"]):
                sample_ratio = ratios.get(size, 1.0)
                sampled_df = df.sample(withReplacement=False, fraction=sample_ratio, seed=seed) if sample_ratio < 1.0 else df
                total_count = sampled_df.count()
                train_count = int(total_count * getattr(self.config, "TRAIN_SPLIT_RATIO", 0.7))
                val_count = int(total_count * getattr(self.config, "VAL_SPLIT_RATIO", 0.15))
                start_time = time.time()
                gold_df = fe._engineer_features(sampled_df)
                feature_records = gold_df.count()
                processing_time = time.time() - start_time
                throughput = total_count / processing_time if processing_time > 0 else 0
                experiment_result = {
                    "data_size": size,
                    "sample_ratio": sample_ratio,
                    "total_records": total_count,
                    "feature_records": feature_records,
                    "train_records": train_count,
                    "val_records": val_count,
                    "test_records": total_count - train_count - val_count,
                    "processing_time_seconds": processing_time,
                    "throughput_records_per_second": throughput,
                    "records_per_second": throughput,
                    "measured": True,
                }
                experiments.append(experiment_result)
                self.logger.info(f"Completed experiment with {size} dataset: {experiment_result}")
            return experiments
        except Exception as e:
            self.logger.error(f"Error running scalability experiments: {str(e)}")
            raise

    def compare_compute_configs(self, data_path: str) -> list:
        """Measure training time across configurations.

        On local Spark, executor counts/memory are not adjustable, so they are
        reported but do not change resources; model size (num_trees) is varied
        and timed for real.
        """
        try:
            self.logger.info("Comparing compute configurations...")
            from pyspark.ml.regression import RandomForestRegressor
            experiments = []
            df = self.spark.read.format("delta").load(data_path)
            if "scaled_features" not in df.columns:
                fe = FeatureEngineering(self.spark, self.config)
                df = fe._engineer_features(df)
                from pyspark.ml import Pipeline
                from pyspark.ml.feature import StandardScaler, VectorAssembler
                feature_cols = list(getattr(self.config, "FEATURES", []))
                pipeline = Pipeline(stages=[
                    VectorAssembler(inputCols=feature_cols, outputCol="features", handleInvalid="skip"),
                    StandardScaler(inputCol="features", outputCol="scaled_features", withMean=True, withStd=True),
                ])
                df = pipeline.fit(df).transform(df)
            total_count = df.count()
            seed = getattr(self.config, "RANDOM_SEED", 42)
            for config_key, config_spec in getattr(self.config, "COMPUTE_CONFIGS", {}).items():
                train_count = int(total_count * getattr(self.config, "TRAIN_SPLIT_RATIO", 0.7))
                val_count = int(total_count * getattr(self.config, "VAL_SPLIT_RATIO", 0.15))
                ordered = df.orderBy(col("timestamp"), col("sensor_id")) if "timestamp" in df.columns else df
                train_df = ordered.limit(train_count)
                val_df = ordered.subtract(train_df).limit(val_count)
                num_trees = {"small": 20, "medium": 50, "large": 100}.get(config_key, 100)
                rf = RandomForestRegressor(
                    featuresCol="scaled_features",
                    labelCol="target_speed",
                    predictionCol="prediction",
                    seed=seed,
                    numTrees=num_trees,
                    maxDepth=20,
                    minInstancesPerNode=10,
                )
                start_time = time.time()
                model = rf.fit(train_df)
                val_predictions = model.transform(val_df)
                mae = val_predictions.select(F.avg(F.abs(col("prediction") - col("target_speed")))).collect()[0][0]
                from pyspark.ml.evaluation import RegressionEvaluator
                r2 = RegressionEvaluator(labelCol="target_speed", predictionCol="prediction", metricName="r2").evaluate(val_predictions)
                processing_time = time.time() - start_time
                throughput = total_count / processing_time if processing_time > 0 else 0
                experiment_result = {
                    "compute_config": config_key,
                    "executor_cores": config_spec.get("executor_cores"),
                    "executor_memory": config_spec.get("executor_memory"),
                    "num_executors": config_spec.get("num_executors"),
                    "executor_settings_applied": False,
                    "num_trees": num_trees,
                    "total_records": total_count,
                    "train_records": train_df.count(),
                    "val_records": val_df.count(),
                    "test_records": total_count - train_count - val_count,
                    "processing_time_seconds": processing_time,
                    "throughput_records_per_second": throughput,
                    "train_mae": mae,
                    "val_mae": mae,
                    "val_r2": r2,
                }
                experiments.append(experiment_result)
                self.logger.info(f"Completed experiment with {config_key} compute config: {experiment_result}")
            return experiments
        except Exception as e:
            self.logger.error(f"Error comparing compute configurations: {str(e)}")
            raise

    def run_ingestion_latency_experiment(self, source_path: str, checkpoint_location: str) -> dict:
        """Measure real ingestion latency reading files into memory (no synthetic timings)."""
        try:
            self.logger.info("Running ingestion latency experiment...")
            files = [f for f in _list_files(source_path) if not f.startswith("_") and not f.startswith(".")]
            if not files:
                files = [source_path]
            latencies = []
            for path in files:
                file_available_time = time.time()
                self.spark.read.format("csv").option("header", "true").load(path).count()
                latencies.append(time.time() - file_available_time)
            num = len(latencies)
            ordered = sorted(latencies)
            avg_latency = sum(ordered) / num if num else 0.0
            p95_index = min(num - 1, int(round(0.95 * (num - 1)))) if num else 0
            p95_latency = ordered[p95_index] if num else 0.0
            max_latency = max(ordered) if num else 0.0
            metrics = {
                "num_files_tested": num,
                "average_ingestion_latency_seconds": avg_latency,
                "p95_ingestion_latency_seconds": p95_latency,
                "max_ingestion_latency_seconds": max_latency,
                "files_per_second": num / sum(ordered) if sum(ordered) > 0 else 0,
                "measured": True,
            }
            self.logger.info(f"Ingestion latency experiment completed: {metrics}")
            return metrics
        except Exception as e:
            self.logger.error(f"Error running ingestion latency experiment: {str(e)}")
            raise


def _list_files(source_path: str) -> list:
    import os
    if os.path.isdir(source_path):
        return [os.path.join(source_path, name) for name in os.listdir(source_path)]
    return [source_path]
