from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from inventory import index, reconcile, report

SUPPLIERS = json.loads(Path("fixtures/suppliers.json").read_text())
HISTORY = json.loads(Path("evidence/history.json").read_text())
ROW = HISTORY[0]["observed"]
NOW = datetime(2026, 12, 20, 6, tzinfo=timezone.utc)


class Inventory(unittest.TestCase):
    def test_release_sequence(self):
        self.assertEqual(
            [r["phase"] for r in HISTORY],
            ["initial", "renewed", "deployed", "reverted", "restored"],
        )
        for entry in HISTORY:
            self.assertEqual(
                reconcile(SUPPLIERS, [entry["observed"]], NOW), entry["findings"]
            )
        self.assertEqual([len(e["findings"]) for e in HISTORY], [0, 1, 0, 1, 0])
        self.assertEqual(HISTORY[3]["observed"]["served"], ROW["issued"])
        self.assertNotEqual(HISTORY[-1]["observed"]["served"], ROW["issued"])
        self.assertEqual(report(HISTORY), Path("evidence/report.md").read_text())

    def test_duplicate_dns(self):
        for rows in ([], [ROW, dict(ROW, dns="ORDERS.TEST.")]):
            with self.assertRaises(ValueError):
                index(rows)

    def test_missing_supplier_and_deployment(self):
        findings = reconcile([dict(SUPPLIERS[0], dns="other.test")], [ROW], NOW)
        self.assertEqual(len(findings), 2)
        self.assertIn("orders.test: unregistered endpoint", findings)

    def test_metadata_drift(self):
        for key in ("owner", "issuer", "supplier", "renewal"):
            self.assertEqual(
                reconcile(SUPPLIERS, [{**ROW, key: ""}], NOW),
                ["orders.test: check " + key],
            )

    def test_fingerprints_and_dates(self):
        for key, value in (
            ("issued", ""),
            ("served", "abc"),
            ("renew_at", ROW["expires"]),
            ("expires", "2030-01-01"),
        ):
            with self.assertRaises(ValueError):
                reconcile(SUPPLIERS, [{**ROW, key: value}], NOW)

    def test_exact_expiry_and_renewal(self):
        for field, message in (("expires", "expired"), ("renew_at", "renewal overdue")):
            when = datetime.fromisoformat(ROW[field])
            self.assertEqual(
                reconcile(SUPPLIERS, [ROW], when), ["orders.test: " + message]
            )

    def test_cli_changes_and_gates(self):
        fresh = dict(
            ROW, expires="2090-01-02T00:00:00Z", renew_at="2090-01-01T00:00:00Z"
        )
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "rows.json"
            old = Path(temp) / "previous.json"
            old.write_text(json.dumps([ROW]))
            for expected, record in ((0, fresh), (1, dict(fresh, owner="unknown"))):
                path.write_text(json.dumps([record]))
                run = subprocess.run(
                    [
                        "python3",
                        "inventory.py",
                        "fixtures/suppliers.json",
                        path,
                        "--previous",
                        old,
                    ],
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(run.returncode, expected)
                self.assertIn(
                    "renew_at", json.loads(run.stdout)["changes"]["orders.test"]
                )


class Recovery(unittest.TestCase):
    def test_rollout_failure_recovers_and_propagates(self):
        from unittest.mock import patch, call
        from rehearsal import promote

        with (
            patch("rehearsal.deploy", side_effect=[TimeoutError(), None]) as deploy,
            patch("rehearsal.served", return_value="old"),
        ):
            with self.assertRaises(TimeoutError):
                promote("ca", "old", "new", None)
            self.assertEqual(
                deploy.call_args_list, [call("release-two"), call("release-one")]
            )

    def test_failed_probe_does_not_claim_recovery(self):
        from unittest.mock import Mock, patch
        from rehearsal import promote

        with (
            patch("rehearsal.deploy"),
            patch("rehearsal.served", return_value="unexpected"),
        ):
            with self.assertRaisesRegex(RuntimeError, "last known good"):
                promote("ca", "old", "new", Mock(side_effect=ValueError()))
