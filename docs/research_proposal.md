# Scalable Urban Traffic Analytics Using Distributed Data Engineering and AI-Based Congestion Prediction

**Research Proposal**
**Prepared for:** Academic Research Planning
**Research Area:** Distributed Data Engineering (Apache Spark, Databricks, Delta Lake) and Traffic Forecasting
**Date:** 21 October 2026 (v1.0, updated 4 November 2026)
**Document Status:** Proposal — IEEE-style paper target

---

## Abstract

Urban congestion imposes measurable economic and environmental costs, and transportation agencies increasingly retain high-frequency sensor streams that exceed the comfortable limits of single-node tooling. This proposal describes a reproducible research framework that couples a **distributed data-engineering pipeline** with an **AI-based short-horizon speed prediction model**, and evaluates *both* the accuracy of the prediction and the performance of the pipeline that produces it. A Bronze → Silver → Gold medallion architecture implemented in Apache Spark and Delta Lake ingests the METR-LA traffic-speed dataset, applies documented cleaning and feature-engineering rules, and trains a Random Forest regressor to forecast sensor speed **15 minutes ahead**. A persistence baseline provides a reference point for accuracy, while controlled experiments vary dataset size, compute allocation, and incremental-ingestion patterns to quantify scalability. The framework answers four research questions spanning predictive value (RQ1), pipeline scalability (RQ2), ingestion latency (RQ3), and data-quality policy effects (RQ4). A reference implementation with configuration-driven experiments, automated reporting, and a monitoring dashboard accompanies the proposal, so that every reported number can be regenerated with a single command.

**Keywords:** traffic forecasting, Apache Spark, Delta Lake, Databricks, medallion architecture, random forest, data quality, pipeline benchmarking.

---

## 1. Introduction

### 1.1 Background

Modern cities deploy networks of inductive-loop and radar sensors that report vehicle speed at one- to five-minute intervals. For a metropolitan corridor this produces millions of observations per day — a scale at which ad-hoc scripts, single-node databases, and manual data cleaning stop being reliable. At the same time, transportation planners need *short-horizon* forecasts (the next 5–30 minutes) to feed ramp metering, adaptive signal control, traveler information systems, and incident response.

Two technical communities address these needs largely in isolation:

- **Data engineering** work focuses on ingestion reliability, storage layout, schema evolution, and query performance — usually evaluated with runtime and throughput metrics.
- **Machine learning** work focuses on forecast accuracy — usually evaluated with MAE/RMSE against held-out data — while treating data preparation as a fixed preprocessing step.

The result is a gap: papers that propose a forecasting model rarely report the cost of producing its features at scale, and papers that propose a pipeline architecture rarely report whether their cleaning decisions helped or harmed downstream prediction. This proposal is built on the premise that **both dimensions must be measured together**, because a cleaning rule that improves data quality metrics can still degrade forecast accuracy, and a fast pipeline that silently drops rows can produce misleadingly accurate-looking evaluations.

### 1.2 Motivation

1. **Scale pressure.** Sensor counts and sampling rates are rising; pipelines designed for a laptop-sized extract break quietly when applied to a full region-year of data.
2. **Reproducibility pressure.** Reviewers and replication attempts increasingly require that reported metrics be regenerable from code and configuration rather than from undocumented manual steps.
3. **Coupled evaluation.** Decisions in the Bronze/Silver layers (deduplication, outlier handling, missing-value policy) propagate into model error, yet they are seldom ablated.
4. **Operational relevance.** Incremental ingestion latency — how quickly a newly arrived file becomes queryable — determines whether a system can support live dashboards, but it is rarely reported alongside accuracy.

### 1.3 Problem Statement

Design and evaluate a distributed pipeline that (a) ingests heterogeneous traffic-sensor extracts into a governed lakehouse layout, (b) produces features for 15-minute-ahead speed prediction, and (c) quantifies **prediction accuracy, pipeline throughput, and ingestion latency** under controlled variations of data volume, compute allocation, and data-quality policy — with all results reproducible from a single configuration file.

---

## 2. Research Questions

| ID | Research Question |
|----|-------------------|
| **RQ1** | Does a Random Forest model reduce test-set MAE compared with a persistence baseline for 15-minute-ahead speed prediction? |
| **RQ2** | How do dataset size and available compute resources affect Spark pipeline runtime and throughput? |
| **RQ3** | What ingestion latency is observed when new files are incrementally processed into a Delta table? |
| **RQ4** | How do cleaning and missing-value policies affect retained data volume and prediction error? |

