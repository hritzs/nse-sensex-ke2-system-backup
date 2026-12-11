"""Daily standalone BOD: discovery, retries, dated fallback and restart policy."""
from datetime import datetime,timedelta
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from standalone import inputs_refresh as refresh
from standalone.supervisor import Supervisor

class DailyBodTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.resources=self.root/"resources";seed=self.resources/"seed/shared";seed.mkdir(parents=True)
        (seed/"GreekTokens.csv").write_text("Token,Symbol,Expiry,Strike,OpType\n123,NIFTY,2040-12-31,0,FUT\n")
        (seed/"BSEIndexTokens.csv").write_text("xx.Token,Symbol,Expiry,Strike,OpType,Type\n456,SENSEX,2040-12-31,0,,FUTURE\n")
        (self.resources/"seed_manifest.json").write_text('{"built_at":"2026-11-05"}')
        self.data=self.root/"data";self.sources={}
        for name in ("GreekTokens.csv","BSEIndexTokens.csv"):
            target=self.root/name;shutil.copy2(seed/name,target)
            self.sources["shared/"+name]=str(target)
    def tearDown(self):self.temp.cleanup()
    def prepare(self,sources=None):
        return refresh.prepare(self.data,self.resources,self.sources if sources is None else sources,validate_model=False)

    def test_default_windows_sources_cover_all_five_inputs(self):
        with patch.dict(os.environ,{"KE2_INPUT_SHARE":r"\\server\refs"}):
            sources=refresh.default_feed_sources()
        self.assertEqual(set(sources),refresh.FEED_INPUTS)
        self.assertTrue(all(value.startswith(r"\\server\refs") for value in sources.values()))

    def test_bhavcopy_selection_uses_latest_previous_filename_not_mtime(self):
        folder=self.root/"bhav";folder.mkdir()
        for name in ("NSEfo03Nov2026bhav.csv","NSEfo04Nov2026bhav.csv",
                     "NSEfo05Nov2026bhav.csv","NSEfo06Nov2026bhav.csv","unrelated.csv"):
            (folder/name).write_text("Symbol,Close\nNIFTY,100\n")
        old=folder/"NSEfo03Nov2026bhav.csv"
        os.utime(old,(2100000000,2100000000))
        key="shared/bod_bhavcopy/nse-fo/current.csv"
        paths,details,warnings=refresh.resolve_sources({key:str(folder)},datetime(2026,11,5,9,tzinfo=refresh.IST))
        self.assertEqual(Path(paths[key]).name,"NSEfo04Nov2026bhav.csv")
        self.assertEqual(details[key]["trade_date"],"2026-11-04")

    def test_missing_source_uses_validated_snapshot_then_loads_new_expiry_when_available(self):
        first,_=self.prepare()
        source=Path(self.sources["shared/GreekTokens.csv"]);source.unlink()
        fallback,changed=self.prepare()
        self.assertFalse(changed);self.assertEqual(first["root"],fallback["root"])
        self.assertTrue(fallback["using_fallback_inputs"]);self.assertTrue(fallback["retry_pending"])
        self.assertTrue(fallback["source_details"]["shared/GreekTokens.csv"]["fallback"])
        source.write_text("Token,Symbol,Expiry,Strike,OpType\n123,NIFTY,2040-12-31,0,FUT\n789,NIFTY,2040-12-24,20000,CE\n")
        recovered,changed=self.prepare()
        self.assertTrue(changed);self.assertFalse(recovered["using_fallback_inputs"])
        self.assertIn("789",(Path(recovered["root"])/"shared/GreekTokens.csv").read_text())

    def test_old_master_is_allowed_but_its_source_date_is_reported(self):
        old=(datetime.now(refresh.IST)-timedelta(days=1)).timestamp()
        for value in self.sources.values():os.utime(value,(old,old))
        result,_=self.prepare()
        self.assertTrue(result["refresh_enabled"])
        self.assertTrue(result["retry_pending"])
        self.assertEqual(len(result["warnings"]),2)
        self.assertIn("last_checked_at",result)

    def test_invalid_bhavcopy_never_replaces_active_snapshot(self):
        first,_=self.prepare()
        empty=self.root/"empty.csv";empty.write_text("Symbol,Close\n")
        sources={**self.sources,"shared/cm_bhavcopy/current.csv":str(empty)}
        with self.assertRaisesRegex(ValueError,"Empty bhavcopy"):self.prepare(sources)
        self.assertEqual(refresh.current(self.data)["root"],first["root"])

    def test_successful_same_day_checks_do_not_restart_services(self):
        first,_=self.prepare()
        supervisor=Supervisor(self.data,self.resources,{"profile":"feed","ports":{},
            "input_sources":self.sources,"bod_time_ist":"08:45"})
        supervisor.running=True
        with patch.object(supervisor,"stop") as stop,patch.object(supervisor,"start") as start:
            supervisor.check_inputs(now=datetime.now(refresh.IST).replace(hour=9,minute=0))
            supervisor.check_inputs(now=datetime.now(refresh.IST).replace(hour=9,minute=1))
        stop.assert_not_called();start.assert_not_called()
        self.assertEqual(refresh.current(self.data)["root"],first["root"])

    def test_daily_rollover_prepares_again_without_relabelling_source_freshness(self):
        class DayOne(datetime):
            @classmethod
            def now(cls,tz=None):return cls(2026,11,5,8,45,tzinfo=refresh.IST)
        class DayTwo(datetime):
            @classmethod
            def now(cls,tz=None):return cls(2026,11,6,8,45,tzinfo=refresh.IST)
        with patch.object(refresh,"datetime",DayOne):first,_=self.prepare()
        with patch.object(refresh,"datetime",DayTwo):second,changed=self.prepare()
        self.assertTrue(changed);self.assertNotEqual(first["root"],second["root"])
        self.assertEqual(second["trade_date"],"2026-11-06")
        self.assertEqual(second["last_checked_at"][:10],"2026-11-06")
        self.assertTrue(second["warnings"])

    def test_pending_refresh_retries_before_schedule_and_failure_keeps_workers(self):
        first,_=self.prepare()
        supervisor=Supervisor(self.data,self.resources,{"profile":"feed","ports":{},
            "input_sources":self.sources,"bod_time_ist":"08:45"})
        supervisor.running=True;supervisor.errors["bod"]="Share unavailable"
        with patch("standalone.supervisor.prepare",side_effect=PermissionError("Share unavailable")) as prepare:
            with patch.object(supervisor,"stop") as stop:
                with self.assertRaises(PermissionError):
                    supervisor.check_inputs(now=datetime.now(refresh.IST).replace(hour=8,minute=30))
            prepare.assert_called_once();stop.assert_not_called()
        self.assertTrue(supervisor.running)
        self.assertEqual(refresh.current(self.data)["root"],first["root"])

    def test_expired_sensex_master_is_not_published(self):
        first,_=self.prepare()
        Path(self.sources["shared/BSEIndexTokens.csv"]).write_text(
            "xx.Token,Symbol,Expiry,Strike,OpType,Type\n456,SENSEX,2020-12-31,0,,FUTURE\n")
        with self.assertRaisesRegex(ValueError,"SENSEX master"):self.prepare()
        self.assertEqual(refresh.current(self.data)["root"],first["root"])

    def test_fallback_bhavcopy_retains_original_trade_date(self):
        folder=self.root/"bhav";folder.mkdir()
        (folder/"NSEfo04Nov2026bhav.csv").write_text("Symbol,Close\nNIFTY,100\n")
        key="shared/bod_bhavcopy/nse-fo/current.csv"
        class Day(datetime):
            @classmethod
            def now(cls,tz=None):return cls(2026,11,5,9,tzinfo=refresh.IST)
        sources={**self.sources,key:str(folder)}
        with patch.object(refresh,"datetime",Day):first,_=self.prepare(sources)
        (folder/"NSEfo04Nov2026bhav.csv").unlink()
        with patch.object(refresh,"datetime",Day):second,_=self.prepare(sources)
        self.assertEqual(first["bhavcopy_trade_dates"][key],"2026-11-04")
        self.assertEqual(second["bhavcopy_trade_dates"][key],"2026-11-04")
        self.assertTrue(second["using_fallback_inputs"])
