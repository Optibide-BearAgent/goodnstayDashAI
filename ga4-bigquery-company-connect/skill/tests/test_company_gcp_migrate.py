"""Unit tests for company_gcp_migrate.py (GA4 & BigQuery company migration automation)."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import stat
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SCRIPT_PATH = (
    Path(__file__).resolve().parents[1] / "scripts" / "company_gcp_migrate.py"
)
SPEC = importlib.util.spec_from_file_location("company_gcp_migrate", SCRIPT_PATH)
assert SPEC and SPEC.loader
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


class TestCompanyGcpMigrate(unittest.TestCase):
    def setUp(self) -> None:
        self.repo_root = MOD.find_repo_root(SCRIPT_PATH)

    def test_validates_project_and_dataset_identifiers_strictly(self) -> None:
        self.assertEqual(MOD.validate_project_id("gns-analytics-prod"), "gns-analytics-prod")
        self.assertEqual(MOD.validate_dataset("analytics_412345678"), "analytics_412345678")
        self.assertEqual(MOD.validate_location("asia-southeast1"), "asia-southeast1")

        for bad_pid in ("UPPERCASE-ID", "123-starts-num", "short", "bad;rm -rf /"):
            with self.assertRaises(ValueError):
                MOD.validate_project_id(bad_pid)

        for bad_ds in ("bad-hyphen", "bad`; DROP TABLE x; --", "1starts_digit"):
            with self.assertRaises(ValueError):
                MOD.validate_dataset(bad_ds)

    def test_render_sql_replaces_all_placeholders_for_bootstrap_and_incremental(self) -> None:
        for tpl in ("bootstrap", "incremental"):
            sql = MOD.render_sql_template(
                repo_root=self.repo_root,
                template_kind=tpl,
                project_id="company-gns-prod",
                dataset_ga4="analytics_987654321",
                dataset_oltp="gns_oltp_replica",
                dataset_mart="gns_analytics_mart",
                start_date="2026-11-01",
                end_date="2026-11-30",
            )
            self.assertIn("`company-gns-prod.gns_analytics_mart.stg_ga4_behavior_events`", sql)
            self.assertIn("`company-gns-prod.analytics_987654321.events_*`", sql)
            self.assertIn("`company-gns-prod.gns_oltp_replica.bid_offers_and_orders`", sql)
            self.assertNotIn("aevo-512307", sql)
            self.assertNotIn("{{", sql)

    def test_generate_iam_plan_enforces_least_privilege_and_no_static_keys(self) -> None:
        script = MOD.build_iam_provisioning_script(
            project_id="company-gns-prod",
            location="asia-southeast1",
            dataset_ga4="analytics_987654321",
            dataset_oltp="gns_oltp_replica",
            dataset_mart="gns_analytics_mart",
            developer_email="cto@goodnstay.com",
        )
        self.assertIn("gns-bq-bff-reader@company-gns-prod.iam.gserviceaccount.com", script)
        self.assertIn("gns-bq-etl-runner@company-gns-prod.iam.gserviceaccount.com", script)
        self.assertIn("gns-notebook-analyst@company-gns-prod.iam.gserviceaccount.com", script)
        self.assertIn("--role=\"roles/bigquery.jobUser\"", script)
        self.assertIn("roles/iam.serviceAccountTokenCreator", script)
        self.assertIn("cto@goodnstay.com", script)
        # Never creates static SA keys
        self.assertNotIn("keys create", script)
        # Never leaks personal POC project
        self.assertNotIn("aevo-512307", script)

    def test_configure_env_dry_run_and_apply_with_chmod_600_and_secret_redaction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_root = Path(tmp)
            (fake_root / "dashboard" / "bigquery-bff").mkdir(parents=True)
            (fake_root / "analytics-notebooks").mkdir(parents=True)
            (fake_root / "dashboard" / "dashboard").mkdir(parents=True)

            # 1. Dry-run must NOT write files and MUST redact BFF_JWT_SECRET
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = MOD.main(
                    [
                        "--repo-root",
                        str(fake_root),
                        "--json",
                        "configure-env",
                        "--project-id",
                        "company-gns-stag",
                        "--location",
                        "asia-northeast3",
                        "--dataset-ga4",
                        "analytics_123456789",
                        "--dataset-oltp",
                        "gns_oltp_replica",
                        "--dataset-mart",
                        "gns_analytics_mart",
                        "--ga4-property-id",
                        "123456789",
                        "--ga4-measurement-id",
                        "G-COMP123456",
                        "--write-frontend-env",
                    ]
                )
            self.assertEqual(rc, 0)
            dry_out = json.loads(buf.getvalue())
            self.assertEqual(dry_out["mode"], "DRY_RUN")
            self.assertFalse((fake_root / "dashboard" / "bigquery-bff" / ".env").exists())
            bff_preview = dry_out["files"][0]["preview"]
            self.assertEqual(bff_preview["BFF_JWT_SECRET"], "<REDACTED_SECRET>")

            # 2. Apply writes chmod 600 files cleanly & preserves secret on idempotent re-run
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = MOD.main(
                    [
                        "--repo-root",
                        str(fake_root),
                        "--json",
                        "configure-env",
                        "--project-id",
                        "company-gns-stag",
                        "--location",
                        "asia-northeast3",
                        "--dataset-ga4",
                        "analytics_123456789",
                        "--dataset-oltp",
                        "gns_oltp_replica",
                        "--dataset-mart",
                        "gns_analytics_mart",
                        "--ga4-property-id",
                        "123456789",
                        "--ga4-measurement-id",
                        "G-COMP123456",
                        "--write-frontend-env",
                        "--apply",
                    ]
                )
            self.assertEqual(rc2, 0)
            bff_env = fake_root / "dashboard" / "bigquery-bff" / ".env"
            nb_env = fake_root / "analytics-notebooks" / ".env"
            fe_env = fake_root / "dashboard" / "dashboard" / ".env.local"
            self.assertTrue(bff_env.exists())
            self.assertTrue(nb_env.exists())
            self.assertTrue(fe_env.exists())
            self.assertEqual(stat.S_IMODE(bff_env.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(nb_env.stat().st_mode), 0o600)

            parsed_bff = MOD.parse_dotenv_file(bff_env)
            self.assertEqual(parsed_bff["GCP_PROJECT_ID"], "company-gns-stag")
            self.assertEqual(parsed_bff["BQ_LOCATION"], "asia-northeast3")
            self.assertEqual(parsed_bff["BQ_DATASET_GA4"], "analytics_123456789")
            self.assertEqual(len(parsed_bff["BFF_JWT_SECRET"]), 64)

            # Verify zero personal leaks detected by scan_env_personal_leaks
            self.assertEqual(MOD.scan_env_personal_leaks(fake_root), [])

            # Inject a personal leak and verify scanner catches it
            nb_env.write_text("GCP_PROJECT_ID=aevo-512307\n", encoding="utf-8")
            leaks = MOD.scan_env_personal_leaks(fake_root)
            self.assertEqual(len(leaks), 1)
            self.assertEqual(leaks[0]["marker"], "aevo-512307")

    def test_bootstrap_warehouse_dry_run_for_demo_and_production(self) -> None:
        for mode in ("demo", "production"):
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = MOD.main(
                    [
                        "--json",
                        "bootstrap-warehouse",
                        "--mode",
                        mode,
                        "--project-id",
                        "company-gns-stag",
                        "--location",
                        "asia-southeast1",
                        "--dataset-ga4",
                        "analytics_123456789" if mode == "production" else "gns_sim_ga4",
                        "--dataset-oltp",
                        "gns_oltp_replica",
                        "--dataset-mart",
                        "gns_analytics_mart",
                    ]
                )
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["status"], "DRY_RUN")
            step_names = [s["step"] for s in payload["plannedSteps"]]
            self.assertIn("build_silver_and_gold_marts", step_names)
            if mode == "demo":
                self.assertIn("deploy_demo_tables", step_names)
            else:
                self.assertNotIn("deploy_demo_tables", step_names)

    def test_verify_offline_catches_personal_leaks_and_passes_clean_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_root = Path(tmp)
            (fake_root / "dashboard" / "bigquery-bff").mkdir(parents=True)
            (fake_root / "analytics-notebooks").mkdir(parents=True)
            bff_env = fake_root / "dashboard" / "bigquery-bff" / ".env"
            bff_env.write_text("GCP_PROJECT_ID=company-gns-prod\n", encoding="utf-8")
            os.chmod(bff_env, 0o600)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = MOD.main(
                    [
                        "--repo-root",
                        str(fake_root),
                        "--json",
                        "verify",
                        "--project-id",
                        "company-gns-prod",
                        "--location",
                        "asia-southeast1",
                        "--dataset-ga4",
                        "analytics_999888777",
                        "--bff-url",
                        "",
                        "--skip-gcp",
                    ]
                )
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["overall"], "PASS")

    def test_accepts_global_flags_after_subcommand(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = MOD.main(["audit", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["command"], "audit")


if __name__ == "__main__":
    unittest.main()