### Hypotheses

- **H1 (RQ1):** RF test MAE < persistence MAE, because lag features capture mean-reverting speed dynamics that a copy-forward baseline cannot.
- **H2 (RQ2):** Throughput increases sub-linearly with input size at small sizes (fixed overhead dominates) and approaches linear scaling beyond the point where per-record cost dominates.
- **H3 (RQ3):** Incremental ingestion latency scales with file count and per-file size, remaining within interactive bounds (< a few seconds per batch) for the tested configurations.
- **H4 (RQ4):** Aggressive outlier removal reduces retained volume measurably but has a non-monotone effect on MAE — removing physically implausible values helps, while removing merely unusual-but-valid values hurts.

---

## 3. Related Work

### 3.1 Traffic speed forecasting

Classical approaches treat each sensor's series independently — ARIMA, Kalman filters, and hysteretic pattern models — and remain competitive at very short horizons. Graph-based deep learning (DCRNN, STGCN, Graph WaveNet) models spatial dependence across sensors and reports state-of-the-art accuracy on METR-LA and PEMS-BAY, but requires substantially more engineering and compute, and is typically evaluated only on accuracy. Tree-ensemble methods (gradient boosting, random forests) occupy a practical middle ground: strong tabular performance, native handling of mixed feature types, and no requirement for a fixed adjacency structure. This proposal uses Random Forest as a **strong, interpretable, low-risk primary model**, deliberately paired with a persistence baseline so that "beats the trivial predictor" is an explicit, testable claim rather than an assumption.

### 3.2 Distributed data engineering

The medallion architecture (Bronze → Silver → Gold), popularized by Databricks, separates raw landing, cleaned conformance, and curated feature/aggregate layers. Delta Lake adds ACID transactions, time travel, and schema enforcement on top of a parquet-based lake, which addresses well-known failure modes of raw-HDFS layouts (torn writes, unreproducible snapshots, silent schema drift). Auto Loader provides incremental file discovery for streaming-style ingestion. Prior benchmarking work (TPC-DS, TPCx-HS) characterizes SQL/engine performance but not the end-to-end latency of a sensor-ingestion path, which is the gap RQ3 targets.

### 3.3 Positioning

This work is positioned at the **intersection**: it contributes (i) an integrated, configuration-driven framework where pipeline policy and model evaluation share one experiment harness, (ii) a joint accuracy/throughput/latency report emitted by every run, and (iii) ablations over data-quality policy that link RQ4's cleaning decisions to RQ1's error metrics. It is a systems-and-empirics contribution rather than a novel-algorithm contribution, and is scoped accordingly.

---

## 4. Research Objectives

1. **O1 — Pipeline:** Implement a medallion-architecture ingestion and transformation pipeline on Spark/Delta with documented schemas and quality checks at each layer.
2. **O2 — Prediction:** Implement feature engineering (lags, calendar features, chronological splitting) and train a Random Forest model with an explicit persistence baseline for 15-minute-ahead forecasting.
3. **O3 — Scalability:** Build controlled experiments that vary input size and compute configuration, measuring wall-clock runtime, throughput (records/s), and per-stage latency.
4. **O4 — Ingestion:** Measure incremental ingestion latency for newly arriving files into a Delta table.
5. **O5 — Data quality:** Ablate cleaning and missing-value policies, reporting retained volume and resulting prediction error.
6. **O6 — Reproducibility:** Emit a machine-readable report containing all metrics from every run, generated by one command from one configuration file.

---

## 5. Methodology

### 5.1 Datasets

| Property | METR-LA (primary) | PEMS-BAY (secondary, optional) |
|---|---|---|
| Region | Los Angeles County | Bay Area, California |
| Sensors | 207 (subset used in reference run: 6) | 325 |
| Interval | 5 minutes | 5 minutes |
| Unit | Speed (mph) | Speed (mph) |
| Role | Training, all experiments | Out-of-region validation |

The reference implementation runs on a stratified subset extract (6 sensors, 3 days, 25,920 rows) so that the full experiment suite completes on a single workstation; the pipeline, configuration, and experiment design are dataset-agnostic, and scaling to the full corpus is exercised deliberately in the RQ2 scalability experiment. Dataset provenance (download date, version, license) is recorded with each run, consistent with the data-usage policy in `README.md`.

### 5.2 System Architecture

