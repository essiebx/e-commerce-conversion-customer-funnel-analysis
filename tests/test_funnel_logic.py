import unittest
import pandas as pd

from scripts.analytics_engine import (
    build_experiment_opportunities,
    compute_activity_heatmap,
    compute_chronological_funnel,
    compute_conversion_trends,
    compute_item_performance,
    compute_purchase_latency,
    compute_stage_abandonment,
    extract_funnel_kpis,
)
from scripts.analyze_funnel import compute_legacy_opportunity


class TestFunnelAnalytics(unittest.TestCase):
    def setUp(self) -> None:
        self.sample_events = pd.DataFrame(
            [
                # User 1: valid full chronological journey (30m view->cart, 15m cart->purchase)
                {"event_id": "E1", "user_id": "U1", "item_id": "I100", "stage": "product_view", "event_timestamp": "2025-05-01T10:00:00Z"},
                {"event_id": "E2", "user_id": "U1", "item_id": "I100", "stage": "cart", "event_timestamp": "2025-05-01T10:30:00Z"},
                {"event_id": "E3", "user_id": "U1", "item_id": "I100", "stage": "purchase", "event_timestamp": "2025-05-01T10:45:00Z"},
                # User 1 second purchase: must not double-count user in funnel
                {"event_id": "E4", "user_id": "U1", "item_id": "I100", "stage": "purchase", "event_timestamp": "2025-05-01T11:00:00Z"},
                # User 2: views and adds to cart, abandons before purchase
                {"event_id": "E5", "user_id": "U2", "item_id": "I200", "stage": "product_view", "event_timestamp": "2025-05-01T12:00:00Z"},
                {"event_id": "E6", "user_id": "U2", "item_id": "I200", "stage": "cart", "event_timestamp": "2025-05-01T12:10:00Z"},
                # User 3: out-of-order purchase before cart (must be excluded from purchase progression)
                {"event_id": "E7", "user_id": "U3", "item_id": "I100", "stage": "product_view", "event_timestamp": "2025-05-02T09:00:00Z"},
                {"event_id": "E8", "user_id": "U3", "item_id": "I100", "stage": "purchase", "event_timestamp": "2025-05-02T09:05:00Z"},
                {"event_id": "E9", "user_id": "U3", "item_id": "I100", "stage": "cart", "event_timestamp": "2025-05-02T09:10:00Z"},
                # User 4: view only
                {"event_id": "E10", "user_id": "U4", "item_id": "I300", "stage": "product_view", "event_timestamp": "2025-05-02T14:00:00Z"},
            ]
        )

    def test_chronological_funnel_and_kpis(self) -> None:
        funnel = compute_chronological_funnel(self.sample_events)
        self.assertEqual(funnel["users"].tolist(), [4, 3, 1])
        self.assertAlmostEqual(funnel.loc[1, "step_conversion_rate"], 0.75, places=4)
        self.assertAlmostEqual(funnel.loc[2, "step_conversion_rate"], 1 / 3, places=4)
        self.assertAlmostEqual(funnel.loc[2, "overall_conversion_rate"], 0.25, places=4)

        kpis = extract_funnel_kpis(funnel, total_unique_visitors=4, total_transactions=2)
        self.assertEqual(kpis.unique_visitors, 4)
        self.assertEqual(kpis.total_transactions, 2)
        self.assertEqual(kpis.purchasers, 1)
        self.assertAlmostEqual(kpis.add_to_cart_rate, 0.75, places=4)
        self.assertAlmostEqual(kpis.cart_to_purchase_rate, 1 / 3, places=4)

    def test_stage_abandonment_and_opportunities(self) -> None:
        funnel = compute_chronological_funnel(self.sample_events)
        abandonment = compute_stage_abandonment(funnel)
        self.assertEqual(len(abandonment), 2)
        self.assertEqual(abandonment["abandoned_users"].tolist(), [1, 2])
        self.assertEqual(abandonment["is_highest_abandonment"].tolist(), [False, True])

        legacy_opp = compute_legacy_opportunity(abandonment)
        self.assertEqual(legacy_opp["from_stage"].tolist(), ["product_view", "cart"])

        experiments = build_experiment_opportunities(abandonment)
        self.assertFalse(experiments.empty)
        self.assertIn("incremental_users_1pct_lift", experiments.columns)

    def test_trends_latency_heatmap_and_items(self) -> None:
        daily = compute_conversion_trends(self.sample_events, freq="D")
        self.assertEqual(len(daily), 2)
        self.assertAlmostEqual(daily.loc[0, "overall_conversion_rate"], 0.5, places=4)

        latency = compute_purchase_latency(self.sample_events, attribution_window_hours=24.0)
        v2c = latency.loc[latency["transition"] == "Product View → Add to Cart"]
        self.assertEqual(len(v2c), 3)
        c2p = latency.loc[latency["transition"] == "Add to Cart → Transaction"]
        self.assertEqual(len(c2p), 1)
        self.assertAlmostEqual(c2p["latency_minutes"].iloc[0], 15.0, places=2)

        heatmap = compute_activity_heatmap(self.sample_events)
        self.assertEqual(int(heatmap["total_events"].sum()), 10)

        items = compute_item_performance(self.sample_events, top_n=5)
        self.assertEqual(items.iloc[0]["item_id"], "I100")
        self.assertEqual(int(items.iloc[0]["product_views"]), 2)


if __name__ == "__main__":
    unittest.main()