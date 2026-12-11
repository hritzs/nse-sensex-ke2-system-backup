import contextlib
from datetime import datetime
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from scripts import bod_manager as bod

DAY = "2026-10-30"


class Clock:
    @staticmethod
    def now(tz):
        return datetime(2026, 10, 30, 10, 0, tzinfo=tz)

    fromtimestamp = staticmethod(datetime.fromtimestamp)


def inputs(root, content=b"validated"):
    stamp = datetime(2026, 10, 29, 8, 0, tzinfo=bod.IST).timestamp()
    for relative in bod.INPUT_PATHS:
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        os.utime(target, (stamp, stamp))


class BodFallbackTests(unittest.TestCase):
    def test_stale_dates_warn_and_fallback_errors_are_visible(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            inputs(root)
            (root / "input_fallbacks.txt").write_text("Share unavailable; using cached LUT\n")
            with contextlib.redirect_stderr(io.StringIO()) as stderr:
                dates, warnings = bod.input_warnings(root, Clock.now(bod.IST))
            self.assertEqual(dates["GreekTokens.csv"], "2026-10-29")
            self.assertEqual(len(warnings), 3)
            self.assertIn("system date is 2026-10-30", stderr.getvalue())
            self.assertIn("Share unavailable", stderr.getvalue())

    def test_today_inputs_have_no_stale_warning(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            inputs(root)
            stamp = Clock.now(bod.IST).timestamp()
            for name in ("GreekTokens.csv", "BSEIndexTokens.csv"):
                os.utime(root / "data/reference_import" / name, (stamp, stamp))
            _, warnings = bod.input_warnings(root, Clock.now(bod.IST))
            self.assertEqual(warnings, [])

    def test_latest_valid_snapshot_is_seeded_and_database_is_excluded(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cache = root / "bod"
            older = cache / "snapshots/20261028"
            newest = cache / "snapshots/20261029"
            inputs(older)
            inputs(newest, b"invalid")
            (older / "private.db").write_bytes(b"never copy")
            stage = root / "stage"
            stage.mkdir()
            def validate(path):
                if path != older:
                    raise ValueError("invalid snapshot")
            with patch.object(bod, "BOD", cache), patch.object(bod, "ROOT", root), \
                 patch.object(bod, "validate_stage", side_effect=validate):
                chosen = bod.seed_previous_inputs(stage)
            self.assertEqual(chosen, str(older))
            self.assertEqual(bod.input_digest(stage), bod.input_digest(older))
            self.assertFalse((stage / "private.db").exists())

    def test_no_valid_cache_does_not_seed_unvalidated_inputs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            stage = root / "stage"
            stage.mkdir()
            with patch.object(bod, "BOD", root / "bod"), patch.object(bod, "ROOT", root), \
                 patch.object(bod, "validate_stage", side_effect=ValueError("bad")):
                self.assertIsNone(bod.seed_previous_inputs(stage))
            self.assertEqual(list(stage.iterdir()), [])

    def test_warning_receipt_retries_and_fresh_receipt_stops_retrying(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "receipts").mkdir()
            receipt = root / "receipts" / (DAY + ".json")
            receipt.write_text(json.dumps({"retry_pending": True}))
            with patch.object(bod, "BOD", root), patch.object(bod, "datetime", Clock), \
                 patch.object(bod, "service_active", return_value=True), \
                 patch.object(bod, "prepare_and_publish", return_value={"state": "READY"}) as refresh:
                bod.tick()
                refresh.assert_called_once()
                receipt.write_text(json.dumps({"retry_pending": False}))
                refresh.reset_mock()
                bod.tick()
                refresh.assert_not_called()

    def test_unchanged_stale_retry_does_not_stop_or_restart_services(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cache = root / "bod"
            previous = cache / "snapshots/20261029"
            inputs(previous)
            receipt = {
                "trade_date": DAY, "snapshot": str(previous),
                "all_nifty_expiries": [], "retry_pending": True,
            }
            (cache / "active.json").write_text(json.dumps(receipt))
            with patch.object(bod, "BOD", cache), patch.object(bod, "ROOT", root), \
                 patch.object(bod, "datetime", Clock), \
                 patch.object(bod, "validate_stage"), \
                 patch.object(bod.subprocess, "check_output", return_value="windows-path"), \
                 patch.object(bod, "service_active", return_value=True), \
                 patch.object(bod, "run") as run, \
                 contextlib.redirect_stderr(io.StringIO()):
                result = bod.prepare_and_publish()
            self.assertEqual(result["state"], "READY_WITH_WARNINGS")
            self.assertTrue(result["retry_pending"])
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0][0], "powershell.exe")
            self.assertEqual(list((cache / "staging").iterdir()), [])

    def test_first_start_publishes_previous_day_then_fresh_dates_clear_retry(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cache = root / "bod"
            previous = cache / "snapshots/20261029"
            inputs(previous)
            with patch.object(bod, "BOD", cache), patch.object(bod, "ROOT", root), \
                 patch.object(bod, "datetime", Clock), \
                 patch.object(bod, "validate_stage", return_value=SimpleNamespace(fingerprint="refs")), \
                 patch.object(bod.subprocess, "check_output", return_value="windows-path"), \
                 patch.object(bod, "db_state", return_value=(None, False)), \
                 patch.object(bod, "reference_env", return_value={}), \
                 patch.object(bod, "install_pair", return_value={}), \
                 patch.object(bod, "Master", return_value=SimpleNamespace(by_id={})), \
                 patch("urllib.request.urlopen", return_value=io.BytesIO(
                     b'{"service":"gamma_weekly_simulator","expiries":[]}')), \
                 patch.object(bod, "run") as run, \
                 contextlib.redirect_stderr(io.StringIO()):
                result = bod.prepare_and_publish()
            self.assertEqual(result["state"], "READY_WITH_WARNINGS")
            receipt_path = cache / "receipts" / (DAY + ".json")
            saved = json.loads(receipt_path.read_text())
            self.assertTrue(saved["retry_pending"])
            self.assertTrue(Path(saved["snapshot"]).is_dir())
            self.assertIn(["systemctl", "--user", "stop", bod.UNIT],
                          [call.args[0] for call in run.call_args_list])

            def fresh_copy(command):
                if command[0] == "powershell.exe":
                    stage = next((cache / "staging").iterdir())
                    stamp = Clock.now(bod.IST).timestamp()
                    for name in ("GreekTokens.csv", "BSEIndexTokens.csv"):
                        os.utime(stage / "data/reference_import" / name, (stamp, stamp))
            with patch.object(bod, "BOD", cache), patch.object(bod, "ROOT", root), \
                 patch.object(bod, "datetime", Clock), \
                 patch.object(bod, "validate_stage"), \
                 patch.object(bod.subprocess, "check_output", return_value="windows-path"), \
                 patch.object(bod, "service_active", return_value=True), \
                 patch.object(bod, "run", side_effect=fresh_copy) as run:
                result = bod.prepare_and_publish()
            self.assertEqual(result["state"], "READY")
            self.assertFalse(json.loads(receipt_path.read_text())["retry_pending"])
            self.assertEqual(run.call_count, 1)

    def test_failed_refresh_after_0910_keeps_running_stack_and_marks_retry(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "receipts").mkdir()
            receipt = root / "receipts" / (DAY + ".json")
            receipt.write_text(json.dumps({"retry_pending": False}))
            with patch.object(bod, "BOD", root), patch.object(bod, "datetime", Clock), \
                 patch("sys.argv", ["bod_manager.py", "--tick"]), \
                 patch.object(bod, "tick", side_effect=FileNotFoundError("missing input")), \
                 patch.object(bod, "service_active", return_value=True), \
                 patch.object(bod.subprocess, "run") as run, \
                 contextlib.redirect_stderr(io.StringIO()):
                bod.main()
            run.assert_not_called()
            self.assertTrue(json.loads(receipt.read_text())["retry_pending"])
            result = json.loads((root / "status.json").read_text())
            self.assertEqual(result["state"], "READY_WITH_WARNINGS")
            self.assertFalse(result["stopped_to_prevent_stale_day"])

    def test_no_running_stack_and_no_inputs_still_fails_without_stopping(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(bod, "BOD", Path(temp)), \
                 patch("sys.argv", ["bod_manager.py", "--tick"]), \
                 patch.object(bod, "tick", side_effect=FileNotFoundError("no valid inputs")), \
                 patch.object(bod, "service_active", return_value=False), \
                 patch.object(bod.subprocess, "run") as run, \
                 contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(FileNotFoundError):
                    bod.main()
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
