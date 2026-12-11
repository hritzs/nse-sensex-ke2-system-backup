"""Recompute the NIFTY book from the sample files with no live quotes (pre-open state,
Day Left = 1, prices = bhavcopy closes) and compare with values cached in WhiteGammaTemp.xlsm
(saved pre-open on 26-Oct-2026)."""
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import inputs  # noqa: E402
from engine import Engine  # noqa: E402

from stub import S, StubFeed  # noqa: E402

bhav = inputs.load_bhavcopy([ROOT / "samples/fo23OCT2026bhav.csv", ROOT / "samples/BSEfo23OCT2026bhav.csv"], S)
cfg = {"indices": {"NIFTY": {"board_expiries": 5, "fwd_round": 100}}, "show_chain": False}
eng = Engine(cfg, StubFeed(bhav))
eng.bhav = bhav
eng.prev = inputs.load_prev_positions(ROOT / "samples/C982_PnLDetail_23102026.CSV", S)
snap = eng.compute(now=datetime(2026, 10, 26, 9, 0), prev_date=date(2026, 10, 23))

workbook = {  # Nifty!D7:G7 ... AZ7:BC7 and the forwards in row 52
    "2026-10-27": (22573.7, -5947.079501314568, -6.490083687510619, -38406.34118561156, 204082.49496763627),
    "2026-11-03": (22585.4, 1733.689313996516, -3.6388631419573825, -81856.22604134542, 81331.7262561878),
    "2026-11-09": (22615.15, -2689.3838468657686, None, None, None),
    "2026-11-23": (22652.35, 55704.093799020025, None, None, None),
    "2026-12-29": (22811.821293545225, -66169.49813178243, None, None, None),
}
print(f"{'expiry':<11}{'fwd xl':>11}{'fwd app':>11}{'delta xl':>13}{'delta app':>13}{'gamma xl':>10}{'gamma app':>10}{'vega xl':>12}{'vega app':>12}{'theta xl':>11}{'theta app':>11}")
for b in snap["books"]["NIFTY"]:
    xl = workbook.get(b["expiry"])
    if not xl:
        continue
    t = b["totals"]
    f = lambda v: "" if v is None else f"{v:,.1f}"
    print(f"{b['expiry']:<11}{f(xl[0]):>11}{f(b['fwd']):>11}{f(xl[1]):>13}{f(t['delta']):>13}"
          f"{f(xl[2]):>10}{f(t['gamma']):>10}{f(xl[3]):>12}{f(t['vega']):>12}{f(xl[4]):>11}{f(t['theta']):>11}")

# Nifty!J10 / V10 / AH10 / AT10 / BF10 and Nifty2!J10 / V10 / AH10: skew = sum((K - F) * V(k) / 100) / 100
skew_xl = {"2026-10-27": -1.2431112171534977, "2026-11-03": 0.6990521703930722, "2026-11-09": -2.506970742645332,
           "2026-11-23": -15.580688415965087, "2026-12-29": -432.8187800975852,
           "2027-03-30": 1364.7660494400639, "2027-06-29": -633.6638830000146, "2027-12-28": -1.401720626596657}
print(f"\n{'expiry':<11}{'skew xl':>12}{'skew app':>12}{'skew/sqrtT':>12}")
for b in snap["books"]["NIFTY"]:
    if b["expiry"] in skew_xl:
        t = b["totals"]
        print(f"{b['expiry']:<11}{skew_xl[b['expiry']]:>12.3f}{t['skew']:>12.3f}{t['skew_t']:>12.3f}")