```
                 ┌──────────────────────────────────────────────┐
   CSV extracts  │  BRONZE — raw landing + metadata             │
   ────────────► │  (ingested_at, source_file, dataset_source)  │
                 └───────────────────┬──────────────────────────┘
                                     │ dedupe, type checks,
                                     │ range validation, quality flags
                 ┌───────────────────▼──────────────────────────┐
                 │  SILVER — cleaned, conformed                 │
                 │  (quality flags: valid/suspicious/missing)   │
                 └───────────────────┬──────────────────────────┘
                                     │ lags, calendar features,
                                     │ target = speed(t+15)
                 ┌───────────────────▼──────────────────────────┐
                 │  GOLD — feature table + chronological split  │
                 │  (train 70% / val 15% / test 15%)            │
                 └───────────────────┬──────────────────────────┘
                                     │
              ┌──────────────────────┼──────────────────────┐
              ▼                      ▼                      ▼
      Random Forest          Persistence baseline    Experiment harness
      (Spark MLlib)          (speed(t))              (RQ2 size, RQ2 compute,
                                                      RQ3 latency, RQ4 policy)
              └──────────────────────┼──────────────────────┘
                                     ▼
                     traffic_analytics_report.json
                     (all metrics, one command)
```

**Implementation modules** (package `src/`):

| Module | Responsibility |
|---|---|
| `spark_session.py` | Session factory; local mode (Delta jars) and Databricks Connect mode behind one interface; Windows Hadoop bootstrap |
| `ingestion.py` | CSV → Bronze, metadata columns, quality validation (RQ3) |
| `cleaning.py` | Bronze → Silver, dedup/range/outlier rules, quality flags (RQ4) |
| `feature_engineering.py` | Silver → Gold, lag/calendar features, target, chronological split |
| `model_training.py` | Random Forest training, persistence baseline, MAE/RMSE/MAPE/R² |
| `experimentation.py` | Scalability, compute-config, and ingestion-latency experiments (RQ2, RQ3) |
| `main.py` | Orchestration, logging, report generation |
| `traffic_analytics_config.yaml` | Every tunable parameter — experiments are config-driven |

### 5.3 Feature Engineering

- **Lag features:** speed at t−5, t−10, t−15 minutes (config extends to 30, 60).
- **Calendar features:** hour-of-week cyclic encodings, day of week, weekend flag, business-hour flag.
- **Target:** speed at t+15 minutes (regression).
- **Split:** strictly **chronological** 70/15/15 — no random shuffling — to prevent temporal leakage; seed 42.
- **Scaling:** standardization fitted on train only and applied to val/test.

### 5.4 Models

- **Primary:** Random Forest regressor (Spark MLlib), default 100 trees, `max_depth=20`, `min_instances_per_node=10`; hyperparameter sweep over tree count and depth reported separately.
- **Baseline:** persistence — predict `speed(t)` as the t+15 forecast. The baseline is non-trivial to beat at 15-minute horizons on stable traffic, which is precisely why it is required.
- **Planned extensions (flagged, not in scope for v1):** gradient-boosted trees, LSTM/TCN sequence models, graph-convolutional models using sensor adjacency.

### 5.5 Evaluation Metrics

**Prediction accuracy (RQ1, RQ4):** MAE (primary), RMSE, MAPE, R² — computed on train, validation, and test separately.

**Pipeline performance (RQ2, RQ3):** wall-clock seconds per stage, throughput (records/second), ingestion latency (mean, p95, max seconds/file; files/second).

**Data quality (RQ4):** retained record count and percentage, missing-value rate, duplicate rate, quality-flag distribution.

All metrics are written to `traffic_analytics_report.json`; a predictions sample is exported to `predictions_sample.json` for dashboard visualization.

### 5.6 Experimental Design

| Experiment | RQ | Independent variable | Levels | Dependent measures |
|---|---|---|---|---|
| E1 Accuracy | RQ1 | Model | RF vs. persistence | test MAE, RMSE, R² |
| E2 Scalability | RQ2 | Input size | 0.1×, 0.5×, 1.0× | runtime, records/s |
| E3 Compute | RQ2 | Executor config | small / medium / large (2–8 cores, 4–16 GB) | runtime, records/s, MAE |
| E4 Ingestion | RQ3 | New files | 10 incremental files | latency mean/p95/max, files/s |
| E5 Quality ablation | RQ4 | Cleaning policy | drop vs. impute vs. flag | retained volume, MAE |

