import fcntl
import io
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
from scripts import service_control as control

class Controls(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.root_patch=patch.object(control,"ROOT",self.root);self.root_patch.start()

    def tearDown(self):
        self.root_patch.stop();self.temp.cleanup()

    def test_start_uses_supervisor_and_does_not_stop_listeners(self):
        (self.root/"venv/bin").mkdir(parents=True)
        (self.root/"venv/bin/python").touch()
        (self.root/"data/bod").mkdir(parents=True)
        (self.root/"data/bod/installed.json").write_text("{}")
        with patch.object(control,"unit_loaded",return_value=True), \
             patch.object(control,"run") as runner, \
             patch.object(control.project,"plan",return_value={}), \
             patch.object(control.project,"listeners",return_value=[123]), \
             patch.object(control.project,"stop") as stopper, \
             patch.object(control.subprocess,"run",return_value=subprocess.CompletedProcess([],0)):
            self.assertEqual(control.start(lambda _:None),"RUNNING")
            self.assertEqual(runner.call_args.args[0][-1],"--start")
            stopper.assert_not_called()

    def test_stop_waits_for_bod_then_stops_verified_leftovers(self):
        bod=self.root/"data/bod";bod.mkdir(parents=True)
        messages=[];errors=[]
        with (bod/"manager.lock").open("a") as held, \
             patch.object(control,"unit_loaded",return_value=False), \
             patch.object(control.project,"plan",return_value={123:{"pid":123}}), \
             patch.object(control.project,"stop") as stopper, \
             patch.object(control.project,"listeners",return_value=[]):
            fcntl.flock(held,fcntl.LOCK_EX)
            def shutdown():
                try:control.stop(messages.append)
                except Exception as exc:errors.append(exc)
            worker=threading.Thread(target=shutdown);worker.start()
            # Bounded wait for the operator pause marker before releasing BOD.
            import time
            deadline=time.monotonic()+2
            while not (bod/"paused").exists() and time.monotonic()<deadline:time.sleep(.01)
            self.assertTrue((bod/"paused").exists())
            stopper.assert_not_called()
            fcntl.flock(held,fcntl.LOCK_UN);worker.join(3)
            self.assertFalse(worker.is_alive());self.assertEqual(errors,[])
            stopper.assert_called_once()
        self.assertEqual(json.loads((bod/"status.json").read_text())["state"],"PAUSED")

    def test_unknown_process_is_never_signalled(self):
        with patch.object(control,"unit_loaded",return_value=False), \
             patch.object(control.project,"plan",side_effect=RuntimeError("Unknown process")), \
             patch.object(control.project,"stop") as stopper:
            with self.assertRaisesRegex(RuntimeError,"Unknown"):
                control.stop(lambda _:None)
            stopper.assert_not_called()
        self.assertTrue((self.root/"data/bod/paused").exists())

    def test_log_selection_ignores_locks_and_switches_launch_directory(self):
        logs=self.root/"logs";logs.mkdir()
        (logs/"system-launcher.lock").touch()
        first=logs/"system-20261029-100000-1";first.mkdir()
        (first/"decoder.log").write_text("first\n")
        self.assertEqual(control.log_files()["decoder"],first/"decoder.log")
        second=logs/"system-20261029-100100-2";second.mkdir()
        (second/"decoder.log").write_text("second\n")
        self.assertEqual(control.log_files()["decoder"],second/"decoder.log")

    def test_live_viewer_switches_and_ctrl_c_only_stops_viewer(self):
        first=self.root/"logs/system-20261029-100000-1";first.mkdir(parents=True)
        (first/"decoder.log").write_text("OLD-RUN\n")
        count=[0]
        def tick(_):
            count[0]+=1
            if count[0]==1:
                second=first.parent/"system-20261029-100100-2";second.mkdir()
                (second/"decoder.log").write_text("NEW-RUN\n")
            else:raise KeyboardInterrupt
        output=io.StringIO()
        with patch("sys.stdout",output),patch.object(control.time,"sleep",side_effect=tick), \
             patch.object(control.project,"stop") as stopper:
            control.show_logs(2,False);stopper.assert_not_called()
        self.assertIn("OLD-RUN",output.getvalue());self.assertIn("NEW-RUN",output.getvalue())
        self.assertIn("Services were left unchanged",output.getvalue())

    def test_tail_offsets_and_control_audit(self):
        path=self.root/"test.log";path.write_text("one\ntwo\nthree\n")
        data,end=control.tail_bytes(path,2)
        self.assertEqual(data,b"two\nthree\n");self.assertEqual(end,path.stat().st_size)
        control.audit_event("stop","requested",source="test")
        record=json.loads((self.root/"logs/service-control.jsonl").read_text())
        self.assertEqual(record["action"],"stop");self.assertGreater(record["pid"],0)
        self.assertIn("+05:30",record["ts"])

if __name__=="__main__":unittest.main()
