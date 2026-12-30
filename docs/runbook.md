# Operations Runbook

## 1. Routine Daily Execution

The daily DAG (`0 6 * * *` UTC) executes `extract → validate → transform → funnel → report → publish`:

```bash
python -m pipeline.orchestration.dag --events-file data/raw/retailrocket/events.csv --mode incremental
```

Check idempotency without writing files:

```bash
python -m pipeline.orchestration.dag --events-file data/raw/retailrocket/events.csv --dry-run
```

## 2. Backfill Procedure

Use `--mode backfill` when reprocessing historical data after a bug fix, contract change, or methodology update:

1. Take a backup of `reports/` and `data/processed/.state/runs.json`.
2. Run the DAG in backfill mode:
   ```bash
   python -m pipeline.orchestration.dag --events-file data/raw/retailrocket/events.csv --mode backfill
   ```
3. Regenerate published summary artifacts:
   ```bash
   python scripts/analyze_funnel.py
   ```
4. Verify unit tests and freshness check:
   ```bash
   python -m unittest discover -s tests -v
   ```

## 3. Rollback Procedure

If a published report batch produces anomalous conversion rates or fails DQ checks:

1. Identify the last known-good Git commit affecting `reports/`:
   ```bash
   git log -n 5 -- reports/
   ```
2. Restore the last known-good report artifacts:
   ```bash
   git checkout <good-sha> -- reports/
   ```
3. Restore the previous watermark state (`data/processed/.state/runs.json`) before re-running the pipeline.
4. Confirm the dashboard renders cleanly and clears any stale-data banner.

## 4. Incident Response: Freshness SLA Breach

The dashboard displays a red banner whenever `reports/manifest.json` is older than `FRESHNESS_SLA_HOURS` (default `24h`) or missing `generated_at_utc`.

1. Inspect the latest GitHub Actions `refresh-reports.yml` run or container logs (`LOG_FORMAT=json`).
2. Verify source availability (`data/raw/retailrocket/events.csv`). Note: public deployments intentionally exclude raw CSVs; refresh requires supplying the source file locally or via private object storage.
3. Check Prometheus alert counters (`funnel_pipeline_rows_dropped_total`, `funnel_pipeline_freshness_age_hours`).
4. Trigger a manual refresh once the root cause is resolved.

## 5. Data Retention & Access

- **Raw data (`data/raw/`):** Never committed to Git; retain 1 year in encrypted private storage.
- **Processed partitions (`data/processed/partitions/`):** Retain 1 year; re-derivable from raw via `--mode backfill`.
- **Aggregated reports (`reports/`):** Retain indefinitely; contains only anonymized aggregate metrics (no PII).