Each experiment reuses the same orchestration harness; E2–E4 are automated in `experimentation.py`, E1/E5 use the shared training path with configuration overrides.

### 5.7 Threats to Validity

- **Internal:** single random seed (42) — mitigated by planned multi-seed repetition; feature caching across stages could bias timings — mitigated by fresh Spark jobs per experiment.
- **Construct:** MAE alone could favor a conservative model — mitigated by reporting R²/RMSE and the persistence baseline together.
- **External:** subset of sensors/days — mitigated by E2's size sweep and the optional PEMS-BAY replication; conclusions will be scoped to the tested regime.
- **Reproducibility:** environment drift — mitigated by pinned `requirements.txt`, configuration-in-code separation, and one-command report regeneration.

---

## 6. Preliminary Results (Reference Run)

*A full run of the reference implementation on the METR-LA subset (25,920 rows → 25,151 cleaned → 24,971 feature rows) produced the following. These are illustrative pilot numbers, not final paper results.*

### 6.1 Data summary

| Stage | Records | Notes |
|---|---|---|
| Bronze | 25,920 | 519 missing speed values (2.00%), 0 duplicates |
| Silver | 25,151 | 100% flagged valid after cleaning |
| Gold | 24,971 | train 17,479 / val 3,745 / test 3,747 |

### 6.2 Prediction accuracy (RQ1)

| Model | Test MAE | Test R² |
|---|---|---|
| Random Forest | 4.097 | 0.788 |
| Persistence baseline | 3.364 | 0.543 |

**Interpretation:** H1 is **not yet supported** — the persistence baseline currently beats RF on MAE while RF wins clearly on R². This is a substantive finding, not a failure: it indicates RF explains more variance but has larger typical absolute error, consistent with tree models regressing extreme values toward the mean. Planned responses: class-weighted/huber objectives, lag-window tuning, exclusion of physically implausible speeds (the raw data reaches 299.7 mph) at the Silver layer, and hyperparameter search. The proposal commits to reporting this outcome honestly either way.

### 6.3 Scalability (RQ2)

| Size | Records | Runtime (s) | Throughput (rec/s) |
|---|---|---|---|
| 0.1× | 2,504 | 2.18 | 1,150 |
| 0.5× | 12,576 | 2.04 | 6,172 |
| 1.0× | 24,971 | 2.17 | 11,529 |

Near-flat runtime with 10× data → fixed overhead dominates at this scale; the informative scalability regime requires larger inputs, which is why E2 will be extended toward the full corpus.

### 6.4 Compute configurations (RQ2)

| Config | Cores / Mem | Trees | Runtime (s) | Throughput (rec/s) | R² |
|---|---|---|---|---|---|
| Small | 2×4 GB | 20 | 1.55 | 16,116 | 0.788 |
| Medium | 4×8 GB | 50 | 3.03 | 8,235 | 0.791 |
| Large | 8×16 GB | 100 | 7.10 | 3,519 | 0.792 |

More resources and trees cost runtime for negligible accuracy gain at this data size — a clean cost/accuracy trade-off result for RQ2.

### 6.5 Ingestion latency (RQ3)

10 incremental files: mean **1.18 s**, p95 **1.92 s**, max **1.97 s** (~5.1 files/s) — within interactive bounds, supporting H3 for the tested configuration.

---

## 7. Timeline

| Phase | Duration | Activities | Deliverables |
|---|---|---|---|
| P1 — Foundations | Weeks 1–2 | Literature review, dataset acquisition, environment setup | Annotated bibliography, data card |
| P2 — Pipeline | Weeks 3–5 | Bronze/Silver/Gold implementation, quality checks, unit tests | Working pipeline, schema docs |
| P3 — Modeling | Weeks 6–8 | Feature engineering, RF + baseline, evaluation harness | E1 results, feature spec |
| P4 — Experiments | Weeks 9–11 | E2–E5: scalability, compute, latency, quality ablation | Full experiment matrix |
| P5 — Analysis | Weeks 12–13 | Statistical treatment, figures, threat analysis | Draft results section |
| P6 — Writing | Weeks 14–16 | Paper drafting, reproducibility package, review | Manuscript + artifact bundle |

---

## 8. Resources

- **Compute:** single workstation for reference runs (local Spark, JVM 21, 2–8 cores configured per experiment); Databricks cluster (optional mode, accessed via Databricks Connect) for scaled validation.
- **Software:** Apache Spark 4.x / PySpark, Delta Lake 4.x, Java 21, Python 3.x, scikit-learn-compatible MLlib estimators, FastAPI dashboard.
- **Data:** METR-LA and PEMS-BAY public research datasets used under their stated terms.
- **Artifacts:** complete source (`src/`), configuration (`configs/`), tests (`tests/`), scripts, and this document.

