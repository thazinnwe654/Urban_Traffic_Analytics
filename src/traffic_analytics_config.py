"""
Traffic Analytics Configuration Module

Configuration class for the Urban Traffic Analytics pipeline.
"""
from typing import Dict, Any
class TrafficAnalyticsConfig:
    """
    Configuration class for traffic analytics pipeline.
    
    This class contains all configurable parameters for the research proposal
    implementation, organized into logical sections.
    """
    
    def __init__(self):
        # ============================================
        # SPARK CONFIGURATION
        # ============================================
        # Spark application settings
        self.APP_NAME = "UrbanTrafficAnalytics"
        self.SPARK_VERSION = "3.5.0"
        self.MASTER = "local[*]"
        
        # Performance tuning
        self.SPARK_SQL_SHUFFLE_PARTITIONS = 200
        self.SPARK_DEFAULT_PARALLELISM = 200
        self.SPARK_ADAPTIVE_ENABLED = True
        self.SPARK_ADAPTIVE_COALESCE_PARTITIONS_ENABLED = True
        self.SPARK_DRIVER_MEMORY = "2g"
        self.SPARK_EXECUTOR_MEMORY = "4g"
        
        # ============================================
        # DATA CONFIGURATION
        # ============================================
        # Data configuration
        self.PRIMARY_DATASET = "METR-LA"
        self.DATA_PATH = "data/raw"
        self.TARGET_FEATURE = "speed"
        self.TIME_COLUMN = "timestamp"
        self.SENSOR_COLUMN = "sensor_id"
        self.PREDICTION_HORIZON_MINUTES = 15
        
        # ============================================
        # MODEL CONFIGURATION
        # ============================================
        # Model hyperparameters
        self.FEATURES = [
            "speed_lag_5", 
            "speed_lag_10", 
            "speed_lag_15", 
            "hour", 
            "day_of_week", 
            "is_weekend"
        ]
        self.RANDOM_SEED = 42
        
        # Data splitting configuration
        self.TRAIN_SPLIT_RATIO = 0.7
        self.VAL_SPLIT_RATIO = 0.15
        self.TEST_SPLIT_RATIO = 0.15
        
        # ============================================
        # EXPERIMENT CONFIGURATION
        # ============================================
        # Scalability experiments
        self.EXPERIMENT_SIZES = ["small", "medium", "large"]
        
        # Compute configurations
        self.COMPUTE_CONFIGS = {
            "small": {
                "executor_cores": 2,
                "executor_memory": "4g",
                "num_executors": 2
            },
            "medium": {
                "executor_cores": 4,
                "executor_memory": "8g",
                "num_executors": 4
            },
            "large": {
                "executor_cores": 8,
                "executor_memory": "16g",
                "num_executors": 8
            }
        }
        
        # ============================================
        # EVALUATION CONFIGURATION
        # ============================================
        # Quality thresholds
        self.QUALITY_THRESHOLDS = {
            "min_speed": 0,
            "max_speed": 200,
            "max_missing_percentage": 0.05
        }
        
        # ============================================
        # LOGGING AND MONITORING
        # ============================================
        # Logging configuration
        self.LOGGING_LEVEL = "INFO"
        
        # ============================================
        # FEATURE ENGINEERING
        # ============================================
        # Lag feature windows
        self.LAG_MINUTES = [5, 10, 15]
        
        # Time-based features
        self.TIME_FEATURES = {
            "extract_hour": True,
            "extract_day_of_week": True,
            "extract_day_of_month": False,
            "extract_month": False,
            "extract_quarter": False,
            "is_weekend": True,
            "is_business_hour": True,
            "is_holiday": False
        }
        
        # Feature scaling
        self.FEATURE_SCALING = {
            "standardize": True,
            "normalize": False,
            "robust_scaling": False
        }

# Create a default configuration instance
config = TrafficAnalyticsConfig()
