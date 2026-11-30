"""Feature Engineering Module for Urban Traffic Analytics."""
import logging

from pyspark.sql import SparkSession
from pyspark.sql.functions import col, dayofweek, hour, lag, lead, lit, row_number
from pyspark.sql.window import Window

from .spark_session import layer_path

# Set up logging
logger = logging.getLogger(__name__)


class FeatureEngineering:
    """
    Handles feature engineering to create the Gold layer.
    """

    def __init__(self, spark: object, config: object):
        self.spark = spark
        self.config = config
        self.logger = logging.getLogger(self.__class__.__name__)

    def _engineer_features(self, silver_df):
        """Compute lag + temporal features + t+15 target. Pure transform, no writes."""
        base = silver_df.select(col("sensor_id"), col("timestamp"), col("speed"))
        window_spec = Window.partitionBy("sensor_id").orderBy(col("timestamp"))
        gold_df = base
        for lag_minutes in [5, 10, 15]:
            gold_df = gold_df.withColumn(
                f"speed_lag_{lag_minutes}",
                lag("speed", lag_minutes).over(window_spec)
            )
        gold_df = gold_df.withColumn(
            "target_speed",
            lead("speed", 15).over(window_spec)
        )
        gold_df = gold_df.withColumn("hour", hour(col("timestamp")))
        gold_df = gold_df.withColumn("day_of_week", dayofweek(col("timestamp")))
        gold_df = gold_df.withColumn("is_weekend", dayofweek(col("timestamp")).isin(1, 7).cast("int"))
        gold_df = gold_df.filter(col("target_speed").isNotNull())
        feature_cols = list(getattr(self.config, "FEATURES", [
            "speed_lag_5", "speed_lag_10", "speed_lag_15", "hour", "day_of_week", "is_weekend"
        ])) + ["sensor_id", "timestamp", "target_speed"]
        gold_df = gold_df.select(*[col(c) for c in feature_cols])
        lag_columns = [f"speed_lag_{lag}" for lag in [5, 10, 15]]
        gold_df = gold_df.fillna(0, subset=[c for c in lag_columns if c in gold_df.columns])
        return gold_df

    def create_gold_layer(self, silver_df, is_training: bool = True):
        """Create Gold layer with engineered features."""
        try:
            self.logger.info("Creating Gold layer with feature engineering...")
            gold_df = self._engineer_features(silver_df)
            dataset = getattr(self.config, "PRIMARY_DATASET", "METR-LA")
            gold_path = layer_path("gold", dataset)
            gold_df.write.format("delta").mode("overwrite").save(gold_path)
            gold_count = gold_df.count()
            self.logger.info(f"Gold layer created at {gold_path}")
            self.logger.info(f"Gold records: {gold_count}")
            if is_training:
                return self._split_data(gold_df)
            return gold_df
        except Exception as e:
            self.logger.error(f"Error creating Gold layer: {str(e)}")
            raise

    def _split_data(self, gold_df):
        """Split the data into train/validation/test sets chronologically."""
        try:
            self.logger.info("Splitting data into train/validation/test sets...")
            total_count = gold_df.count()
            train_count = int(total_count * getattr(self.config, "TRAIN_SPLIT_RATIO", 0.7))
            val_count = int(total_count * getattr(self.config, "VAL_SPLIT_RATIO", 0.15))
            order_window = Window.orderBy(col("timestamp"), col("sensor_id"))
            numbered = gold_df.withColumn("_rn", row_number().over(order_window))
            train_df = numbered.filter(col("_rn") <= train_count).drop("_rn")
            val_df = numbered.filter(
                (col("_rn") > train_count) & (col("_rn") <= train_count + val_count)
            ).drop("_rn")
            test_df = numbered.filter(col("_rn") > train_count + val_count).drop("_rn")
            self.logger.info(f"Train set: {train_df.count()} records")
            self.logger.info(f"Validation set: {val_df.count()} records")
            self.logger.info(f"Test set: {test_df.count()} records")
            return train_df, val_df, test_df
        except Exception as e:
            self.logger.error(f"Error splitting data: {str(e)}")
            raise

    def create_feature_vector(self, df):
        """Create standardized feature vector for ML model training."""
        try:
            self.logger.info("Creating feature vectors...")
            from pyspark.ml import Pipeline
            from pyspark.ml.feature import StandardScaler, VectorAssembler
            feature_cols = list(getattr(self.config, "FEATURES", [
                "speed_lag_5", "speed_lag_10", "speed_lag_15", "hour", "day_of_week", "is_weekend"
            ]))
            assembler = VectorAssembler(
                inputCols=feature_cols,
                outputCol="features",
                handleInvalid="skip"
            )
            scaler = StandardScaler(
                inputCol="features",
                outputCol="scaled_features",
                withMean=True,
                withStd=True
            )
            pipeline = Pipeline(stages=[assembler, scaler])
            model = pipeline.fit(df)
            feature_df = model.transform(df)
            self.logger.info("Feature vector created successfully")
            self.logger.info(f"Final dataset has {feature_df.count()} records")
            return feature_df, model
        except Exception as e:
            self.logger.error(f"Error creating feature vectors: {str(e)}")
            raise
