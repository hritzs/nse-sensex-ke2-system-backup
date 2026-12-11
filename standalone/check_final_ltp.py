"""Frozen-worker final LTP acceptance using synthetic prices on isolated ports."""
import asyncio,json,os,socket,subprocess,tempfile,time
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ke2_feed_server import Master
from standalone.failover import fingerprints
from standalone.final_ltp import contract_identity
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

async def wait(check,timeout=15):
    async with asyncio.timeout(timeout):
        while True:
            result=check()
            if result:return result
            await asyncio.sleep(.05)

async def main(exe,output):
    result={"ok":False,"fixture":"synthetic prices; no exchange multicast",
        "production_ports_untouched":True}
    process=None;stream=None
    with tempfile.TemporaryDirectory(prefix="KE2-final-ltp-") as temp:
        root=Path(temp);(root/"shared").mkdir()
        (root/"shared/GreekTokens.csv").write_text("Token,Symbol,Expiry,Strike,OpType\n123,NIFTY,2030-12-31,0,FUT\n")
        (root/"shared/BSEIndexTokens.csv").write_text("xx.Token,Symbol,Expiry,Strike,OpType,Type\n456,SENSEX,2030-12-31,0,,FUTURE\n")
        master=Master(root);hashes=fingerprints(master)
        cache=root/"final-ltp.json";stop=root/"stop";status=root/"feed-status.json"
        cache.write_text(json.dumps({"schema_version":1,"quotes":[{"instrument_id":456,
            "contract":contract_identity(master.by_id[456]),"ltp":101,
            "received_ms":time.time()*1000-120000,"source_name":"previous-local"}],"indices":[]}))
        held=[]
        try:
            for _ in range(5):
                sock=socket.socket();sock.bind(("127.0.0.1",0));held.append(sock)
            ports=[sock.getsockname()[1] for sock in held]
        finally:
            for sock in held:sock.close()
        mode={"value":"idle"};last_live={}
        async def peer(ws):
            await ws.send(json.dumps({"type":"source_identity","mode":"native",
                "node_id":"fixture-peer","master_fingerprints":hashes}))
            try:
                while ws.close_code is None:
                    if mode["value"] in ("live","zero"):
                        stamp=time.time()*1000;price=102 if mode["value"]=="live" else 0
                        if price:last_live["stamp"]=stamp
                        await ws.send(json.dumps({"type":"market_quote","exchange":"BSE",
                            "token":456,"ltp":price,"received_ms":stamp}))
                    await asyncio.sleep(.1)
            except Exception:pass
        def state():
            try:return json.loads(status.read_text())
            except (OSError,ValueError):return {}
        async def subscribe(path="/"):
            client=await connect("ws://127.0.0.1:%s%s"%(ports[4],path))
            await client.recv()
            await client.send(json.dumps({"type":"subscribe","expiry":"2030-12-31",
                "underlyings":[{"symbol":"SENSEX","segment":"FO_IDX","future":True}]}))
            while True:
                message=json.loads(await client.recv())
                if message.get("type")=="quote" and message.get("snapshot"):return client,message["data"][0]
        async def next_quote(client,predicate):
            async with asyncio.timeout(8):
                while True:
                    message=json.loads(await client.recv())
                    if message.get("type")=="quote":
                        for row in message["data"]:
                            if predicate(row):return row
        try:
            async with serve(peer,"127.0.0.1",0) as server:
                config={"root":str(root),"data_dir":str(root),"node_id":"fixture-client",
                    "library":str(root/"deliberately-absent.dll"),"log_dir":str(root),
                    "stop_file":str(stop),"status_file":str(status),
                    "publish_host":"127.0.0.1","publish_port":ports[0],"raw_port":ports[1],
                    "routed_port":ports[2],"routed_raw_port":ports[3],"ports":{"compat":ports[4]},
                    "auto_discover":False,"stale_seconds":1,"recovery_seconds":0,
                    "peers":[{"name":"fixture-peer","raw_url":"ws://127.0.0.1:%s/"%server.sockets[0].getsockname()[1]}]}
                cfg=root/"runtime.json";cfg.write_text(json.dumps(config))
                stream=(root/"bootstrap.log").open("wb")
                def launch():
                    return subprocess.Popen([str(exe),"--worker","feed","--runtime-config",str(cfg)],
                        stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT,
                        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                process=launch()
                await wait(lambda:state().get("last_ltp",{}).get("restored_contracts")==1)
                client,row=await subscribe()
                try:
                    assert row["ltp"]==row["last_ltp"]==101 and row["ltp_status"]=="LAST_KNOWN",row
                    result["startup_restores_last_ltp_without_claiming_live"]=True
                    mode["value"]="live"
                    row=await next_quote(client,lambda q:q.get("ltp")==102 and q.get("ltp_status")=="LIVE")
                    mode["value"]="zero"
                    await wait(lambda:state().get("selected",{}).get("BSE") is None)
                    row=await next_quote(client,lambda q:q.get("ltp_status")=="LAST_KNOWN")
                    assert row["ltp"]==row["last_ltp"]==102 and row["ltp_stale"],row
                    original_stamp=row["received_ts"]
                    result["zero_ticks_never_replace_last_valid_price"]=True
                    result["same_client_keeps_final_ltp_when_stream_stales"]=True
                    result["final_ltp"]=row["last_ltp"]
                    late,late_row=await subscribe()
                    try:
                        assert late_row["ltp"]==102 and late_row["ltp_status"]=="LAST_KNOWN",late_row
                        assert late_row["received_ts"]==original_stamp
                    finally:await late.close()
                    result["late_client_receives_retained_ltp_and_original_timestamp"]=True
                finally:await client.close()
                mode["value"]="idle"
                stop.touch();await asyncio.to_thread(process.wait,timeout=10)
                assert process.returncode==0
                result["checkpoint_saved_during_shutdown"]=json.loads(cache.read_text())["quotes"][0]["ltp"]==102
                stop.unlink();status.unlink(missing_ok=True)
                process=launch()
                await wait(lambda:state().get("last_ltp",{}).get("restored_contracts")==1)
                late,restored=await subscribe()
                try:
                    assert restored["ltp"]==102 and restored["ltp_status"]=="LAST_KNOWN",restored
                    assert restored["received_ts"]==original_stamp
                finally:await late.close()
                native,native_row=await subscribe("/native")
                try:assert native_row["ltp"] is None
                finally:await native.close()
                result["restart_preserves_final_ltp"]=True
                result["retained_prices_not_republished_as_native_live"]=True
                result["ok"]=True
                stop.touch();await asyncio.to_thread(process.wait,timeout=10)
        except Exception as exc:result["error"]=repr(exc)
        finally:
            stop.touch()
            if process is not None and process.poll() is None:
                try:await asyncio.to_thread(process.wait,timeout=10)
                except subprocess.TimeoutExpired:process.terminate();await asyncio.to_thread(process.wait,timeout=3)
            if process is not None:result["worker_exit_code"]=process.returncode
            if stream:stream.close()
            if not result["ok"]:
                result["logs"]={p.name:p.read_text(errors="replace")[-3500:] for p in root.glob("*.log")}
            output.parent.mkdir(parents=True,exist_ok=True)
            output.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    return result

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument("--exe",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True);args=parser.parse_args()
    result=asyncio.run(main(args.exe.resolve(),args.output.resolve()))
    print(json.dumps(result,indent=2));raise SystemExit(0 if result["ok"] else 1)
