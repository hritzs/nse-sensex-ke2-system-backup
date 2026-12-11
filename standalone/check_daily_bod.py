"""Verify daily BOD in an isolated frozen launcher using synthetic references."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
from datetime import datetime,timedelta
from urllib.request import urlopen,Request

def wait_for(check,timeout=35):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        result=check()
        if result:return result
        time.sleep(.1)
    raise TimeoutError("Frozen daily BOD acceptance timed out")

def check(exe,output,lan_host=None):
    result={"ok":False,"fixture":"synthetic references and loopback interfaces",
        "production_settings_untouched":True,"live_network_verified":False}
    process=None;stream=None
    with tempfile.TemporaryDirectory(prefix="KE2-daily-bod-") as temp:
        root=Path(temp);data=root/"data";data.mkdir();sources=root/"sources";sources.mkdir()
        nse=sources/"GreekTokens.csv";bse=sources/"BSEIndexTokens.csv"
        nse.write_text("Index,Exchange,Instrument,Symbol,Expiry,Strike,OpType,Token\n1,NSE,FUTIDX,NIFTY,31-DEC-40,0,FUT,123\n")
        bse.write_text("xx.Token,Symbol,Expiry,Strike,OpType,Type\n456,SENSEX,2040-12-31,0,,FUTURE\n")
        from standalone.inputs_refresh import IST
        yesterday=(datetime.now(IST)-timedelta(days=1)).strftime("%d%b%Y")
        inputs={"shared/GreekTokens.csv":str(nse),"shared/BSEIndexTokens.csv":str(bse)}
        for key,prefix in (("shared/bod_bhavcopy/nse-fo/current.csv","NSEfo"),
                ("shared/bod_bhavcopy/bse-fo/current.csv","BSEfo"),
                ("shared/cm_bhavcopy/current.csv","NSEcm")):
            folder=sources/prefix;folder.mkdir()
            (folder/(prefix+yesterday+"bhav.csv")).write_text("FinInstrmId,TckrSymb,SctySrs,ClsPric\n999,NIFTY,EQ,100\n")
            inputs[key]=str(folder)
        sockets=[]
        try:
            for _ in range(10):
                sock=socket.socket();sock.bind(("127.0.0.1",0));sockets.append(sock)
            values=[sock.getsockname()[1] for sock in sockets]
        finally:
            for sock in sockets:sock.close()
        names=("raw","publish","tester","routed","routed_raw","gamma","indicative",
            "whitegamma","control","compat")
        ports=dict(zip(names,values))
        settings={"schema_version":1,"profile":"feed","interface":"127.0.0.1",
            "publish_host":"0.0.0.0" if lan_host else "127.0.0.1","peers":[],"auto_discover":False,
            "node_id":"isolated-bod-check","ports":ports,"bod_time_ist":"00:00",
            "bod_sources_initialized":True,"input_sources":inputs}
        (data/"settings.json").write_text(json.dumps(settings))
        # Genuine-cache behavior is tested with isolated synthetic observations.
        cached_ms=int(time.time()*1000)-60000
        (data/"indicative-last-quotes.csv").write_text(
            "kind,token,symbol,expiry,ltp,received_ms\n"
            f"C,999,NIFTY,,100.25,{cached_ms}\n"
            f"F,123,NIFTY,31-DEC-40,101.50,{cached_ms}\n")
        base="http://127.0.0.1:"+str(ports["control"])
        def request(path,post=False):
            try:
                req=Request(base+path,data=b"{}" if post else None,
                    headers={"Content-Type":"application/json"})
                with urlopen(req,timeout=2) as response:return json.load(response)
            except (OSError,ValueError):return {}
        try:
            stream=(root/"bootstrap.log").open("wb")
            process=subprocess.Popen([str(exe),"--headless","--data-dir",str(data),"--seconds","90"],
                stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            first=wait_for(lambda:(s if (s:=request("/api/status")).get("running")
                and s.get("bod",{}).get("refresh_enabled") and s.get("services",{}).get("feed") else None))
            assert len(first["bod"]["source_details"])==5
            assert len(first["bod"]["bhavcopy_trade_dates"])==3
            initial_feed=first["services"]["feed"]["pid"]
            result["all_five_inputs_prepared_by_frozen_launcher"]=True
            result["prior_day_bhavcopies_discovered"]=True
            if lan_host:
                url="http://%s:%s/api/data"%(lan_host,ports["indicative"])
                def dashboard_ready():
                    try:
                        with urlopen(url,timeout=2) as response:
                            value=json.load(response)
                            return value if value.get("ok") else None
                    except (OSError,ValueError):return None
                wait_for(dashboard_ready)
                result["cash_futures_dashboard_lan_address_verified"]=True
                result["dashboard_test_address"]=url
                try:
                    with socket.create_connection((lan_host,ports["control"]),timeout=.5):
                        raise AssertionError("Control endpoint unexpectedly exposed to the LAN")
                except OSError:
                    result["control_remained_loopback"]=True
            # Test the actual frozen native worker, without emitting multicast fixtures.
            def cached_dashboard():
                try:
                    with urlopen("http://127.0.0.1:%s/api/data"%ports["indicative"],timeout=2) as response:
                        value=json.load(response)
                    return value if value.get("cm_equities") else None
                except (OSError,ValueError):return None
            cached=wait_for(cached_dashboard)
            cash=next(row for row in cached["cm_equities"] if row["symbol"]=="NIFTY")
            assert cash["ltp"]==100.25 and cash["ltp_status"]=="LAST_KNOWN"
            assert cash["last_ltp_received_ms"]==cached_ms
            assert cash["bid"] is None and cash["ask"] is None
            result["cash_cache_restored_by_frozen_native_worker"]=True
            result["original_cash_timestamp_and_last_known_label_preserved"]=True
            # A forced check with unchanged bytes must not interrupt services.
            request("/api/refresh",True)
            first_checked=first["bod"]["last_checked_at"]
            unchanged=wait_for(lambda:(s if (s:=request("/api/status")).get("bod",{}).get("last_checked_at",first_checked)!=first_checked else None))
            assert unchanged["services"]["feed"]["pid"]==initial_feed
            result["unchanged_inputs_do_not_restart_workers"]=True
            nse.rename(sources/"GreekTokens.missing")
            request("/api/refresh",True)
            fallback=wait_for(lambda:(s if (s:=request("/api/status")).get("bod",{}).get("using_fallback_inputs") else None))
            assert fallback["services"]["feed"]["pid"]==initial_feed
            assert fallback["bod"]["retry_pending"]
            result["missing_input_retains_validated_data_and_workers"]=True
            nse.write_text("Index,Exchange,Instrument,Symbol,Expiry,Strike,OpType,Token\n1,NSE,FUTIDX,NIFTY,31-DEC-40,0,FUT,123\n2,NSE,OPTIDX,NIFTY,24-DEC-40,20000,CE,789\n")
            request("/api/refresh",True)
            recovered=wait_for(lambda:(s if (s:=request("/api/status")).get("bod")
                and not s["bod"].get("using_fallback_inputs")
                and s.get("services",{}).get("feed",{}).get("pid") not in (None,initial_feed) else None))
            result["recovered_source_reloads_new_master"]=True
            result["new_expiry_loaded"]="2040-12-24"
            # Query the actual frozen KE2 metadata endpoint through its own tester.
            instrument_url="http://127.0.0.1:%s/instruments?symbol=NIFTY&expiry=2040-12-24"%ports["tester"]
            def metadata_ready():
                try:
                    with urlopen(instrument_url,timeout=2) as response:meta=json.load(response)
                    return meta if any(row["instrument_id"]==789 for row in meta.get("data",[])) else None
                except (OSError,ValueError):return None
            wait_for(metadata_ready)
            result["new_expiry_published_to_clients"]=True
            again=wait_for(cached_dashboard)
            cash=next(row for row in again["cm_equities"] if row["symbol"]=="NIFTY")
            assert cash["ltp"]==100.25 and cash["last_ltp_received_ms"]==cached_ms
            result["cash_cache_survived_bod_worker_restart"]=True
            result["warnings_clear_after_recovery"]=not recovered["bod"]["warnings"]
            result["ok"]=True
        except Exception as exc:
            result["error"]=repr(exc)
        finally:
            request("/api/shutdown",True)
            if process is not None:
                try:process.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    process.terminate();process.wait(timeout=4)
                result["launcher_exit_code"]=process.returncode
                result["launcher_stopped"]=process.poll() is not None
            if stream:stream.close()
            if not result["ok"]:
                logs=[]
                for p in (data/"logs").rglob("*.log"):
                    logs.append({"file":p.name,"tail":p.read_text(errors="replace")[-1800:]})
                result["logs"]=logs
            output.parent.mkdir(parents=True,exist_ok=True)
            output.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    return result

if __name__=="__main__":
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    parser=argparse.ArgumentParser();parser.add_argument("--exe",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True);parser.add_argument("--lan-host");args=parser.parse_args()
    result=check(args.exe.resolve(),args.output.resolve(),args.lan_host)
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result["ok"] else 1)
