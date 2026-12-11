"""Windows acceptance: real app close stops workers; KE2 streams via LAN."""
import argparse
import asyncio
import base64
import ctypes as C
from ctypes import wintypes as W
from datetime import datetime
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import urllib.request
from websockets.asyncio.client import connect
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ke2_feed_server import Master
from standalone.failover import fingerprints


def request(port,path):
    with urllib.request.urlopen("http://127.0.0.1:"+str(port)+path,timeout=3) as response:
        return json.load(response)

def powershell(script):
    result=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-EncodedCommand",
        base64.b64encode(script.encode("utf-16le")).decode()],capture_output=True,text=True,check=True)
    return result.stdout.strip()

def close_owned_windows(main_pid,profile):
    profile=str(profile).replace("'","''")
    output=powershell(
        "Get-CimInstance Win32_Process | Where-Object { "
        "$_.Name -in @('msedge.exe','chrome.exe') -and $_.CommandLine -like '*"+
        profile+"*' } | Select-Object -ExpandProperty ProcessId | ConvertTo-Json")
    found=json.loads(output) if output else []
    pids={main_pid,*([found] if isinstance(found,int) else found)}
    api=C.WinDLL("user32",use_last_error=True)
    callback_type=C.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
    api.EnumWindows.argtypes=[callback_type,W.LPARAM];api.EnumWindows.restype=W.BOOL
    api.GetWindowThreadProcessId.argtypes=[W.HWND,C.POINTER(W.DWORD)]
    api.GetWindowThreadProcessId.restype=W.DWORD
    api.IsWindowVisible.argtypes=[W.HWND];api.IsWindowVisible.restype=W.BOOL
    api.GetWindowTextLengthW.argtypes=[W.HWND];api.GetWindowTextLengthW.restype=C.c_int
    api.PostMessageW.argtypes=[W.HWND,W.UINT,W.WPARAM,W.LPARAM];api.PostMessageW.restype=W.BOOL
    windows=[]
    @callback_type
    def visit(handle,unused):
        pid=W.DWORD();api.GetWindowThreadProcessId(handle,C.byref(pid))
        if pid.value in pids and api.IsWindowVisible(handle) and api.GetWindowTextLengthW(handle)>0:
            windows.append(handle)
        return True
    if not api.EnumWindows(visit,0):raise C.WinError(C.get_last_error())
    if not windows:raise RuntimeError("No visible owned app window found")
    for handle in windows:
        if not api.PostMessageW(handle,0x0010,0,0):raise C.WinError(C.get_last_error())
    return len(windows)

def process_alive(pid):
    api=C.WinDLL("kernel32",use_last_error=True)
    api.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD];api.OpenProcess.restype=W.HANDLE
    api.GetExitCodeProcess.argtypes=[W.HANDLE,C.POINTER(W.DWORD)];api.GetExitCodeProcess.restype=W.BOOL
    api.CloseHandle.argtypes=[W.HANDLE];api.CloseHandle.restype=W.BOOL
    handle=api.OpenProcess(0x1000,False,pid)
    if not handle:return False
    try:
        code=W.DWORD()
        return bool(api.GetExitCodeProcess(handle,C.byref(code)) and code.value==259)
    finally:api.CloseHandle(handle)

