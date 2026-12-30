import unittest

import pandas as pd

from analytics.statistics import (
    assign_sessions,
    compute_cohort_matrix,
    compute_funnel_sensitivity,
    compute_item_consistent_funnel,
    compute_unattributed_visitors,
    two_proportion_z_test,
    wilson_interval,
)


class TestStatisticalMethodology(unittest.TestCase):
    def setUp(self) -> None:
        self.events = pd.DataFrame(
            [
                # U1: same-item journey within 20 min (single session)
                {"user_id": "U1", "item_id": "A", "stage": "product_view", "event_timestamp": "2025-05-01T10:00:00Z"},
                {"user_id": "U1", "item_id": "A", "stage": "cart", "event_timestamp": "2025-05-01T10:10:00Z"},
                {"user_id": "U1", "item_id": "A", "stage": "purchase", "event_timestamp": "2025-05-01T10:20:00Z"},
                # U2: cross-item journey spaced 40 days apart (counts in unbounded, not 7d/30d/session)
                {"user_id": "U2", "item_id": "A", "stage": "product_view", "event_timestamp": "2025-05-01T08:00:00Z"},
                {"user_id": "U2", "item_id": "B", "stage": "cart", "event_timestamp": "2025-06-15T08:00:00Z"},
                {"user_id": "U2", "item_id": "B", "stage": "purchase", "event_timestamp": "2025-06-16T08:00:00Z"},
                # U3: tie-break same second (purchase listed before view in raw order)
                {"user_id": "U3", "item_id": "C", "stage": "cart", "event_timestamp": "2025-05-02T12:00:00Z"},
                {"user_id": "U3", "item_id": "C", "stage": "product_view", "event_timestamp": "2025-05-02T12:00:00Z"},
                # U4: direct-to-cart (no view at all -> unattributed)
                {"user_id": "U4", "item_id": "D", "stage": "cart", "event_timestamp": "2025-05-03T09:00:00Z"},
                {"user_id": "U4", "item_id": "D", "stage": "purchase", "event_timestamp": "2025-05-03T09:05:00Z"},
            ]
        )

    def test_wilson_interval_and_z_test(self) -> None:
        ci = wilson_interval(23, 1000)
        self.assertAlmostEqual(ci.rate, 0.023, places=4)
        self.assertLess(ci.lower, ci.rate)
        self.assertGreater(ci.upper, ci.rate)

        sig = two_proportion_z_test(50, 1000, 10, 1000)
        self.assertTrue(sig.significant_005)
        self.assertLess(sig.p_value, 0.001)

        non_sig = two_proportion_z_test(10, 100, 11, 100)
        self.assertFalse(non_sig.significant_005)

    def test_unattributed_visitors(self) -> None:
        unattr = compute_unattributed_visitors(self.events)
        self.assertEqual(unattr["total_unique_visitors"], 4)
        self.assertEqual(unattr["view_visitors"], 3)
        self.assertEqual(unattr["unattributed_visitors"], 1)
        self.assertEqual(unattr["direct_cart_no_view_visitors"], 1)
        self.assertEqual(unattr["direct_purchase_no_view_visitors"], 1)

    def test_sessionization_and_sensitivity(self) -> None:
        sess = assign_sessions(self.events, timeout_minutes=30)
        u2_sessions = sess.loc[sess["user_id"] == "U2", "derived_session_id"].nunique()
        self.assertEqual(u2_sessions, 3)

        sensitivity = compute_funnel_sensitivity(
            self.events,
            windows_hours=(None, 168.0, 720.0),
            session_timeout_minutes=30,
        )
        by_def = sensitivity.set_index("definition")
        # Unbounded credits U1 & U2; 7d/30d/session credit only U1
        self.assertEqual(int(by_def.loc["unbounded", "purchase_entities"]), 2)
        self.assertEqual(int(by_def.loc["7d_window", "purchase_entities"]), 1)
        self.assertEqual(int(by_def.loc["30d_window", "purchase_entities"]), 1)
        self.assertEqual(int(by_def.loc["session_30m", "purchase_entities"]), 1)

    def test_item_consistent_funnel_delta(self) -> None:
        res = compute_item_consistent_funnel(self.events, window_hours=None)
        self.assertEqual(res["user_level"]["purchase"], 2)
        self.assertEqual(res["item_consistent"]["purchase"], 1)
        self.assertEqual(res["cross_item_purchase_delta"], 1)

    def test_cohort_matrix(self) -> None:
        cohorts = compute_cohort_matrix(self.events, freq="M")
        self.assertEqual(len(cohorts), 1)
        self.assertEqual(int(cohorts.iloc[0]["acquired_viewers"]), 3)
        self.assertEqual(int(cohorts.iloc[0]["purchasers"]), 2)


if __name__ == "__main__":
    unittest.main()
