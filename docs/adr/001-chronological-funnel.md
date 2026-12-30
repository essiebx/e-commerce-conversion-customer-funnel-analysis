# ADR-001: Chronological Funnel vs. Naive Distinct-User Funnel

- **Status:** Accepted
- **Date:** 2026-12-30

## Context

Naive funnel implementations count distinct users at each stage independently (`COUNT(DISTINCT user_id) WHERE stage = k`). That allows out-of-order journeys (such as purchasing before adding to cart or viewing after purchasing) to inflate conversion rates.

## Decision

Count a user at stage `k` only when they have a qualifying event at stage `k` with a UTC timestamp greater than or equal to their earliest qualifying event at stage `k - 1`. Break same-second timestamp ties deterministically using `stage_priority` (`landing < product_view < cart < checkout < purchase`), then original row order.

## Consequences

- Prevents impossible stage skips and guarantees monotonicity (`users(view) >= users(cart) >= users(purchase)`).
- Slightly stricter and more realistic than naive counts; requires documenting direct-to-cart / unattributed visitors (~3,401 in Retailrocket) explicitly.
