import json
import random
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from pipeline.config import PipelineSettings
from pipeline.contracts import DataContractError, validate_retailrocket_contract
from pipeline.orchestration.dag import run_daily_dag
from scripts.analytics_engine import compute_chronological_funnel

ROOT = Path(__file__).resolve().parents[1]
REPORTS_DIR = ROOT / "reports"


class TestFunnelEdgeCasesAndMonotonicity(unittest.TestCase):
    def test_edge_cases_ties_null_negative_duplicates(self) -> None:
        events = pd.DataFrame(
            [
                # Same-second tie: view == cart == purchase
                {"event_id": "E1", "user_id": "U1", "stage": "product_view", "event_timestamp": "2025-05-01T10:00:00Z"},
                {"event_id": "E2", "user_id": "U1", "stage": "cart", "event_timestamp": "2025-05-01T10:00:00Z"},
                {"event_id": "E3", "user_id": "U1", "stage": "purchase", "event_timestamp": "2025-05-01T10:00:00Z"},
                # Multiple views before cart
                {"event_id": "E4", "user_id": "U2", "stage": "product_view", "event_timestamp": "2025-05-01T08:00:00Z"},
                {"event_id": "E5", "user_id": "U2", "stage": "product_view", "event_timestamp": "2025-05-01T08:05:00Z"},
                {"event_id": "E6", "user_id": "U2", "stage": "cart", "event_timestamp": "2025-05-01T08:10:00Z"},
                # Direct purchase without view (excluded from view-anchored funnel)
                {"event_id": "E7", "user_id": "U3", "stage": "purchase", "event_timestamp": "2025-05-01T09:00:00Z"},
                # Null user_id (must be ignored)
                {"event_id": "E8", "user_id": None, "stage": "product_view", "event_timestamp": "2025-05-01T09:00:00Z"},
                # Duplicate cart event
                {"event_id": "E6", "user_id": "U2", "stage": "cart", "event_timestamp": "2025-05-01T08:10:00Z"},
                # Out-of-order purchase before view
                {"event_id": "E9", "user_id": "U4", "stage": "purchase", "event_timestamp": "2025-05-01T07:00:00Z"},
                {"event_id": "E10", "user_id": "U4", "stage": "product_view", "event_timestamp": "2025-05-01T07:30:00Z"},
            ]
        )
        funnel = compute_chronological_funnel(events)
        counts = funnel["users"].tolist()
        self.assertEqual(counts, [3, 2, 1])
        self.assertGreaterEqual(counts[0], counts[1])
        self.assertGreaterEqual(counts[1], counts[2])

    def test_negative_timestamp_rejected_by_contract(self) -> None:
        bad = pd.DataFrame([{"timestamp": -1000, "visitorid": 1, "event": "view", "itemid": 10}])
        with self.assertRaises(DataContractError):
            validate_retailrocket_contract(bad, strict=True)

    def test_monotonicity_property_across_random_streams(self) -> None:
        rng = random.Random(42)
        stages = ["product_view", "cart", "purchase"]
        for _ in range(25):
            rows = []
            for idx in range(60):
                day = rng.randint(1, 5)
                hour = rng.randint(0, 23)
                minute = rng.randint(0, 59)
                rows.append(
                    {
                        "event_id": f"E{idx}",
                        "user_id": f"U{rng.randint(1, 15)}",
                        "stage": rng.choice(stages),
                        "event_timestamp": f"2025-05-{day:02d}T{hour:02d}:{minute:02d}:00Z",
                    }
                )
            funnel = compute_chronological_funnel(pd.DataFrame(rows))
            counts = funnel["users"].tolist()
            self.assertGreaterEqual(counts[0], counts[1])
            self.assertGreaterEqual(counts[1], counts[2])


class TestIntegration1kFixture(unittest.TestCase):
    def test_end_to_end_pipeline_1k_rows(self) -> None:
        rng = random.Random(123)
        base_ms = 1433221332000
        rows = []
        event_choices = ["view", "view", "view", "view", "addtocart", "transaction"]
        for i in range(1000):
            rows.append(
                {
                    "timestamp": base_ms + i * 60_000,
                    "visitorid": rng.randint(1, 200),
                    "event": rng.choice(event_choices),
                    "itemid": rng.randint(1000, 1050),
                }
            )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_dir = root / "raw"
            processed_dir = root / "processed"
            reports_dir = root / "reports"
            raw_dir.mkdir(parents=True)
            reports_dir.mkdir(parents=True)

            source_csv = raw_dir / "events.csv"
            pd.DataFrame(rows).to_csv(source_csv, index=False)
            (reports_dir / "manifest.json").write_text(
                json.dumps({"generated_at_utc": datetime.now(timezone.utc).isoformat()}),
                encoding="utf-8",
            )

            settings = PipelineSettings(
                raw_data_dir=raw_dir,
                processed_data_dir=processed_dir,
                partitions_dir=processed_dir / "partitions",
                state_dir=processed_dir / ".state",
                reports_dir=reports_dir,
                metrics_dir=reports_dir / "metrics",
            )

            result = run_daily_dag(events_file=source_csv, mode="incremental", settings=settings)
            self.assertEqual(result.status, "success")
            self.assertEqual(result.rows_in, 1000)
            self.assertEqual(result.rows_out, 1000)
            self.assertGreaterEqual(result.partitions_written, 1)
            self.assertTrue((processed_dir / "data_quality_summary.csv").exists())


class TestReportContracts(unittest.TestCase):
    def test_manifest_json_contract(self) -> None:
        manifest_path = REPORTS_DIR / "manifest.json"
        self.assertTrue(manifest_path.exists())
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        for key in (
            "generated_at_utc",
            "total_events",
            "unique_visitors",
            "total_transactions",
            "attribution_window_hours",
        ):
            self.assertIn(key, data)

    def test_funnel_summary_csv_contract(self) -> None:
        funnel_path = REPORTS_DIR / "funnel_summary.csv"
        self.assertTrue(funnel_path.exists())
        df = pd.read_csv(funnel_path)
        for col in (
            "stage",
            "stage_label",
            "users",
            "step_conversion_rate",
            "overall_conversion_rate",
            "drop_off_users",
            "drop_off_rate",
        ):
            self.assertIn(col, df.columns)
        counts = df["users"].tolist()
        self.assertEqual(counts, sorted(counts, reverse=True))


if __name__ == "__main__":
    unittest.main()
