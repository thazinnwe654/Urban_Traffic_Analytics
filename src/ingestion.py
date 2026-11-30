"""Data Ingestion Module for Urban Traffic Analytics (METR-LA / PEMS-BAY / Myanmar)."""
import logging
import os

from pyspark.sql import SparkSession
from pyspark.sql.functions import col, expr, lit
from pyspark.sql.types import (
    DoubleType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)

from .spark_session import layer_path
from .traffic_analytics_config import TrafficAnalyticsConfig

# Set up logging
logger = logging.getLogger(__name__)


class DataIngestion:
    """
    Handles data ingestion from various sources into the Bronze layer.
    Supports METR-LA, PEMS-BAY, and Myanmar traffic datasets.
    """

    def __init__(self, spark: object, config: object):
        self.spark = spark
        self.config = config
        self.logger = logging.getLogger(self.__class__.__name__)

    def _bronze_path(self, dataset: str) -> str:
        return layer_path("bronze", dataset)

    def load_metr_la_data(self, file_path: str):
        """Load METR-LA dataset from CSV file into the Bronze layer."""
        try:
            self.logger.info(f"Loading METR-LA data from {file_path}")
            schema = StructType([
                StructField("timestamp", StringType(), True),
                StructField("sensor_id", StringType(), True),
                StructField("speed", DoubleType(), True)
            ])
            df = self.spark.read \
                .option("header", "true") \
                .option("inferSchema", "false") \
                .schema(schema) \
                .csv(file_path)
            df = df.withColumn("timestamp", col("timestamp").cast(TimestampType()))
            df = df.withColumn("ingested_at", expr("current_timestamp()"))
            df = df.withColumn("source_file", lit(os.path.basename(file_path)))
            df = df.withColumn("dataset_source", lit(getattr(self.config, "PRIMARY_DATASET", "METR-LA")))
            bronze_path = self._bronze_path(getattr(self.config, "PRIMARY_DATASET", "METR-LA"))
            df.write.format("delta").mode("overwrite").save(bronze_path)
            self.logger.info(f"Data loaded to Bronze layer at {bronze_path}")
            self.logger.info(f"Total records: {df.count()}")
            return df
        except Exception as e:
            self.logger.error(f"Error loading METR-LA data: {str(e)}")
            raise

    def load_pems_bay_data(self, file_path: str):
        """Load PEMS-BAY dataset from CSV file."""
        try:
            self.logger.info(f"Loading PEMS-BAY data from {file_path}")
            schema = StructType([
                StructField("timestamp", StringType(), True),
                StructField("sensor_id", StringType(), True),
                StructField("speed", DoubleType(), True),
                StructField("traffic_volume", DoubleType(), True),
                StructField("occupancy", DoubleType(), True)
            ])
            df = self.spark.read \
                .option("header", "true") \
                .option("inferSchema", "false") \
                .schema(schema) \
                .csv(file_path)
            df = df.withColumn("timestamp", col("timestamp").cast(TimestampType()))
            df = df.withColumn("ingested_at", expr("current_timestamp()"))
            df = df.withColumn("source_file", lit(os.path.basename(file_path)))
            df = df.withColumn("dataset_source", lit("PEMS-BAY"))
            bronze_path = self._bronze_path("PEMS-BAY")
            df.write.format("delta").mode("overwrite").save(bronze_path)
            self.logger.info(f"PEMS-BAY data loaded to Bronze layer at {bronze_path}")
            self.logger.info(f"Total records: {df.count()}")
            return df
        except Exception as e:
            self.logger.error(f"Error loading PEMS-BAY data: {str(e)}")
            raise

    def load_myanmar_traffic_data(self, file_path: str):
        """Load Myanmar traffic dataset from CSV file."""
        try:
            self.logger.info(f"Loading Myanmar traffic data from {file_path}")
            schema = StructType([
                StructField("timestamp", StringType(), True),
                StructField("sensor_id", StringType(), True),
                StructField("speed", DoubleType(), True),
                StructField("volume", DoubleType(), True),
                StructField("location", StringType(), True),
                StructField("weather_conditions", StringType(), True),
                StructField("direction", StringType(), True),
                StructField("is_weekend", IntegerType(), True)
            ])
            df = self.spark.read \
                .option("header", "true") \
                .option("inferSchema", "false") \
                .schema(schema) \
                .csv(file_path)
            df = df.withColumn("timestamp", col("timestamp").cast(TimestampType()))
            df = df.withColumn("ingested_at", expr("current_timestamp()"))
            df = df.withColumn("source_file", lit(os.path.basename(file_path)))
            df = df.withColumn("dataset_source", lit("MYANMAR"))
            df = df.withColumn("road_type", expr(
                "CASE WHEN volume > 2000 THEN 'highway' "
                "WHEN volume > 500 THEN 'arterial' "
                "ELSE 'residential' END"
            ))
            df = df.withColumn("data_quality_flag",
                expr("CASE WHEN speed <= 0 OR speed > 200 THEN 'suspicious' "
                       "ELSE 'valid' END"))
            bronze_path = self._bronze_path("MYANMAR_TRAFFIC")
            df.write.format("delta").mode("overwrite").save(bronze_path)
            self.logger.info(f"Myanmar traffic data loaded to Bronze layer at {bronze_path}")
            self.logger.info(f"Total records: {df.count()}")
            self.logger.info(f"Unique sensors: {df.select('sensor_id').distinct().count()}")
            return df
        except Exception as e:
            self.logger.error(f"Error loading Myanmar traffic data: {str(e)}")
            raise

    def validate_data_quality(self, df) -> dict:
        """Validate data quality of the loaded data."""
        try:
            self.logger.info("Validating data quality...")
            total_records = df.count()
            time_column = getattr(self.config, "TIME_COLUMN", "timestamp")
            sensor_column = getattr(self.config, "SENSOR_COLUMN", "sensor_id")
            metrics = {
                "total_records": total_records,
                "missing_values": {},
                "duplicate_records": total_records - df.dropDuplicates().count(),
                "schema_info": {field.name: str(field.dataType) for field in df.schema.fields},
                "timestamp_range": {},
                "sensor_count": df.select(sensor_column).distinct().count(),
                "value_ranges": {}
            }
            for col_name in df.columns:
                null_count = df.filter(col(col_name).isNull()).count()
                if null_count > 0:
                    metrics["missing_values"][col_name] = {
                        "count": null_count,
                        "percentage": (null_count / total_records) * 100 if total_records else 0
                    }
            if time_column in df.columns and total_records:
                bounds = df.agg(expr(f"min(`{time_column}`)"), expr(f"max(`{time_column}`)")).collect()[0]
                min_timestamp, max_timestamp = bounds[0], bounds[1]
                duration_minutes = None
                if min_timestamp is not None and max_timestamp is not None:
                    try:
                        duration_minutes = (max_timestamp - min_timestamp).total_seconds() / 60
                    except (TypeError, AttributeError):
                        duration_minutes = None
                metrics["timestamp_range"] = {
                    "min": str(min_timestamp),
                    "max": str(max_timestamp),
                    "duration_minutes": duration_minutes
                }
            numeric_types = (DoubleType, LongType, IntegerType)
            for col_name in df.columns:
                if col_name in (time_column, sensor_column):
                    continue
                if isinstance(df.schema[col_name].dataType, numeric_types):
                    row = df.agg(
                        expr(f"min(`{col_name}`)"), expr(f"max(`{col_name}`)"), expr(f"avg(`{col_name}`)")
                    ).collect()[0]
                    metrics["value_ranges"][col_name] = {
                        "min": float(row[0]) if row[0] is not None else None,
                        "max": float(row[1]) if row[1] is not None else None,
                        "mean": float(row[2]) if row[2] is not None else None
                    }
            self.logger.info("Data quality validation completed")
            return metrics
        except Exception as e:
            self.logger.error(f"Error validating data quality: {str(e)}")
            raise
