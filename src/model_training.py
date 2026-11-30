"""Model Training Module for Urban Traffic Analytics."""
import logging
import time

from pyspark.ml.evaluation import RegressionEvaluator
from pyspark.ml.regression import RandomForestRegressor
from pyspark.sql import functions as F
from pyspark.sql.functions import col

# Set up logging
logger = logging.getLogger(__name__)


class ModelTraining:
    """Handles model training and evaluation."""

    def __init__(self, config):
        self.config = config
        self.logger = logging.getLogger(self.__class__.__name__)

    def train_random_forest(self, train_df, val_df):
        """Train Random Forest model and evaluate performance."""
        try:
            self.logger.info("Training Random Forest model...")
            rf = RandomForestRegressor(
                featuresCol="scaled_features",
                labelCol="target_speed",
                predictionCol="prediction",
                seed=getattr(self.config, "RANDOM_SEED", 42),
                numTrees=100,
                maxDepth=20,
                minInstancesPerNode=10
            )
            start_time = time.time()
            rf_model = rf.fit(train_df)
            training_time = time.time() - start_time
            train_predictions = rf_model.transform(train_df)
            val_predictions = rf_model.transform(val_df)
            train_metrics = self._calculate_metrics(train_predictions, "train")
            val_metrics = self._calculate_metrics(val_predictions, "validation")
            self.logger.info(f"Training completed in {training_time:.2f} seconds")
            self.logger.info(f"Training MAE: {train_metrics['mae']:.4f}")
            self.logger.info(f"Validation MAE: {val_metrics['mae']:.4f}")
            return rf_model, train_metrics, val_metrics
        except Exception as e:
            self.logger.error(f"Error training Random Forest model: {str(e)}")
            raise

    def _calculate_metrics(self, predictions, dataset_name):
        """Calculate evaluation metrics for predictions."""
        try:
            total_records = predictions.count()
            agg = predictions.agg(
                F.avg(F.abs(col("prediction") - col("target_speed"))).alias("mae"),
                F.sqrt(F.avg(F.pow(col("prediction") - col("target_speed"), 2))).alias("rmse"),
                (F.avg(F.abs((col("prediction") - col("target_speed")) / col("target_speed"))) * 100).alias("mape"),
                F.avg(col("target_speed")).alias("mean_actual"),
                F.avg(col("prediction")).alias("mean_predicted"),
                F.stddev(col("target_speed")).alias("std_actual"),
                F.stddev(col("prediction")).alias("std_predicted"),
            ).collect()[0]
            mae = agg["mae"]
            rmse = agg["rmse"]
            try:
                r2 = RegressionEvaluator(
                    labelCol="target_speed", predictionCol="prediction", metricName="r2"
                ).evaluate(predictions)
            except Exception:
                mean_actual = agg["mean_actual"] or 0
                ss_tot = predictions.agg(F.sum(F.pow(col("target_speed") - mean_actual, 2))).collect()[0][0]
                ss_res = (rmse ** 2) * total_records if rmse is not None else None
                r2 = (1.0 - ss_res / ss_tot) if (ss_tot and ss_res is not None) else None
            return {
                "dataset": dataset_name,
                "total_records": total_records,
                "mae": float(mae) if mae is not None else None,
                "rmse": float(rmse) if rmse is not None else None,
                "mape": float(agg["mape"]) if agg["mape"] is not None else None,
                "r2": float(r2) if r2 is not None else None,
                "mean_actual": float(agg["mean_actual"]) if agg["mean_actual"] is not None else None,
                "mean_predicted": float(agg["mean_predicted"]) if agg["mean_predicted"] is not None else None,
                "std_actual": float(agg["std_actual"]) if agg["std_actual"] is not None else None,
                "std_predicted": float(agg["std_predicted"]) if agg["std_predicted"] is not None else None
            }
        except Exception as e:
            self.logger.error(f"Error calculating metrics: {str(e)}")
            raise

    def persistence_baseline(self, val_df):
        """Create and evaluate a persistence baseline model (speed at t-15 -> t+15)."""
        try:
            self.logger.info("Creating persistence baseline...")
            baseline_predictions = val_df.withColumn("prediction", col("speed_lag_15"))
            baseline_metrics = self._calculate_metrics(baseline_predictions, "baseline")
            self.logger.info(f"Baseline MAE: {baseline_metrics['mae']:.4f}")
            self.logger.info(f"Baseline R2: {baseline_metrics['r2']:.4f}")
            return baseline_predictions, baseline_metrics
        except Exception as e:
            self.logger.error(f"Error creating persistence baseline: {str(e)}")
            raise
