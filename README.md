<<<<<<< HEAD
# Urban Traffic Analytics Research Proposal

## Overview

This repository contains a complete implementation of the research proposal "Scalable Urban Traffic Analytics Using Distributed Data Engineering and AI-Based Congestion Prediction" for an IEEE-style research paper.

### Key Features
- **Distributed Data Engineering**: Uses Apache Spark, Databricks, and Delta Lake for scalable processing
- **AI-Based Prediction**: Random Forest models for 15-minute-ahead traffic speed forecasting
- **Medallion Architecture**: Bronze (raw) → Silver (cleaned) → Gold (features) data pipeline
- **Comprehensive Evaluation**: Measures prediction accuracy (MAE/RMSE) and pipeline performance (runtime/throughput/latency)
- **Experimental Framework**: Tests scalability across different data sizes and compute configurations
- **Reproducible Research**: Full documentation and setup for replication

## Project Structure

```
Urban_Traffic_Analytics/
├── src/
│   ├── __init__.py              # Package initialization
│   ├── main.py                  # Main orchestration and execution
│   ├── ingestion.py             # Data ingestion (Bronze layer)
│   ├── cleaning.py              # Data cleaning (Silver layer)
│   ├── feature_engineering.py    # Feature engineering (Gold layer)
│   ├── model_training.py         # Model training and evaluation
│   └── experimentation.py        # Scalability experiments
├── configs/
│   └── research_config.yaml     # Comprehensive configuration
├── data/
│   ├── raw/                     # Raw input datasets
│   ├── bronze/                  # Bronze layer (raw data)
│   ├── silver/                  # Silver layer (cleaned data)
│   └── gold/                    # Gold layer (features)
├── notebooks/                   # Jupyter notebooks for exploration
├── examples/                    # Usage examples
├── docs/                        # Documentation
├── scripts/                     # Command-line tools
├── tests/                       # Unit tests
├── README.md                    # Project documentation
└── requirements.txt             # Python dependencies
```

## Key Components

### 1. Data Ingestion (`src/ingestion.py`)
- Loads METR-LA and PEMS-BAY datasets from CSV files
- Implements Auto Loader for streaming ingestion
- Creates Bronze layer with metadata and quality tracking
- Validates data quality and structure

### 2. Data Cleaning (`src/cleaning.py`)
- Implements Silver layer data cleaning
- Removes duplicates, missing values, and invalid entries
- Applies data quality flags and statistics
- Documents all cleaning rules and decisions

### 3. Feature Engineering (`src/feature_engineering.py`)
- Creates lag features (5, 10, 15 minutes) for temporal patterns
- Extracts time-based features (hour, day of week, weekend flag)
- Builds target variable (speed at t+15 minutes)
- Implements chronological train/validation/test splitting
- Creates standardized feature vectors for ML models

### 4. Model Training (`src/model_training.py`)
- Trains Random Forest regression models using Spark MLlib
- Implements persistence baseline for comparison
- Comprehensive evaluation with MAE, RMSE, MAPE, R² metrics
- Hyperparameter tuning and cross-validation

### 5. Experimentation (`src/experimentation.py`)
- Scalability experiments with different data sizes
- Compute configuration comparisons
- Ingestion latency measurements
- Performance benchmarking across different settings

### 6. Main Orchestration (`src/main.py`)
- Complete pipeline orchestration
- Comprehensive logging and progress tracking
- Error handling and recovery mechanisms
- Detailed reporting of all metrics and results

## Usage

### Prerequisites
- Python 3.8+
- Apache Spark 3.5+
- Databricks Runtime (or local Spark)
- Required Python packages

### Installation

```bash
# Clone the repository
# Navigate to the project root

# Install Python dependencies
pip install -r requirements.txt

# If using conda
conda env create -f environment.yml
conda activate urban-traffic-analytics
```

### Running the Pipeline

```bash
# Run the main pipeline
python -m src.main

# Or run main script directly
python src/main.py
```

### Running Experiments

```bash
# Run scalability experiments
python -c "
from src.main import main
main()
"

# Custom experiment configuration can be added to configs/
```

## Research Objectives

### Primary Questions
1. **RQ1**: Does the Random Forest model reduce test-set MAE compared with a persistence baseline for 15-minute-ahead speed prediction?
2. **RQ2**: How do dataset size and available compute resources affect Spark pipeline runtime and throughput?
3. **RQ3**: What ingestion latency is observed when new files are incrementally processed into a Delta table?
4. **RQ4**: How do cleaning and missing-value policies affect retained data volume and prediction error?

### Experimental Design
- **Data**: METR-LA (primary), PEMS-BAY (secondary validation)
- **Time Horizon**: 15-minute ahead prediction
- **Models**: Random Forest vs. Persistence baseline
- **Evaluation**: MAE, RMSE, MAPE, R² metrics + pipeline performance
- **Experiments**: Scalability across data sizes and compute configurations

