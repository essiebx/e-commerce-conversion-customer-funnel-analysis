# ADR-003: Multi-Window Funnel Definitions (Unbounded, 7d, 30d, Session)

- **Status:** Accepted
- **Date:** 2026-12-30

## Context

The original funnel used an unbounded user-level window across the full dataset timespan (May–Sep 2015), which can over-credit long-gap repeat visits compared to standard 7-day or 30-minute session-scoped web analytics benchmarks.

## Decision

Retain the unbounded chronological funnel for backward compatibility with published summaries, while providing `analytics/statistics.py` to report **7-day**, **30-day**, and **30-minute inactivity session-scoped** funnels alongside **item-consistent** (`user_id`, `item_id`) progression and Wilson 95% confidence intervals.

## Consequences

- Preserves historical comparability while giving analysts benchmark-aligned conversion figures.
- Delta between user-level and item-consistent funnels exposes cross-item browse-to-buy behavior as an additional insight.
