"""Data Cleaning Module for Urban Traffic Analytics."""
import logging

from pyspark.sql import SparkSession
from pyspark.sql.functions import col, expr, lit, max as spark_max, min as spark_min

from .spark_session import layer_path

# Set up logging
logger = logging.getLogger(__name__)


class DataCleaning:
    """
    Handles data cleaning and validation to create the Silver layer.
    """

    def __init__(self, spark: object, config: object):
        self.spark = spark
        self.config = config
        self.logger = logging.getLogger(self.__class__.__name__)

    def create_silver_layer(self, bronze_df) -> object:
        """Create Silver layer from Bronze data with cleaning and validation."""
        try:
            self.logger.info("Creating Silver layer from Bronze data...")
            source_cols = [c for c in [
                "timestamp", "sensor_id", "speed", "ingested_at", "source_file", "dataset_source"
            ] if c in bronze_df.columns]
            silver_df = bronze_df.select(*[col(c) for c in source_cols])
            initial_count = silver_df.count()
            quality = getattr(self.config, "QUALITY_THRESHOLDS", {"min_speed": 0, "max_speed": 200})
            min_speed = quality.get("min_speed", 0)
            max_speed = quality.get("max_speed", 200)
            silver_df = silver_df.filter(col("speed").isNotNull())
            silver_df = silver_df.filter((col("speed") >= min_speed) & (col("speed") <= max_speed))
            silver_df = silver_df.dropDuplicates(["sensor_id", "timestamp"])
            silver_df = silver_df.withColumn(
                "data_quality_flag",
                expr("CASE WHEN speed IS NULL THEN 'missing' "
                     "WHEN speed <= 0 OR speed > 200 THEN 'suspicious' "
                     "ELSE 'valid' END")
            )
            dataset = getattr(self.config, "PRIMARY_DATASET", "METR-LA")
            silver_path = layer_path("silver", dataset)
            silver_df.write.format("delta").mode("overwrite").save(silver_path)
            total_records = silver_df.count()
            valid_records = silver_df.filter(col("data_quality_flag") == "valid").count()
            suspicious_records = silver_df.filter(col("data_quality_flag") == "suspicious").count()
            missing_records = silver_df.filter(col("data_quality_flag") == "missing").count()
            self.logger.info(f"Silver layer created at {silver_path}")
            self.logger.info(f"Silver records: {total_records} (from {initial_count} bronze)")
            self.logger.info(f"Quality distribution: {valid_records} valid, {suspicious_records} suspicious, {missing_records} missing")
            return silver_df
        except Exception as e:
            self.logger.error(f"Error creating Silver layer: {str(e)}")
            raise

    def validate_silver_quality(self, silver_df) -> dict:
        """Validate the quality of the Silver layer data."""
        try:
            self.logger.info("Validating Silver layer quality...")
            total_records = silver_df.count()
            metrics = {
                "total_records": total_records,
                "sensor_count": silver_df.select("sensor_id").distinct().count(),
                "timestamp_range": {},
                "missing_values": {},
                "duplicate_records": {},
                "quality_flags": {},
                "data_distribution": {}
            }
            bounds = silver_df.agg(spark_min(col("timestamp")), spark_max(col("timestamp"))).collect()[0]
            min_timestamp, max_timestamp = bounds[0], bounds[1]
            duration_hours = None
            if min_timestamp is not None and max_timestamp is not None:
                try:
                    duration_hours = (max_timestamp - min_timestamp).total_seconds() / 3600
                except (TypeError, AttributeError):
                    duration_hours = None
            metrics["timestamp_range"] = {
                "min": str(min_timestamp),
                "max": str(max_timestamp),
                "duration_hours": duration_hours
            }
            for col_name in ["sensor_id", "timestamp", "speed", "data_quality_flag"]:
                null_count = silver_df.filter(col(col_name).isNull()).count()
                if null_count > 0:
                    metrics["missing_values"][col_name] = {
                        "count": null_count,
                        "percentage": (null_count / total_records) * 100 if total_records else 0
                    }
            duplicates = silver_df.subtract(silver_df.dropDuplicates(["sensor_id", "timestamp"])).count()
            metrics["duplicate_records"] = {
                "count": duplicates,
                "percentage": (duplicates / total_records) * 100 if total_records else 0
            }
            quality_counts = silver_df.groupBy("data_quality_flag").count().collect()
            for row in quality_counts:
                metrics["quality_flags"][row["data_quality_flag"]] = row["count"]
            speed_stats = silver_df.groupBy("data_quality_flag").agg(
                spark_min(col("speed")).alias("min_speed"),
                spark_max(col("speed")).alias("max_speed"),
                expr("avg(speed)").alias("mean_speed"),
                expr("stddev(speed)").alias("std_speed"),
            ).collect()
            for row in speed_stats:
                metrics["data_distribution"][row["data_quality_flag"]] = {
                    "min": row["min_speed"],
                    "max": row["max_speed"],
                    "mean": row["mean_speed"],
                    "std": row["std_speed"]
                }
            self.logger.info("Silver layer quality validation completed")
            return metrics
        except Exception as e:
            self.logger.error(f"Error validating Silver layer: {str(e)}")
            raise
