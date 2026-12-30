# Data Dictionary

This document defines the schemas, validation rules, deduplication policy, and retention expectations for the E-Commerce Conversion & Customer Funnel Analysis project.

## 1. Raw Source Tables (Retailrocket)

### `events.csv`
| Column | Type | Nullable | Description |
| :--- | :--- | :---: | :--- |
| `timestamp` | `int64` | No | Unix epoch timestamp in **milliseconds** (normalized to UTC on ingestion). |
| `visitorid` | `int64` | No | Anonymized visitor identifier (non-negative). |
| `event` | `enum` | No | Interaction type: `view`, `addtocart`, `transaction`. |
| `itemid` | `int64` | No | Product identifier (non-negative; cross-checked against `item_properties` when available). |
| `transactionid` | `float64` / `int64` | Yes | Order identifier. Present **only** on `transaction` events. |

### `item_properties_part1.csv` / `item_properties_part2.csv` (Optional enrichment)
| Column | Type | Nullable | Description |
| :--- | :--- | :---: | :--- |
| `timestamp` | `int64` | No | Snapshot timestamp (ms epoch, UTC). |
| `itemid` | `int64` | No | Product identifier joining to `events.itemid`. |
| `property` | `string` | No | Attribute name (e.g., `categoryid`, `available`). |
| `value` | `string` | Yes | Attribute value (may be hashed for proprietary attributes). |

### `category_tree.csv` (Optional enrichment)
| Column | Type | Nullable | Description |
| :--- | :--- | :---: | :--- |
| `categoryid` | `int64` | No | Category identifier. |
| `parentid` | `int64` | Yes | Parent category identifier (`NULL` for root nodes). |

## 2. Normalized Funnel Event Schema

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `event_id` | `VARCHAR(50)` | `PRIMARY KEY`, unique | Deterministic synthetic event key (`EVT-0000001`). |
| `user_id` | `VARCHAR(50)` | `NOT NULL` | Standardized visitor ID (`VIS-00000001`). |
| `session_id` | `VARCHAR(50)` | `NOT NULL` | Session ID (default visitor-scoped in legacy raw output; 30-min inactivity sessions computed via `analytics.statistics.assign_sessions`). |
| `event_timestamp` | `TIMESTAMP` | `NOT NULL`, UTC | ISO 8601 UTC event timestamp. |
| `campaign` | `VARCHAR(100)` | `NOT NULL` | Marketing campaign (`unknown` for Retailrocket). |
| `channel` | `VARCHAR(100)` | `NOT NULL` | Acquisition channel (`unknown` for Retailrocket). |
| `device` | `VARCHAR(50)` | `NOT NULL` | Client device (`unknown` for Retailrocket). |
| `stage` | `ENUM` | `NOT NULL` | `landing`, `product_view`, `cart`, `checkout`, `purchase`. |
| `cart_value` | `NUMERIC(12,2)` | `DEFAULT 0` | Unit indicator (`1.00` for purchase events; **not** currency). |
| `revenue` | `NUMERIC(12,2)` | `DEFAULT 0` | Unit indicator (`1.00` for purchase events; **not** currency). |

## 3. Policies

- **Timezone & Tie-Breaking Policy:** All timestamps are ingested and compared in **UTC**. When two events share the exact same second-level timestamp, deterministic tie-breaking orders by `stage_priority` (`landing=0 < product_view=1 < cart=2 < checkout=3 < purchase=4`), then original row order.
- **Deduplication Policy:** Exact source duplicates should be deduplicated on the semantic key `(visitorid, itemid, event, timestamp)` (keeping the first occurrence). Note: in the Retailrocket snapshot, `reports/data_quality_summary.csv` reports `0` excluded rows after synthetic `event_id` assignment.
- **Referential Integrity:** `visitorid` and `itemid` must be non-null, non-negative integers; `transactionid` is expected only on `transaction` events. When `item_properties` is loaded, verify `events.itemid` coverage and report orphan IDs.
- **Unattributed / Direct Visitors:** Visitors who emit `cart` or `purchase` without any prior `product_view` are excluded from the view-anchored funnel (~3,401 in Retailrocket: `1,407,580` total visitors vs. `1,404,179` viewers) and quantified explicitly via `analytics.statistics.compute_unattributed_visitors`.
- **Storage & Scaling Path:** CSV + pandas is sufficient for the 2.75M-row (286 MB) Retailrocket snapshot. Above ~10M rows, migrate partitioned storage (`data/processed/partitions/event_date=YYYY-MM-DD/`) to **Parquet + DuckDB/Polars** for columnar compression and predicate pushdown, and migrate `sql/` transformations to **dbt** for lineage, schema tests, and documentation.
- **Retention Policy:**
  - Raw immutable snapshots: `1 year`
  - Date-partitioned processed events: `1 year`
  - Aggregated report marts (`reports/`): `indefinite` (lightweight, anonymized, no PII)
