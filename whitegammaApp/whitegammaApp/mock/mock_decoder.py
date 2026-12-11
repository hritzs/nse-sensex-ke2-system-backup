#!/usr/bin/env python3
"""Test-only stand-in for the C++ decoder's source WebSocket (any path is accepted).

Streams synthetic market_quote / market_oi events for every index contract in the instrument master,
priced off the previous bhavcopy (forward random walk, IVs from the closes). Point the real
feed adapter at it with --source ws://127.0.0.1:19001/source.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import random
import sys
import time
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import black  # noqa: E402
import inputs  # noqa: E402
from websockets.asyncio.server import serve  # noqa: E402

SYMS = {"NIFTY", "BANKNIFTY", "SENSEX"}


def load_master(root):
    out = []
    for exch, rel, tokcol in (("NSE", "shared/GreekTokens.csv", "Token"), ("BSE", "shared/BSEIndexTokens.csv", "xx.Token")):
        with open(Path(root) / rel, newline="") as fh:
            for r in csv.DictReader(fh):
                if r["Symbol"] not in SYMS:
                    continue
                kind = r["OpType"] or "FUT"
                out.append((exch, int(r[tokcol]), r["Symbol"], inputs.parse_date(r["Expiry"]),
                            float(r["Strike"]) if kind != "FUT" else None, kind))
    return out


def tick(x):
    return max(0.05, round(x / 0.05) * 0.05)


async def main(args):
    today = date.fromisoformat(args.today) if args.today else date.today()
    bhav_date = date.fromisoformat(args.bhav_date)
    bhav = inputs.load_bhavcopy(args.bhav, SYMS)
    master = [m for m in load_master(args.root) if m[3] >= today.isoformat()]
    # close forward per (sym, exp) by parity; spot-like level per symbol from the near future
    near = {}
    for (s, e, k, kind), px in sorted(bhav.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        if kind == "FUT" and s not in near:
            near[s] = px
    near.setdefault("SENSEX", 73133.55)
    cfwd = {}
    for s, e, k, kind in {(m[2], m[3], None, None) for m in master}:
        strikes = sorted({kk[2] for kk in bhav if kk[0] == s and kk[1] == e and kk[2]}, key=lambda x: abs(x - near[s]))
        f = None
        for kk in strikes[:5]:
            c, p = bhav.get((s, e, kk, "CE")), bhav.get((s, e, kk, "PE"))
            if c and p:
                f = kk + c - p
                break
        cfwd[(s, e)] = f or near[s] * (1 + 0.0004 * (date.fromisoformat(e) - today).days)
    ivs = {}
    for exch, tok, s, e, k, kind in master:
        if kind == "FUT":
            continue
        t = max((date.fromisoformat(e) - bhav_date).days, 1) / 365
        px = bhav.get((s, e, k, kind))
        iv = black.otm_iv(cfwd[(s, e)], k, bhav.get((s, e, k, "CE")), bhav.get((s, e, k, "PE")), t) if px else None
        if not iv or iv > 1.5:
            iv = 0.13 + 0.25 * abs(math.log(k / cfwd[(s, e)]))
        ivs[tok] = iv
    move = {s: 1.0 for s in SYMS}
    print(f"mock decoder: {len(master)} contracts, listening on {args.port}", flush=True)

    async def handler(ws):
        oi_sent = False
        while True:
            for s in SYMS:
                move[s] *= math.exp(random.gauss(0, 0.0004))
            now = datetime.now()
            h3 = max(min(1.0, ((15 * 60 + 40) - (now.hour * 60 + now.minute)) / 385), 0.0)
            ms = time.time() * 1000
            batch = []
            for exch, tok, s, e, k, kind in master:
                f = cfwd[(s, e)] * move[s]
                if kind == "FUT":
                    px = f
                else:
                    if abs(k / f - 1) > 0.12 or random.random() < 0.3:
                        continue
                    t = max(((date.fromisoformat(e) - today).days + h3) / 365, 1e-4)
                    px = black.price(f, k, ivs[tok] * (1 + random.gauss(0, 0.003)), t, kind)
                ltp = tick(px)
                half = max(0.05, tick(px * 0.002))
                batch.append({"type": "market_quote", "exchange": exch, "token": tok, "ltp": ltp,
                              "bid": tick(max(0.05, px - half)), "ask": tick(px + half), "received_ms": ms})
                if exch == "NSE" and not oi_sent:
                    batch.append({"type": "market_oi", "exchange": exch, "token": tok,
                                  "oi": random.randint(1000, 500000), "received_ms": ms})
            oi_sent = True
            for ev in batch:
                await ws.send(json.dumps(ev))
            await asyncio.sleep(1)

    async with serve(handler, "127.0.0.1", args.port, max_queue=None):
        await asyncio.Future()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--bhav", nargs="+", required=True)
    ap.add_argument("--bhav-date", default="2026-10-23")
    ap.add_argument("--today")
    ap.add_argument("--port", type=int, default=19001)
    asyncio.run(main(ap.parse_args()))
