#!/usr/bin/env python3
"""Check that this PC can reach the market feed and receive live prices.

    python check_feed.py                       (uses feed_url from config.json)
    python check_feed.py ws://172.16.9.119:9002/
"""
import asyncio
import json
import sys
from datetime import date
from pathlib import Path

from websockets.asyncio.client import connect


async def main(url):
    print(f"1. Connecting to {url} ...")
    try:
        ws = await asyncio.wait_for(connect(url, max_size=32 * 1024 * 1024), 8)
    except Exception as exc:
        print(f"   FAILED: {type(exc).__name__}: {exc}")
        print("   -> On 172.16.9.119 the feed adapter must listen on the LAN (run_all.sh / --lan),")
        print("      and Windows firewall + WSL port forwarding there must allow TCP 9002.")
        print("      From this PC test:  Test-NetConnection 172.16.9.119 -Port 9002")
        return 1
    async with ws:
        hello = json.loads(await ws.recv())
        if hello.get("type") != "capabilities":
            print("   Connected, but this is not the market feed (wrong port? 9001 is the legacy feed).")
            return 1
        print("   OK, feed capabilities received.")

        print("2. Loading the instrument master ...")
        await ws.send(json.dumps({"type": "instrument_master", "request_id": "chk"}))
        rows = []
        while True:
            m = json.loads(await asyncio.wait_for(ws.recv(), 60))
            if m.get("type") == "instrument_master":
                rows += m["data"]
                if not m.get("more"):
                    break
        today = date.today().isoformat()
        for sym in ("NIFTY", "BANKNIFTY", "SENSEX"):
            exps = sorted({r["expiry"] for r in rows if r["symbol"] == sym and r["expiry"] >= today})
            print(f"   {sym:<10} {len(exps)} live expiries, next: {', '.join(exps[:3])}")
        futs = sorted((r["expiry"], r["instrument_id"]) for r in rows
                      if r["symbol"] == "NIFTY" and r["option_type"] is None and r["expiry"] >= today)
        if not futs:
            print("   No NIFTY future in the master.")
            return 1

        exp = futs[0][0]
        print(f"3. Subscribing to the NIFTY {exp} future for up to 15 s ...")
        await ws.send(json.dumps({"type": "subscribe", "request_id": "chk-sub", "expiry": exp,
                                  "underlyings": [{"symbol": "NIFTY", "segment": "FO_IDX", "future": True}]}))
        loop = asyncio.get_running_loop()
        end = loop.time() + 15
        while loop.time() < end:
            try:
                m = json.loads(await asyncio.wait_for(ws.recv(), end - loop.time()))
            except asyncio.TimeoutError:
                break
            if m.get("type") == "quote":
                for q in m["data"]:
                    if q.get("ltp") is not None:
                        print(f"   LIVE: NIFTY {exp} FUT ltp {q['ltp']} bid {q['bid']} ask {q['ask']} at {q['received_ts']}")
                        return 0
            elif m.get("type") == "heartbeat":
                print(f"   heartbeat: {m['feed_status']}, source_connected={m['source_connected']}, exchanges={m['exchanges']}")
        print("   Connected, but no live price in 15 s (market closed, or decoder not receiving multicast).")
        return 2


if __name__ == "__main__":
    if len(sys.argv) > 1:
        url = sys.argv[1]
    else:
        cfg = json.loads((Path(__file__).parent / "config.json").read_text())
        url = cfg["feed_url"]
    sys.exit(asyncio.run(main(url)))