## Files to Review

### Core Implementation
1. `src/main.py` - Main orchestration and execution
2. `src/ingestion.py` - Data ingestion and Bronze layer
3. `src/cleaning.py` - Data cleaning and Silver layer
4. `src/feature_engineering.py` - Feature engineering and Gold layer
5. `src/model_training.py` - Model training and evaluation
6. `src/experimentation.py` - Scalability experiments

### Data Management
- `data/raw/` - Original datasets
- `data/bronze/` - Bronze layer data
- `data/silver/` - Silver layer data
- `data/gold/` - Gold layer data

### Documentation
- `README.md` - Project documentation
- `research_proposal.md` - Original research proposal

## Notes for Researchers

### Data Usage
- Use public datasets according to their stated terms and cite appropriately
- Document dataset versions, download dates, and access methods
- Do not scrape restricted services or bypass API access controls

### Ethical Considerations
- Ensure reproducibility through comprehensive documentation
- Consider privacy and security when collecting or using data
- Follow best practices for open-source research sharing

### Scientific Rigor
- Implement proper validation and testing procedures
- Compare against established baselines
- Report both positive and negative results
- Clearly document limitations and assumptions

## Future Extensions

### Enhanced Models
- Explore gradient-boosted trees as additional baseline
- Compare with deep learning approaches (DCRNN, etc.)
- Implement spatial-temporal feature extraction

### Additional Datasets
- Integrate California PeMS data
- Explore real-time streaming data sources
- Include incident and weather data

### Advanced Features
- Real-time prediction serving
- Automated feature engineering
- Multi-stage forecasting models

## Conclusion

This repository provides a complete, reproducible implementation of a scalable urban traffic analytics pipeline that combines distributed data engineering with AI-based prediction. The modular design allows for easy experimentation, extension, and adaptation to different datasets and research questions.

The implementation follows best practices for software engineering and scientific research, providing a solid foundation for conducting rigorous, reproducible traffic analytics research.

## Quick Start

```bash
# Clone the repository
# Install dependencies
pip install -r requirements.txt

# Run the main pipeline
python -m Urban_Traffic_Analytics

# View results
# Check traffic_analytics_report.json for comprehensive results
```

For more detailed documentation and usage examples, please refer to the individual module docstrings and README files.

## Research Proposal Details

### Title
Scalable Urban Traffic Analytics Using Distributed Data Engineering and AI-Based Congestion Prediction

### Prepared for
Academic Research Planning

### Research Area
Distributed Data Engineering, Apache Spark, Databricks, and Traffic Forecasting

### Date
21 October 2026

### Key Features
- **Primary Dataset**: METR-LA traffic-speed dataset
- **Core Platform**: Databricks + Apache Spark + Delta Lake
- **Prediction Task**: Forecast sensor speed 15 minutes ahead
- **Methodology**: Bronze/Silver/Gold organization, Random Forest regression
- **Evaluation**: MAE, RMSE, processing runtime, throughput, ingestion latency
- **Scope**: Reproducible experiments with controlled data-size and compute configurations

The research proposal addresses the limitations of existing work by integrating both prediction accuracy and pipeline performance evaluation, with clear documentation of experimental procedures and reproducibility.

## Project Structure for Code Access

The complete source code is organized in the following structure:

```
Urban_Traffic_Analytics/
├── src/                    # Source code modules
│   ├── __init__.py
│   ├── main.py            # Main execution
│   ├── ingestion.py       # Data ingestion
│   ├── cleaning.py        # Data cleaning
│   ├── feature_engineering.py # Feature engineering
│   ├── model_training.py   # Model training
│   └── experimentation.py  # Experimentation
├── configs/                # Configuration files
│   └── research_config.yaml
├── data/                   # Data directories
│   ├── raw/
│   ├── bronze/
│   ├── silver/
│   └── gold/
├── ...                    # Additional directories
└── README.md              # Project documentation
```

This structure ensures clean separation of concerns and makes the project easy to navigate and extend.

## Implementation Summary

This implementation provides:

1. **Modular Design**: Separate modules for each pipeline stage
2. **Distributed Processing**: Apache Spark with Delta Lake integration
3. **Medallion Architecture**: Bronze → Silver → Gold data lake pattern
4. **Comprehensive Evaluation**: Prediction accuracy + pipeline performance
5. **Reproducible Research**: Full configuration and documentation
6. **Flexible Configuration**: YAML-based configuration system

The project is designed to be research-ready and can serve as a foundation for various traffic analytics studies with clear documentation and reproducible experimental frameworks.
=======
# Urban_Traffic_Analytics
>>>>>>> 47017bba13efe8cc725fcdb39f718ee200a20e3b
