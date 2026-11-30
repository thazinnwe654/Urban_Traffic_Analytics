# Sets up a dedicated venv for running the pipeline against Databricks
# (Databricks Connect). A separate venv is recommended because the
# databricks-connect package pins its own pyspark version, which may
# conflict with the local pyspark/delta-spark used by local mode.
#
# Usage:
#   .\scripts\setup_databricks.ps1                       # default version 14.*
#   .\scripts\setup_databricks.ps1 -ConnectVersion 16.*  # DBR 17.x / Spark 4
#   .\scripts\setup_databricks.ps1 -ConnectVersion 12.*  # DBR 13.3 LTS
#
# Version map: 12.x=DBR 13.3, 13.x=DBR 14.3, 14.x=DBR 15.4,
#              15.x=DBR 16.x, 16.x=DBR 17.x (Spark 4)
# Check your DBR version: workspace -> Compute -> your cluster -> Runtime.
#
# After setup, activate and run the pipeline in databricks mode:
#   .venv-databricks\Scripts\Activate.ps1
#   $env:UTA_SPARK_MODE   = "databricks"
#   $env:DATABRICKS_HOST  = "https://<workspace>.cloud.databricks.com"
#   $env:DATABRICKS_TOKEN = "<PAT>"
#   $env:DATABRICKS_CLUSTER_ID = "<cluster-id>"
#   $env:DATABRICKS_CATALOG = "main"
#   $env:DATABRICKS_SCHEMA  = "traffic"
#   python -m src.main
#
# One-time data upload: put METR-LA.csv at <catalog>.<schema>.traffic/raw/
# (e.g. /Volumes/main/traffic/traffic/raw/METR-LA.csv) via Catalog Explorer.

param(
    [string]$ConnectVersion = "14.*",
    [string]$VenvDir = ".venv-databricks"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "Creating venv at $VenvDir ..."
py -3 -m venv $VenvDir

$py = Join-Path $VenvDir "Scripts\python.exe"
& $py -m pip install --upgrade pip
Write-Host "Installing databricks-connect==$ConnectVersion (+ pipeline deps) ..."
& $py -m pip install "databricks-connect==$ConnectVersion" numpy pandas

Write-Host ""
Write-Host "Done. Activate with:  $VenvDir\Scripts\Activate.ps1"
Write-Host "Then set UTA_SPARK_MODE=databricks and the DATABRICKS_* env vars (see header)."
