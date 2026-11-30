"""Spark session factory with optional Databricks Connect integration.

Modes
    local      (default)  Local Spark + Delta jars — existing behaviour, unchanged.
    databricks            Remote Databricks cluster via Databricks Connect.
                          Delta Lake is native server-side: no jars, no HADOOP_HOME.

Activate databricks mode (Phase 1 integration):
    $env:UTA_SPARK_MODE        = "databricks"
    $env:DATABRICKS_HOST       = "https://<workspace>.cloud.databricks.com"
    $env:DATABRICKS_TOKEN      = "<PAT or AAD token>"        # never hardcode
    $env:DATABRICKS_CLUSTER_ID = "<cluster-id>"              # optional if warehouse used
    $env:DATABRICKS_WAREHOUSE_ID = "<sql-warehouse-id>"      # optional alternative
    $env:DATABRICKS_CATALOG    = "main"                      # optional, Unity Catalog
    $env:DATABRICKS_SCHEMA     = "traffic"                   # optional
    $env:DATABRICKS_DATA_ROOT  = "/Volumes/main/traffic/traffic"  # optional override

Install databricks-connect in a *separate* venv (version must match your DBR):
    scripts\\setup_databricks.ps1 -ConnectVersion 14.12.4
    (12.x=DBR13.3, 13.x=DBR14.3, 14.x=DBR15.4, 15.x=DBR16.x, 16.x=DBR17.x/Spark4)

Paths in each mode
    local      data/raw|bronze|silver|gold/<ds>,  checkpoints/<ds>
    databricks <DATABRICKS_DATA_ROOT>/raw|bronze|silver|gold/<ds>, .../checkpoints/<ds>
    Upload data/raw/METR-LA.csv to <root>/raw/ once before the first remote run.
"""
import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)

LOCAL = "local"
DATABRICKS = "databricks"


def spark_mode() -> str:
    mode = os.environ.get("UTA_SPARK_MODE", LOCAL).strip().lower()
    if mode not in (LOCAL, DATABRICKS):
        raise RuntimeError(f"UTA_SPARK_MODE must be '{LOCAL}' or '{DATABRICKS}', got '{mode}'")
    return mode


def is_databricks() -> bool:
    return spark_mode() == DATABRICKS


def _env(name: str, required: bool = False) -> Optional[str]:
    value = os.environ.get(name, "").strip()
    if not value and required:
        raise RuntimeError(
            f"UTA_SPARK_MODE=databricks requires environment variable {name} "
            f"(see src/spark_session.py docstring for setup)"
        )
    return value or None


# ---------------- Path resolution ----------------

def data_root() -> str:
    if is_databricks():
        root = _env("DATABRICKS_DATA_ROOT")
        if not root:
            catalog = _env("DATABRICKS_CATALOG") or "main"
            schema = _env("DATABRICKS_SCHEMA") or "traffic"
            root = f"/Volumes/{catalog}/{schema}/traffic"
        return root.rstrip("/")
    return "data"


def raw_csv_path(filename: str) -> str:
    return f"{data_root()}/raw/{filename}"


def layer_path(layer: str, dataset: str) -> str:
    """bronze | silver | gold Delta table path."""
    return f"{data_root()}/{layer}/{dataset}"


def checkpoint_path(dataset: str) -> str:
    if is_databricks():
        return f"{data_root()}/checkpoints/{dataset}"
    return f"checkpoints/{dataset}"


# ---------------- Session factory ----------------

