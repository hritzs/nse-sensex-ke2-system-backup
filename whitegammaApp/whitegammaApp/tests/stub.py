"""Test helper: a market feed stand-in whose master is built from the bhavcopy, with no quotes."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from feed_client import Master  # noqa: E402

S = {"NIFTY", "BANKNIFTY", "SENSEX"}


class StubFeed:
    def __init__(self, bhav):
        self.master = Master()
        rows, iid = [], 1
        for (s, e, k, kind) in bhav:
            rows.append({"instrument_id": iid, "exchange": "NSE", "symbol": s, "expiry": e,
                         "strike": k, "option_type": None if kind == "FUT" else kind})
            iid += 1
        self.master.load(rows, S)

    def quote(self, iid):
        return None


