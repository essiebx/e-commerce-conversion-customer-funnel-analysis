import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from pipeline.config import PipelineSettings, load_settings
from pipeline.contracts import (
    DataContractError,
    compute_file_sha256,
    validate_normalized_contract,
    validate_retailrocket_contract,
)
from pipeline.freshness import check_freshness
from pipeline.observability import PipelineMetrics
from pipeline.orchestration.dag import run_daily_dag
from pipeline.state import load_run_state, save_run_state
from pipeline.transformation.partitioning import write_date_partitions


class TestProductionScaffolding(unittest.TestCase):
    def test_config_loads_and_validates(self) -> None:
        settings = load_settings(
            {
                "FUNNEL_ENV": "production",
                "PIPELINE_MODE": "incremental",
                "FRESHNESS_SLA_HOURS": "12",
                "MAX_DROP_RATE": "0.02",
            }
        )
        self.assertEqual(settings.env, "production")
        self.assertEqual(settings.freshness_sla_hours, 12.0)

        with self.assertRaises(ValueError):
            load_settings({"FUNNEL_ENV": "invalid_env"})
        with self.assertRaises(ValueError):
            load_settings({"MAX_DROP_RATE": "1.5"})

    def test_retailrocket_contract_enforcement(self) -> None:
        valid = pd.DataFrame(
            [
                {"timestamp": 1433221332117, "visitorid": 100, "event": "view", "itemid": 42},
                {"timestamp": 1433221342117, "visitorid": 100, "event": "addtocart", "itemid": 42},
            ]
        )
        report = validate_retailrocket_contract(valid, strict=True)
        self.assertTrue(report.passed)

        bad_enum = pd.DataFrame(
            [{"timestamp": 1433221332117, "visitorid": 100, "event": "click", "itemid": 42}]
        )
        with self.assertRaises(DataContractError):
            validate_retailrocket_contract(bad_enum, strict=True)

        bad_ts = pd.DataFrame(
            [{"timestamp": 1000, "visitorid": 100, "event": "view", "itemid": 42}]
        )
        non_strict = validate_retailrocket_contract(bad_ts, strict=False)
        self.assertFalse(non_strict.passed)
        self.assertIn("timestamp_out_of_range", non_strict.drop_reasons)

    def test_normalized_contract_duplicate_event_id(self) -> None:
        df = pd.DataFrame(
            [
                {
                    "event_id": "EVT-1",
                    "user_id": "VIS-1",
                    "session_id": "SES-1",
                    "event_timestamp": "2025-05-01T10:00:00Z",
                    "campaign": "unknown",
                    "channel": "unknown",
                    "device": "unknown",
                    "stage": "product_view",
                    "cart_value": "0.00",
                    "revenue": "0.00",
                },
                {
                    "event_id": "EVT-1",
                    "user_id": "VIS-1",
                    "session_id": "SES-1",
                    "event_timestamp": "2025-05-01T10:05:00Z",
                    "campaign": "unknown",
                    "channel": "unknown",
                    "device": "unknown",
                    "stage": "cart",
                    "cart_value": "0.00",
                    "revenue": "0.00",
                },
            ]
        )
        with self.assertRaises(DataContractError):
            validate_normalized_contract(df, strict=True)

    def test_freshness_sla_evaluation(self) -> None:
        now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
        fresh_manifest = {"generated_at_utc": (now - timedelta(hours=6)).isoformat()}
        stale_manifest = {"generated_at_utc": (now - timedelta(hours=30)).isoformat()}

        fresh = check_freshness(fresh_manifest, sla_hours=24.0, now_utc=now)
        self.assertFalse(fresh.is_stale)
        self.assertAlmostEqual(fresh.age_hours or 0.0, 6.0, places=1)

        stale = check_freshness(stale_manifest, sla_hours=24.0, now_utc=now)
        self.assertTrue(stale.is_stale)
        self.assertIn("STALE DATA", stale.message)

        missing = check_freshness({}, sla_hours=24.0, now_utc=now)
        self.assertTrue(missing.is_stale)

    def test_observability_metrics_and_alerts(self) -> None:
        metrics = PipelineMetrics(run_id="run-test", rows_in=100, rows_out=90)
        metrics.record_drop("invalid_timestamp", 10)
        metrics.funnel_stage_users = {"product_view": 80, "purchase": 5}
        metrics.freshness_age_hours = 36.0
        alerts = metrics.evaluate_alerts(max_drop_rate=0.05, min_row_count=1, freshness_sla_hours=24.0)
        codes = {a["code"] for a in alerts}
        self.assertIn("HIGH_DROP_RATE", codes)
        self.assertIn("FRESHNESS_SLA_BREACH", codes)

        prom = metrics.to_prometheus_text()
        self.assertIn('funnel_pipeline_rows_in_total{run_id="run-test"} 100', prom)
        self.assertIn('funnel_stage_users{stage="product_view"} 80', prom)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "pipeline.prom"
            metrics.write_prometheus_textfile(out)
            self.assertTrue(out.exists())

    def test_partitioning_incremental_skip_and_backfill(self) -> None:
        df = pd.DataFrame(
            [
                {"event_id": "E1", "event_timestamp": "2025-05-01T10:00:00Z", "stage": "product_view"},
                {"event_id": "E2", "event_timestamp": "2025-05-02T11:00:00Z", "stage": "cart"},
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "partitions"
            first = write_date_partitions(df, pdir, mode="incremental")
            self.assertEqual(len(first.written_partitions), 2)
            self.assertEqual(len(first.skipped_partitions), 0)

            second = write_date_partitions(df, pdir, existing_hashes=first.partition_hashes, mode="incremental")
            self.assertEqual(len(second.written_partitions), 0)
            self.assertEqual(len(second.skipped_partitions), 2)

            third = write_date_partitions(df, pdir, existing_hashes=first.partition_hashes, mode="backfill")
            self.assertEqual(len(third.written_partitions), 2)

    def test_dag_idempotency_and_state_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_dir = root / "raw"
            processed_dir = root / "processed"
            reports_dir = root / "reports"
            raw_dir.mkdir(parents=True)
            reports_dir.mkdir(parents=True)

            source_csv = raw_dir / "events.csv"
            pd.DataFrame(
                [
                    {"timestamp": 1433221332117, "visitorid": 1, "event": "view", "itemid": 10},
                    {"timestamp": 1433221342117, "visitorid": 1, "event": "addtocart", "itemid": 10},
                    {"timestamp": 1433221352117, "visitorid": 1, "event": "transaction", "itemid": 10},
                ]
            ).to_csv(source_csv, index=False)

            manifest_path = reports_dir / "manifest.json"
            manifest_path.write_text(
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
                prometheus_enabled=True,
                prometheus_textfile_path=reports_dir / "metrics" / "funnel.prom",
            )

            first = run_daily_dag(events_file=source_csv, mode="incremental", settings=settings)
            self.assertFalse(first.skipped)
            self.assertEqual(first.status, "success")
            self.assertEqual(first.rows_out, 3)
            self.assertTrue(settings.prometheus_textfile_path.exists())
            self.assertEqual(first.source_sha256, compute_file_sha256(source_csv))

            second = run_daily_dag(events_file=source_csv, mode="incremental", settings=settings)
            self.assertTrue(second.skipped)
            self.assertEqual(second.status, "skipped_idempotent")

            state = load_run_state(settings.state_dir / "runs.json")
            self.assertEqual(state.last_run_id, first.run_id)
            save_run_state(settings.state_dir / "runs.json", state)

            backfill = run_daily_dag(events_file=source_csv, mode="backfill", settings=settings)
            self.assertFalse(backfill.skipped)
            self.assertEqual(backfill.status, "success")


if __name__ == "__main__":
    unittest.main()
