"""Status reporting must not interrupt quotes when Windows denies replacement."""
import asyncio
from contextlib import contextmanager
import ctypes
import json
import os
from pathlib import Path
import socket
import tempfile
import time
import unittest
from unittest.mock import patch
from websockets.asyncio.client import connect
from standalone.feed_runtime import Runtime
from standalone.status_file import StatusWriter
from standalone.supervisor import Supervisor


@contextmanager
def deny_windows_delete(path):
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    kernel.CreateFileW.argtypes=[ctypes.c_wchar_p,ctypes.c_uint32,ctypes.c_uint32,
        ctypes.c_void_p,ctypes.c_uint32,ctypes.c_uint32,ctypes.c_void_p]
    kernel.CreateFileW.restype=ctypes.c_void_p
    kernel.CloseHandle.argtypes=[ctypes.c_void_p]
    kernel.CloseHandle.restype=ctypes.c_int
    # Read/write sharing is permitted, replacement/delete sharing is denied.
    handle=kernel.CreateFileW(str(path),0x80000000,1|2,None,3,0,None)
    if handle==ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:yield
    finally:kernel.CloseHandle(handle)


class StatusWriterTests(unittest.TestCase):
    def test_complete_json_and_no_temporary_files(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"feed-status.json"
            StatusWriter(path).write({"selected":{"BSE":"local"},"label":"indices"})
            self.assertEqual(json.loads(path.read_text())["selected"]["BSE"],"local")
            self.assertEqual(list(Path(temp).glob("*.tmp")),[])

    def test_brief_replacement_denial_retries_without_truncating_previous_json(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"feed-status.json";path.write_text('{"version":1}')
            replace=Path.replace;attempts=[]
            def initially_locked(source,target):
                attempts.append(source)
                if len(attempts)<3:
                    self.assertEqual(json.loads(path.read_text()),{"version":1})
                    raise PermissionError("Windows sharing lock")
                return replace(source,target)
            with patch.object(Path,"replace",initially_locked):
                StatusWriter(path).write({"version":2})
            self.assertEqual(len(attempts),3)
            self.assertEqual(json.loads(path.read_text()),{"version":2})
            self.assertFalse(list(Path(temp).glob("*.tmp")))

    def test_persistent_denial_retains_previous_json_and_cleans_owned_temporary(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"feed-status.json";path.write_text('{"version":1}')
            with patch.object(Path,"replace",side_effect=PermissionError("Access is denied")) as replace:
                with self.assertRaises(PermissionError):StatusWriter(path).write({"version":2})
            self.assertEqual(replace.call_count,4)
            self.assertEqual(json.loads(path.read_text()),{"version":1})
            self.assertFalse(list(Path(temp).glob("*.tmp")))
            StatusWriter(path).write({"version":3})
            self.assertEqual(json.loads(path.read_text()),{"version":3})

    def test_separate_publishers_never_share_a_temporary_filename(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"feed-status.json";replace=Path.replace;names=[]
            def record(source,target):
                names.append(source.name)
                return replace(source,target)
            with patch.object(Path,"replace",record):
                StatusWriter(path).write({"version":1})
                StatusWriter(path).write({"version":2})
            self.assertEqual(len(set(names)),2)

    @unittest.skipUnless(os.name=="nt","Requires actual Windows sharing handles")
    def test_actual_windows_lock_is_recoverable(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"feed-status.json";path.write_text('{"version":1}')
            with deny_windows_delete(path):
                with self.assertRaises(PermissionError):StatusWriter(path).write({"version":2})
                self.assertEqual(json.loads(path.read_text()),{"version":1})
            StatusWriter(path).write({"version":2})
            self.assertEqual(json.loads(path.read_text()),{"version":2})
            self.assertFalse(list(Path(temp).glob("*.tmp")))

    def test_dashboard_marks_old_status_without_changing_worker_state(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            supervisor=Supervisor(root,root,{"profile":"feed","ports":{}})
            (root/"feed-status.json").write_text(json.dumps({
                "updated_at_ms":time.time()*1000-6000,"selected":{"BSE":"local"}}))
            status=supervisor.status()
            self.assertIn("feed_status",status["errors"])
            self.assertEqual(status["feed"]["selected"],{})
            self.assertFalse(supervisor.errors)


@unittest.skipUnless(os.name=="nt","Requires actual Windows sharing handles")
class WindowsLockedMonitorTests(unittest.IsolatedAsyncioTestCase):
    async def test_same_client_receives_quotes_during_lock_and_status_recovers(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/"shared").mkdir()
            (root/"shared/GreekTokens.csv").write_text(
                "Token,Symbol,Expiry,Strike,OpType\n123,NIFTY,2030-12-31,0,FUT\n")
            (root/"shared/BSEIndexTokens.csv").write_text(
                "xx.Token,Symbol,Expiry,Strike,OpType,Type\n456,SENSEX,2030-12-31,0,,FUTURE\n")
            reserved=[]
            try:
                for _ in range(5):
                    sock=socket.socket();sock.bind(("127.0.0.1",0));reserved.append(sock)
                ports=[sock.getsockname()[1] for sock in reserved]
            finally:
                for sock in reserved:sock.close()
            path=root/"feed-status.json";path.write_text('{"previous_complete_status":true}')
            runtime=Runtime({"root":str(root),"node_id":"lock-fixture","peers":[],
                "publish_host":"127.0.0.1","publish_port":ports[0],"raw_port":ports[1],
                "routed_port":ports[2],"routed_raw_port":ports[3],
                "ports":{"compat":ports[4]},"status_file":str(path),"auto_discover":False})
            ready=asyncio.Event();task=None
            async def produce():
                source=runtime.selector.sources["local"]
                source.connected=source.verified=True
                price=100
                while True:
                    price+=1
                    await runtime.event("local",{"type":"market_quote","exchange":"BSE",
                        "token":456,"received_ms":time.time()*1000,"ltp":price})
                    ready.set()
                    await asyncio.sleep(.01)
            try:
                with patch.object(runtime,"native_pump",produce):
                    with deny_windows_delete(path):
                        task=asyncio.create_task(runtime.run())
                        await asyncio.wait_for(ready.wait(),3)
                        async with connect("ws://127.0.0.1:%s/"%ports[4]) as client:
                            hello=json.loads(await client.recv())
                            await client.send(json.dumps({"type":"subscribe","expiry":"2030-12-31",
                                "underlyings":[{"symbol":"SENSEX","segment":"FO_IDX","future":True}]}))
                            acknowledgement=json.loads(await client.recv())
                            snapshot=json.loads(await client.recv())
                            initial=snapshot["data"][0]["ltp"]
                            async with asyncio.timeout(4):
                                while True:
                                    update=json.loads(await client.recv())
                                    if update.get("type")=="quote" and any(
                                            q.get("ltp",0)>initial+10 for q in update["data"]):
                                        break
                            self.assertFalse(task.done(),"Telemetry lock terminated the feed")
                            self.assertIn(hello["session_id"],runtime.routed.sessions)
                            self.assertEqual(update["data"][0]["instrument_id"],
                                acknowledgement["instrument_ids"][0])
                            self.assertEqual(json.loads(path.read_text()),
                                {"previous_complete_status":True})
                    async with asyncio.timeout(4):
                        while "updated_at_ms" not in json.loads(path.read_text()):
                            await asyncio.sleep(.05)
                    self.assertFalse(task.done())
                    self.assertEqual(json.loads(path.read_text())["selected"]["BSE"],"local")
            finally:
                if task is not None:
                    task.cancel();await asyncio.gather(task,return_exceptions=True)
                # A cancelled to_thread write may still be finishing its bounded retries.
                await asyncio.sleep(.15)