def _create_local_session(app_name: str, master: str, delta_jars: Optional[str]):
    # Windows requires HADOOP_HOME for Spark local mode
    if os.name == "nt":
        hadoop_home = os.environ.get("HADOOP_HOME") or r"C:\Users\USER\hadoop"
        hadoop_bin = os.path.join(hadoop_home, "bin")
        if os.path.isdir(hadoop_bin):
            os.environ["HADOOP_HOME"] = hadoop_home
            # JVM java.library.path derives from PATH; hadoop.dll must be findable
            # or Delta writes fail with UnsatisfiedLinkError (NativeIO$Windows.access0).
            if hadoop_bin.lower() not in os.environ.get("PATH", "").lower().split(";"):
                os.environ["PATH"] = hadoop_bin + os.pathsep + os.environ.get("PATH", "")

    from pyspark.sql import SparkSession

    builder = (
        SparkSession.builder.appName(app_name)
        .master(master)
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        .config("spark.sql.shuffle.partitions", "20")
        .config("spark.default.parallelism", "20")
        .config("spark.sql.adaptive.enabled", "true")
        .config("spark.sql.adaptive.coalescePartitions.enabled", "true")
        .config("spark.driver.memory", "2g")
        .config("spark.ui.showConsoleProgress", "false")
    )
    if delta_jars:
        builder = builder.config("spark.jars", delta_jars)
    else:
        # Put Delta Lake jars on the classpath from the installed delta-spark package.
        try:
            from delta import configure_spark_with_delta_pip
            builder = configure_spark_with_delta_pip(builder)
        except ImportError:
            logger.warning("delta-spark not installed; relying on externally provided Delta jars")
    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    return spark


def _create_databricks_session(app_name: str):
    try:
        from databricks.connect import DatabricksSession
    except ImportError as e:
        raise RuntimeError(
            "UTA_SPARK_MODE=databricks but the 'databricks-connect' package is not "
            "installed in this Python environment.\n"
            '  python -m pip install "databricks-connect==<version matching your DBR>"\n'
            "  Recommended: use the dedicated venv from scripts/setup_databricks.ps1"
        ) from e

    host = _env("DATABRICKS_HOST", required=True)
    token = _env("DATABRICKS_TOKEN", required=True)
    cluster_id = _env("DATABRICKS_CLUSTER_ID")
    warehouse_id = _env("DATABRICKS_WAREHOUSE_ID")

    builder = DatabricksSession.builder.remote(
        host=host,
        token=token,
        cluster_id=cluster_id,
        warehouse_id=warehouse_id,
    )
    try:
        spark = builder.getOrCreate()
    except TypeError:
        # Older databricks-connect releases used snake/camel-case setters instead.
        legacy = DatabricksSession.builder.serverHostname(host).token(token)
        if cluster_id:
            legacy = legacy.clusterId(cluster_id)
        if warehouse_id:
            legacy = legacy.warehouseId(warehouse_id)
        spark = legacy.getOrCreate()

    # Best-effort Unity Catalog context (schema must already exist or be creatable).
    catalog = _env("DATABRICKS_CATALOG")
    schema = _env("DATABRICKS_SCHEMA")
    try:
        if catalog:
            spark.sql(f"USE CATALOG `{catalog}`")
        if catalog and schema:
            spark.sql(f"CREATE SCHEMA IF NOT EXISTS `{catalog}`.`{schema}`")
            spark.sql(f"USE SCHEMA `{schema}`")
    except Exception as ex:  # permissions may be read-only — non-fatal
        logger.warning(f"Could not set catalog/schema context: {ex}")

    try:
        spark.sparkContext.setLogLevel("WARN")
    except Exception:
        pass
    return spark


def create_spark_session(app_name: str, master: str, delta_jars: Optional[str] = None):
    """Create the Spark session for the active mode (see module docstring)."""
    mode = spark_mode()
    if mode == DATABRICKS:
        spark = _create_databricks_session(app_name)
        logger.info(f"Spark session created via Databricks Connect: {app_name}")
        logger.info(f"Remote Spark version: {spark.version}")
        logger.info(f"Data root: {data_root()}")
    else:
        spark = _create_local_session(app_name, master, delta_jars)
        logger.info(f"Local Spark session created: {app_name}")
        logger.info(f"Spark version: {spark.version}")
    return spark
