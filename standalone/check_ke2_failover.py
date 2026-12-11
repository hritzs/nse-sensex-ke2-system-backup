"""Exercise a frozen KE2 worker with isolated UDP-discovered test publishers.

Uses synthetic prices, loopback sockets and a deliberately absent native DLL.
It never joins exchange multicast or changes a running application's settings.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
import ctypes
import asyncio
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ke2_feed_server import Master
from standalone.discovery import announcement
from standalone.failover import fingerprints
from websockets.asyncio.server import serve
from websockets.asyncio.client import connect

@contextmanager
def locked_status_file(path):
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    kernel.CreateFileW.argtypes=[ctypes.c_wchar_p,ctypes.c_uint32,ctypes.c_uint32,
        ctypes.c_void_p,ctypes.c_uint32,ctypes.c_uint32,ctypes.c_void_p]
    kernel.CreateFileW.restype=ctypes.c_void_p
    kernel.CloseHandle.argtypes=[ctypes.c_void_p]
    kernel.CloseHandle.restype=ctypes.c_int
    handle=kernel.CreateFileW(str(path),0x80000000,1|2,None,3,0,None)
    if handle==ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:yield
    finally:kernel.CloseHandle(handle)

async def wait_for(predicate,timeout=12):
    async with asyncio.timeout(timeout):
        while not predicate():await asyncio.sleep(.05)

async def check(exe,output):
    result={"ok":False,"fixture":"synthetic quotes; no live exchange subscription",
        "physical_remote_pc_verified":False}
    process=None
    stream=None
    with tempfile.TemporaryDirectory(prefix="KE2-discovery-check-") as temp:
        root=Path(temp);shared=root/"shared";shared.mkdir()
        (shared/"GreekTokens.csv").write_text("Token,Symbol,Expiry,Strike,OpType\n123,NIFTY,2030-12-31,0,FUT\n")
        (shared/"BSEIndexTokens.csv").write_text("xx.Token,Symbol,Expiry,Strike,OpType,Type\n456,SENSEX,2030-12-31,0,,FUTURE\n")
        hashes=fingerprints(Master(root))
        stop=root/"stop";status=root/"feed-status.json"
        reservations=[]
        try:
            for _ in range(6):
                sock=socket.socket();sock.bind(("127.0.0.1",0));reservations.append(sock)
            ports=[sock.getsockname()[1] for sock in reservations]
        finally:
            for sock in reservations:sock.close()
        udp=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        udp.bind(("127.0.0.1",0));discovery_port=udp.getsockname()[1];udp.close()
        enabled={"a":True,"b":True}
        announcing={"a":True,"b":False}
        connections={"a":set(),"b":set()}
        async def publisher(ws,node,price):
            connections[node].add(ws)
            try:
                await ws.send(json.dumps({"type":"source_identity","mode":"native",
                    "node_id":"fixture-"+node,"master_fingerprints":hashes}))
                while ws.close_code is None:
                    if enabled[node]:
                        await ws.send(json.dumps({"type":"market_quote","exchange":"BSE","token":456,
                            "received_ms":time.time()*1000,"ltp":price,"volume":10}))
                    await asyncio.sleep(.1)
            except Exception:
                pass
            finally:connections[node].discard(ws)
        def read_status():
            try:return json.loads(status.read_text())
            except (OSError,ValueError):return {}
        try:
            async with serve(lambda ws:publisher(ws,"a",101),"127.0.0.1",0) as a, serve(lambda ws:publisher(ws,"b",102),"127.0.0.1",0) as b:
                native_ports={"a":a.sockets[0].getsockname()[1],"b":b.sockets[0].getsockname()[1]}
                config={"profile":"feed","node_id":"fixture-client","root":str(root),
                    "stop_file":str(stop),"status_file":str(status),"log_dir":str(root),
                    "library":str(root/"deliberately-absent-native.dll"),
                    "interface":"127.0.0.1","publish_host":"127.0.0.1",
                    "publish_port":ports[0],"raw_port":ports[1],"routed_port":ports[2],
                    "routed_raw_port":ports[3],"ports":{"compat":ports[4]},
                    "auto_discover":True,"discovery_port":discovery_port,
                    "stale_seconds":1,"recovery_seconds":1,"peers":[]}
                config_path=root/"runtime.json";config_path.write_text(json.dumps(config))
                stream=(root/"bootstrap.log").open("wb")
                process=subprocess.Popen([str(exe),"--worker","feed","--runtime-config",str(config_path)],
                    stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                async def announce():
                    sender=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
                    try:
                        while True:
                            for node in ("a","b"):
                                if announcing[node]:
                                    sender.sendto(announcement("fixture-"+node,native_ports[node],hashes),
                                        ("127.0.0.1",discovery_port))
                            await asyncio.sleep(.2)
                    finally:sender.close()
                announcer=asyncio.create_task(announce())
                try:
                    await wait_for(lambda:read_status().get("selected",{}).get("BSE") is not None)
                    selected_a=read_status()["selected"]["BSE"]
                    assert str(native_ports["a"]) in selected_a
                    async with connect("ws://127.0.0.1:%s/"%ports[4]) as client:
                        hello=json.loads(await client.recv())
                        await client.send(json.dumps({"type":"subscribe","expiry":"2030-12-31",
                            "underlyings":[{"symbol":"SENSEX","segment":"FO_IDX","future":True}]}))
                        acknowledgement=json.loads(await client.recv())
                        snapshot=json.loads(await client.recv())
                        assert snapshot["data"][0]["ltp"]==101,snapshot
                        # Reproduce WinError 5 without involving production files.
                        previous_stamp=read_status()["updated_at_ms"]
                        with locked_status_file(status):
                            previous_bytes=status.read_bytes()
                            await asyncio.sleep(2.4)
                            assert process.poll() is None,"Status-file lock terminated the frozen worker"
                            async with asyncio.timeout(4):
                                while True:
                                    message=json.loads(await client.recv())
                                    if message.get("type")=="quote" and any(q.get("ltp")==101 for q in message["data"]):
                                        break
                            assert status.read_bytes()==previous_bytes,"Locked status was modified"
                            result["actual_windows_status_lock_survived"]=True
                            result["same_client_received_quotes_while_status_locked"]=True
                        await wait_for(lambda:read_status().get("updated_at_ms",0)>previous_stamp)
                        result["status_publication_recovered_after_unlock"]=True
                        announcing["b"]=True
                        await wait_for(lambda:len(read_status().get("discovery",{}).get("peers",[]))==2)
                        async def next_quote(price):
                            async with asyncio.timeout(8):
                                while True:
                                    message=json.loads(await client.recv())
                                    if message.get("type")=="quote" and any(q.get("ltp")==price for q in message["data"]):
                                        return message
                        started=time.monotonic();enabled["a"]=False
                        update=await next_quote(102)
                        result["silent_source_failover_seconds"]=time.monotonic()-started
                        result["same_client_received_backup_quote"]=True
                        assert update["data"][0]["source_name"]!=selected_a
                        # A clean close of the active backup must return to A.
                        enabled["a"]=True
                        await wait_for(lambda:len(connections["a"])>0)
                        await asyncio.sleep(.3)
                        for ws in list(connections["b"]):await ws.close(code=1000)
                        update=await next_quote(101)
                        result["clean_disconnect_recovery_same_client"]=True
                        assert update["data"][0]["source_name"]==selected_a
                        enabled["a"]=enabled["b"]=False
                        await wait_for(lambda:read_status().get("selected",{}).get("BSE") is None)
                        result["all_stale_sources_rejected"]=True
                        result["client_session_id"]=hello["session_id"]
                        result["subscribed_instrument_ids"]=acknowledgement["instrument_ids"]
                    result["automatic_discovery_without_peer_list"]=True
                    result["synthetic_sources_discovered"]=len(read_status().get("discovery",{}).get("peers",[]))
                    result["local_decoder_unavailable_peer_feed_worked"]=True
                    result["discovery_udp_port"]=discovery_port
                    result["production_ports_untouched"]=True
                    result["ok"]=True
                finally:
                    announcer.cancel();await asyncio.gather(announcer,return_exceptions=True)
        except Exception as exc:
            result["error"]=repr(exc)
        finally:
            stop.touch()
            if process is not None:
                try:await asyncio.to_thread(process.wait,timeout=8)
                except subprocess.TimeoutExpired:
                    process.terminate();await asyncio.to_thread(process.wait,timeout=4)
                result["worker_exit_code"]=process.returncode
                result["worker_stopped"]=process.poll() is not None
            if stream is not None:stream.close()
            if not result["ok"]:
                for name in ("bootstrap.log","feed.log"):
                    path=root/name
                    if path.exists():result[name]=path.read_text(errors="replace")[-5000:]
            output.parent.mkdir(parents=True,exist_ok=True)
            output.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    return result

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--exe",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    result=asyncio.run(check(args.exe.resolve(),args.output.resolve()))
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result["ok"] else 1)

if __name__=="__main__":main()