async def check_quotes(host,ports,master):
    today=datetime.now().date().isoformat()
    records=[]
    for port in ports:
        for symbol in ("NIFTY","SENSEX"):
            futures=sorted((i for i in master.by_id.values() if i.symbol==symbol
                            and i.instrument_type=="FUTIDX" and i.expiry>=today),
                           key=lambda i:(i.expiry,i.instrument_id))
            if not futures:raise RuntimeError("No listed future for "+symbol)
            instrument=futures[0]
            async with connect("ws://"+host+":"+str(port)+"/",max_size=8*1024*1024,proxy=None) as ws:
                hello=json.loads(await asyncio.wait_for(ws.recv(),5))
                if hello.get("type")!="capabilities":raise RuntimeError("Incorrect KE2 handshake")
                await ws.send(json.dumps({"type":"subscribe","expiry":instrument.expiry,
                    "underlyings":[{"symbol":symbol,"segment":"FO_IDX","future":True}]}))
                deadline=time.monotonic()+20;sample=None;acknowledged=False
                while time.monotonic()<deadline:
                    try:
                        message=json.loads(await asyncio.wait_for(ws.recv(),min(6,deadline-time.monotonic())))
                    except TimeoutError:
                        continue
                    if message.get("type")=="subscribed":
                        acknowledged=instrument.instrument_id in message.get("instrument_ids",[])
                    if message.get("type")=="quote":
                        for row in message.get("data",[]):
                            if row.get("instrument_id")!=instrument.instrument_id:continue
                            received=row.get("received_ts")
                            if row.get("ltp") and received:
                                age=time.time()-datetime.fromisoformat(received).timestamp()
                                if -2<=age<10:
                                    sample={"symbol":symbol,"port":port,
                                        "instrument_id":instrument.instrument_id,"ltp":row["ltp"],
                                        "received_ts":received,"age_seconds":age}
                        if sample and acknowledged:break
                if not sample or not acknowledged:raise RuntimeError("No fresh subscribed quote: "+symbol)
                records.append(sample)
    return records

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--exe",type=Path,required=True)
    parser.add_argument("--host",required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--offset",type=int,default=6000)
    args=parser.parse_args()
    if os.name!="nt":raise SystemExit("Use Windows Python")
    if args.output.exists():
        previous=json.loads(args.output.read_text())
        previous_data=Path(previous.get("data_dir",""))
        if (previous_data.name.startswith("KE2-window-lifecycle-")
                and previous_data.parent.resolve()==Path(tempfile.gettempdir()).resolve()):
            try:close_owned_windows(0,previous_data.resolve()/"browser-profile")
            except RuntimeError:pass
    data=Path(tempfile.mkdtemp(prefix="KE2-window-lifecycle-"))
    control=18301+args.offset
    process=None
    result={"ok":False,"data_dir":str(data),"host":args.host}
    try:
        process=subprocess.Popen([str(args.exe),"--data-dir",str(data),"--port-offset",str(args.offset)])
        status=None;deadline=time.monotonic()+50
        while time.monotonic()<deadline and process.poll() is None:
            try:
                candidate=request(control,"/api/status")
                if candidate.get("running") and (candidate.get("feed") or {}).get("selected",{}).get("NSE"):
                    status=candidate;break
            except (OSError,ValueError):pass
            time.sleep(.25)
        if status is None:raise RuntimeError("App did not start with its visible window")
        expected=fingerprints(Master(ROOT))
        if status["bod"]["master_fingerprints"]!=expected:
            raise RuntimeError("App instrument identities differ from normal decoder")
        master=Master(Path(status["bod"]["root"]))
        result["quotes"]=asyncio.run(check_quotes(args.host,
            [status["ports"]["publish"],status["ports"]["compat"]],master))
        result["master_fingerprints_match_normal_decoder"]=True
        result["workers"]={name:entry["pid"] for name,entry in status["services"].items()}
        before=time.monotonic()
        result["windows_closed"]=close_owned_windows(process.pid,Path(status["data_dir"])/"browser-profile")
        process.wait(timeout=30)
        result["shutdown_seconds"]=time.monotonic()-before
        result["launcher_exit_code"]=process.returncode
        result["workers_stopped"]=all(not process_alive(pid) for pid in result["workers"].values())
        ports=[status["ports"][name] for name in ("control","publish","compat","raw","routed","routed_raw","tester","indicative")]
        remaining=[]
        for port in ports:
            with socket.socket() as probe:
                probe.settimeout(.15)
                if probe.connect_ex(("127.0.0.1",port))==0:remaining.append(port)
        result["remaining_listeners"]=remaining
        result["ok"]=process.returncode==0 and result["workers_stopped"] and not remaining
    except Exception as exc:
        result["error"]=str(exc)
    finally:
        if process is not None and process.poll() is None:
            try:
                status=request(control,"/api/status")
                if Path(status["data_dir"]).resolve()==data.resolve():
                    req=urllib.request.Request("http://127.0.0.1:"+str(control)+"/api/shutdown",
                                               data=b"{}",method="POST")
                    urllib.request.urlopen(req,timeout=3).close()
                process.wait(timeout=25)
            except Exception:
                process.terminate();process.wait(timeout=10)
        if process is not None and not result.get("ok"):
            try:close_owned_windows(0,data.resolve()/"browser-profile")
            except RuntimeError:pass
        args.output.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2),flush=True)
    if not result["ok"]:raise SystemExit(1)

if __name__=="__main__":main()
