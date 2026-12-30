# Service Level Objectives (SLOs)

| Dimension | Metric | Target SLO | Alert Threshold |
| :--- | :--- | :--- | :--- |
| **Freshness** | Age of `reports/manifest.json` (`generated_at_utc`) | `<= 24 hours` | Red banner in dashboard + `FRESHNESS_SLA_BREACH` alert |
| **Pipeline Success Rate** | Scheduled daily DAG runs completing with `status=success` or `skipped_idempotent` | `>= 99.0%` (30-day rolling) | Any consecutive 2 failures |
| **Data Quality Drop Rate** | `rows_dropped / rows_in` per pipeline run | `<= 5.0%` | `HIGH_DROP_RATE` warning alert |
| **Minimum Row Count** | `rows_out` per non-empty run | `>= 1` (configurable via `MIN_ROW_COUNT`) | `LOW_ROW_COUNT` critical alert |
| **Dashboard Availability** | Streamlit app HTTP `/_stcore/health` | `>= 99.5%` | Container healthcheck restart |
| **Cold Start / Load** | Cached report load from `reports/` | `< 3 seconds` | Investigate oversized report CSVs |