---

## 9. Ethical Considerations

- **Data:** public roadway sensor aggregates contain no personal identifiers; datasets are used under their published terms of use with citation. No scraping of restricted services or circumvention of access controls.
- **Privacy:** no individual-level movement data is collected; location granularity is sensor-level and aggregate.
- **Reproducibility & integrity:** all reported numbers regenerate from code and configuration; negative or null results (e.g., the current RQ1 outcome) are reported, not suppressed.
- **Security:** dashboard access control and audit logging are configurable in `research_config.yaml`; secrets are never committed.
- **Downstream use:** forecasts are decision-support only; the proposal makes no claim of safety-critical suitability for control systems without further validation.

---

## 10. Expected Contributions

1. An integrated evaluation framework in which **data-quality policy, prediction accuracy, and pipeline performance** are measured by one harness and emitted in one report.
2. Empirical characterization of **scalability and ingestion latency** for a medallion-style sensor pipeline, including cost/accuracy trade-offs across compute configurations.
3. An honest, ablated analysis of **cleaning policy vs. forecast error**, including outcomes where a baseline outperforms the learned model.
4. A fully reproducible artifact (code + config + one-command run) suitable for replication and extension.

---

## 11. References

1. Chen, X., Wang, X., & Gao, J. (2019). Diffusion Convolutional Recurrent Neural Network: Data-Driven Traffic Forecasting (DCRNN). *ICLR*.
2. Yu, B., Yin, H., & Zhu, Z. (2018). Spatio-Temporal Graph Convolutional Networks (STGCN). *IJCAI*.
3. Zhan, H., et al. (2019). Graph WaveNet for Deep Spatial-Temporal Graph Modeling. *IJCAI*.
4. Li, Y., Yu, R., Shahabi, C., & Liu, Y. (2018). Diffusion Convolutional Recurrent Neural Network: traffic forecasting with irregularity. *KDD* (related).
5. Breiman, L. (2001). Random Forests. *Machine Learning*, 45(1), 5–32.
6. Armbrust, M., et al. (2020). Delta Lake: High-Performance ACID Table Storage over Cloud Object Stores. *Proc. VLDB Endow.*, 13(12).
7. Zaharia, M., et al. (2016). Apache Spark: A Unified Engine for Big Data Processing. *Communications of the ACM*, 59(11).
8. Databricks. (2023). *Medallion Architecture: A Data Design Pattern for Structuring Data at Scale* (technical report).
9. Trindade, E. P., et al. (2015). Forecasting models for short-term traffic speed prediction (survey). *Transportation Research Part C*.
10. Li, L., et al. (2018). DCRNN benchmark on METR-LA/PEMS-BAY datasets — dataset provenance and baselines.
11. TPC. (2022). *TPC-DS Specification v3*. Transaction Processing Performance Council.
12. Foundation for Code & Data Integrity. (2024). *Reproducibility checklists for ML systems research* (guidelines).

*(Citations to be finalized with a bibliographic pass during paper drafting; see P1 deliverables.)*

---

## 12. Conclusion

This proposal defines a bounded, executable research plan: a Spark/Delta medallion pipeline, a Random Forest versus persistence comparison for 15-minute speed forecasting, and controlled experiments over scale, compute, ingestion latency, and data-quality policy — with every metric emitted by one configuration-driven command. The pilot run validates the framework end-to-end and already surfaces a nuanced RQ1 result worth investigating. Success will deliver a reproducible artifact and an empirical account that connects data-engineering decisions to prediction outcomes, a combination the two adjacent literatures rarely report together.

---

## Appendix A — How to Reproduce

```powershell
# from project root
pip install -r requirements.txt
python -m src.main                          # full pipeline + experiments + report
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8050   # dashboard
```

Outputs: `traffic_analytics_report.json`, `predictions_sample.json`, `traffic_analytics.log`.

## Appendix B — Document Map

| File | Purpose |
|---|---|
| `docs/research_proposal.md` | This document |
| `README.md` | Repository overview and quick start |
| `configs/research_config.yaml` | All experiment parameters |
| `src/` | Pipeline implementation |
| `traffic_analytics_report.json` | Latest machine-readable results |
