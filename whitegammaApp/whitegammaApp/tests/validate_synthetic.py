"""Close Synthetic Future (FB!N column) recomputed from the 23-Oct bhavcopy vs the values
cached in WhiteGammaTemp.xlsm (saved on 26-Oct before 09:15, so FB!C = FB!N)."""
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import inputs  # noqa: E402
from synthetic import SyntheticModel  # noqa: E402
from stub import S, StubFeed  # noqa: E402
from engine import Engine  # noqa: E402

bhav = inputs.load_bhavcopy([ROOT / "samples/fo23OCT2026bhav.csv", ROOT / "samples/BSEfo23OCT2026bhav.csv"], S)
eng = Engine({"indices": {}}, StubFeed(bhav))
eng.bhav = bhav
today = date(2026, 10, 26)

workbook = {
    "NIFTY": {"2026-10-27": 22573.7, "2026-11-03": 22585.4, "2026-11-09": 22615.15, "2026-11-17": 22637.8,
              "2026-11-23": 22652.35, "2026-12-29": 22811.821293545225, "2027-03-30": 23203.84245476013,
              "2027-06-29": 23480.288325973197, "2027-09-28": 24234.013836770107,
              "2027-12-28": 24256.75332773188, "2028-06-27": 27567.774955968227},
    "BANKNIFTY": {"2026-10-27": 54229.2, "2026-11-23": 54555.6},
}
bad = 0
for sym, want in workbook.items():
    # the workbook's GreekTokens list had no 1-Dec weekly, so leave it out to compare like for like
    exps = sorted({k[1] for k in bhav if k[0] == sym and k[1] >= today.isoformat()} - {"2026-12-01"})
    futs = {k[1] for k in bhav if k[0] == sym and k[3] == "FUT"}
    rows = SyntheticModel(sym, None, eng).compute(exps, futs, today, preopen=True)
    print(f"\n{sym}")
    print(f"  {'expiry':<11}{'row':>4}{'workbook':>14}{'app':>14}{'diff':>9}")
    for e, v in want.items():
        r = rows.get(e)
        got = r.value if r else None
        diff = None if got is None else got - v
        ok = diff is not None and abs(diff) < 0.01
        bad += not ok
        print(f"  {e:<11}{(r.row if r else ''):>4}{v:>14,.2f}{(got or 0):>14,.2f}{(diff or 0):>9.3f}  {'OK' if ok else 'MISMATCH'}")
print("\nall match" if not bad else f"\n{bad} mismatches")
