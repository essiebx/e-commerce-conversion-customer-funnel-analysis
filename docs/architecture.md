# System Architecture

The E-Commerce Conversion & Customer Funnel Analysis service separates batch data processing from lightweight dashboard serving so public deployments remain fast, reproducible, and free of raw event data.

```mermaid
flowchart LR
    Raw["Raw Events (CSV / Archive)"] --> Extract["Extract (extract.py)"]
    Extract --> Contract["Data Contract (contracts.py)"]
    Contract --> Transform["Normalize & Clean (transform_data.py, clean_data.py)"]
    Transform --> Partitions["Date Partitions (event_date=YYYY-MM-DD)"]
    Partitions --> Engine["Chronological Funnel Engine (analytics_engine.py, statistics.py)"]
    Engine --> Reports["Aggregated Reports (reports/*.csv, manifest.json)"]
    Reports --> Dashboard["Streamlit Dashboard (app.py)"]
    Extract -. "SHA-256 Watermark" .-> State["Run State (runs.json)"]
    Transform -. "JSON Logs & Prometheus" .-> Obs["Observability (observability.py)"]
    Reports -. "Freshness SLO" .-> Banner["SLA Banner (freshness.py)"]
```

## Components

- **`pipeline/`**: Config validation, ingestion, data contracts, cleaning, date partitioning, idempotency state, structured logging/metrics, freshness checks, and daily DAG orchestration.
- **`analytics/`**: Statistical rigor module (Wilson CIs, two-proportion z-test, sensitivity windows, item-consistent funnel, unattributed visitors, cohorts).
- **`scripts/`**: Batch analytics engine and report generator producing lightweight CSV/JSON artifacts.
- **`reports/`**: Committed, anonymized aggregate artifacts serving as the contract between the pipeline and the Streamlit dashboard.
- **`app.py` / `pages_retaillytics.py`**: Interactive Streamlit application with caching, defensive error handling, Wilson CIs, and stale-data SLA banner.
- **`bi/` vs. `analytics/`**: `bi/` holds documentation/guidelines for external BI dashboard exports (e.g., Power BI / Tableau), whereas `analytics/` holds reusable Python statistical and metric code.
