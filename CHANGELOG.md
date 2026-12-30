# Changelog

All notable changes to this project are documented in this file. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Daily DAG orchestration (`pipeline/orchestration/dag.py`) with `--mode incremental|backfill` and `--dry-run`.
- Data contracts (`pipeline/contracts.py`) with schema, nullability, enum, timestamp-range, and SHA-256 checks.
- Idempotency watermark store (`pipeline/state.py`) and date-partitioned storage (`pipeline/transformation/partitioning.py`).
- Structured JSON logging and Prometheus textfile metrics (`pipeline/observability.py`).
- Freshness SLA checker (`pipeline/freshness.py`) with red stale-data banner in `app.py`.
- Typed environment config (`pipeline/config.py`) and `.env.example`.
- Statistical rigor helpers (`analytics/statistics.py`): Wilson CIs, two-proportion z-test, sensitivity windows (unbounded, 7d, 30d, 30-min session), item-consistent funnel, unattributed visitors, and cohort retention.
- `pyproject.toml`, `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `Makefile`, `.pre-commit-config.yaml`, `.github/dependabot.yml`.
- Documentation: `docs/data_dictionary.md`, `docs/runbook.md`, `docs/architecture.md`, `docs/slo.md`, `docs/adr/001–003`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`.
- Expanded tests covering production scaffolding, methodology edge cases, monotonicity, 1k-row integration, and report schema contracts.

### Changed
- Reconciled `README.md` funnel summary numbers with `reports/funnel_summary.csv`.
- Hardened `.streamlit/config.toml` with `enableXsrfProtection = true`.
- Expanded `.github/workflows/tests.yml` with lint, type-check, coverage gate, security scans, license audit, SBOM, and smoke test jobs.

### Removed
- Removed accidental stray PostScript artifact `os` from repository root.

## [1.0.0] - 2026-12-10
- Initial release with chronological funnel engine, Retailrocket pipeline, SQL analytics library, notebooks, and Retaillytics Streamlit dashboard.
