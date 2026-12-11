from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from standalone import inputs_refresh, launcher
from standalone.supervisor import Supervisor


class FeedOnlyTests(unittest.TestCase):
    def resources(self, root):
        resources=root/"resources"
        seed=resources/"seed/shared"
        seed.mkdir(parents=True)
        (seed/"GreekTokens.csv").write_text(
            "Token,Symbol,Expiry,Strike,OpType\n123,NIFTY,2040-12-31,0,FUT\n")
        (seed/"BSEIndexTokens.csv").write_text(
            "xx.Token,Symbol,Expiry,Strike,OpType,Type\n456,SENSEX,2040-12-31,0,,FUTURE\n")
        (resources/"seed_manifest.json").write_text('{"built_at":"2026-10-30"}')
        return resources

    def test_feed_bod_needs_no_model_or_simulator_database(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);resources=self.resources(root)
            with patch.object(inputs_refresh,"day_activity",side_effect=AssertionError("simulation DB accessed")):
                receipt,changed=inputs_refresh.prepare(root/"data",resources,{},validate_model=False)
            self.assertTrue(changed)
            self.assertFalse((Path(receipt["root"])/"GammaShort_Backtest_Final.py").exists())
            self.assertFalse((root/"data/data/gamma_weekly_simulation.db").exists())

    def test_feed_ui_settings_expose_only_owned_ports(self):
        settings={"profile":"feed","feed_url":"ws://local/","source_url":"ws://local/raw",
                  "ports":{name:10000+i for i,name in enumerate(
                      ("raw","publish","tester","routed","routed_raw","indicative",
                       "gamma","whitegamma","control"))}}
        public=launcher.public_settings(settings)
        self.assertNotIn("gamma",public["ports"])
        self.assertNotIn("whitegamma",public["ports"])
        self.assertNotIn("source_url",public)
        self.assertIn("gamma",settings["ports"])
        self.assertEqual(set(public["ports"]),{"raw","publish","tester","routed","routed_raw","indicative"})

    def test_ke2_entry_rejects_simulator_profile_and_worker(self):
        for args in (["--profile","simulator"],["--worker","gamma"]):
            with self.subTest(args=args),patch("sys.argv",["KE2Feed.exe",*args]),redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    launcher.main("feed",allowed_profiles=("feed",))
                self.assertEqual(error.exception.code,2)

    def test_feed_settings_reject_model_reference_paths(self):
        source=Path(__file__).resolve().parents[1]/"assets/settings.default.json"
        settings=json.loads(source.read_text())
        settings["profile"]="feed"
        settings["input_sources"]={"data/gamma_inputs/EventDates.xlsx":"calendar.xlsx"}
        with self.assertRaisesRegex(ValueError,"Unsupported input_sources"):
            launcher.validate(settings)

    def test_feed_supervisor_creates_no_portfolio_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);resources=self.resources(root)
            settings={"profile":"feed","ports":{name:0 for name in
                ("raw","publish","tester","routed","routed_raw","gamma","indicative","whitegamma","control")},
                "interface":"0.0.0.0","node_id":"test"}
            supervisor=Supervisor(root/"data",resources,settings)
            with patch("standalone.owned_job.OwnedJob"),patch.object(supervisor,"spawn") as spawn:
                supervisor.start()
            self.assertEqual([call.args[0] for call in spawn.call_args_list],["feed","tester","indicative"])
            self.assertFalse((root/"data/whitegamma").exists())
            self.assertFalse((root/"data/data/gamma_weekly_simulation.db").exists())


    def test_new_feed_package_refreshes_old_bundled_masters(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);resources=self.resources(root);data=root/"data"
            first,_=inputs_refresh.prepare(data,resources,{},validate_model=False)
            master=resources/"seed/shared/BSEIndexTokens.csv"
            master.write_text("xx.Token,Symbol,Expiry,Strike,OpType,Type\n789,SENSEX,2040-12-31,0,,FUTURE\n")
            (resources/"seed_manifest.json").write_text('{"built_at":"2026-11-03"}')
            second,changed=inputs_refresh.prepare(data,resources,{},validate_model=False)
            self.assertTrue(changed)
            self.assertNotEqual(first["root"],second["root"])
            self.assertIn("789", (Path(second["root"])/"shared/BSEIndexTokens.csv").read_text())
            self.assertEqual(second["seed_built_at"],"2026-11-03")

    def test_new_bundle_does_not_replace_previously_configured_masters(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);resources=self.resources(root);data=root/"data"
            custom=root/"custom.csv"
            custom.write_text("Token,Symbol,Expiry,Strike,OpType\n125,NIFTY,2040-12-31,0,FUT\n")
            configured,_=inputs_refresh.prepare(data,resources,
                {"shared/GreekTokens.csv":str(custom)},validate_model=False)
            (resources/"seed_manifest.json").write_text('{"built_at":"2026-11-03"}')
            saved,_=inputs_refresh.prepare(data,resources,{},validate_model=False)
            self.assertIn("125", (Path(saved["root"])/"shared/GreekTokens.csv").read_text())
            self.assertEqual(saved["reference_origin"],"configured_sources")
            self.assertFalse(saved["refresh_enabled"])

if __name__=="__main__":unittest.main()
