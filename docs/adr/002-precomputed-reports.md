# ADR-002: Pre-Computed Reports vs. Live Raw Queries

- **Status:** Accepted
- **Date:** 2026-12-30

## Context

The raw Retailrocket event log is ~286 MB (2.75M rows). Querying it directly on every Streamlit interaction would slow down cold starts, require committing or hosting raw event logs with pseudonymous `visitorid` values, and complicate public cloud deployment.

## Decision

Run analytics offline in the batch pipeline and commit only lightweight, anonymized, aggregated report artifacts under `reports/` (plus `reports/manifest.json` for lineage and freshness). The dashboard loads `reports/` via `@st.cache_data`.

## Consequences

- Sub-second dashboard interactions and zero raw/pseudonymous data exposure on Streamlit Community Cloud.
- Introduces a freshness lag between source updates and published metrics, mitigated by the 24-hour Freshness SLA and red stale-data banner.
