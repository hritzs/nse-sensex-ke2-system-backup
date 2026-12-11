"""Check box.py against the cached values in BorrowLend.xlsx (quotes, grids and Top Pairs as last saved).

    python tests/validate_box.py path/to/BorrowLend.xlsx
"""
import sys
from datetime import date
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import box  # noqa: E402

wb = openpyxl.load_workbook(sys.argv[1], data_only=True)
TODAY = date(2026, 10, 26)          # Borrow Top Pairs!B5 as cached
P = dict(box.DEFAULT_PARAMS)
bad = 0


def num(v):
    return v if isinstance(v, (int, float)) else None


def sheet_blocks(name, kind, blocks):
    """blocks: (header row, first grid row, helper CE row, helper PE row)"""
    global bad
    ws = wb[name]
    sq_ce, sq_pe = ws["D28"].value, ws["D29"].value
    out = []
    for hdr, r0, hce, hpe in blocks:
        exp = ws.cell(hdr, 7).value.date().isoformat()
        strikes = [ws.cell(r0 + i, 7).value for i in range(31)]
        q = {}
        row_side = ("bid", "ask") if kind == "borrow" else ("ask", "bid")
        col_side = ("ask", "bid") if kind == "borrow" else ("bid", "ask")
        for i, k in enumerate(strikes):
            q[(k, "CE", row_side[0])] = num(ws.cell(r0 + i, 40).value)
            q[(k, "PE", row_side[1])] = num(ws.cell(r0 + i, 41).value)
            q[(k, "CE", col_side[0])] = num(ws.cell(hce, 8 + i).value)
            q[(k, "PE", col_side[1])] = num(ws.cell(hpe, 8 + i).value)
        days = (date.fromisoformat(exp) - TODAY).days
        grid, rl, cl, cef, pef = box.build_grid(kind, strikes, lambda k, t, s: q.get((k, t, s)), days, P, sq_ce, sq_pe)
        n = cmp = 0
        for i in range(31):
            for j in range(31):
                want = num(ws.cell(r0 + i, 8 + j).value)
                got = grid[i][j]
                if want is None and got is None:
                    continue
                cmp += 1
                if want is None or got is None or abs(want - got) > 1e-6 * max(1, abs(want)):
                    n += 1
                    if n <= 3:
                        print(f"  {name} {exp} K1={strikes[i]} K2={strikes[j]} want {want} got {got}")
        bad += n
        print(f"{name:8s} {exp} grid: {cmp - n}/{cmp} cells match")
        out.append((exp, days, strikes, grid, rl, cl, cef, pef))
    return out


def check_top(name, kind, blocks, table_rows, overall_row):
    global bad
    ws = wb[name]
    F = ws["H3"].value
    lo, hi = F * (1 - P["range"]), F * (1 + P["range"])
    tops = []
    for (exp, days, strikes, grid, rl, cl, cef, pef), r0 in zip(blocks, table_rows):
        top = box.top_pairs(kind, exp, days, strikes, grid, rl, cl, cef, pef, P, lo, hi)
        tops.append(top)
        n = 0
        for i in range(20):
            want = [ws.cell(r0 + i, c).value for c in (4, 5, 7, 8, 9, 10)]
            if want[2] in (None, ""):
                if i < len(top):
                    n += 1
                continue
            g = top[i] if i < len(top) else None
            got = [g["k1"], g["k2"], g["rate"], g["diff"], g["cost"], g["at_input"]] if g else [None] * 6
            if any(a is None or b is None or abs(a - b) > 1e-6 * max(1, abs(a)) for a, b in zip(want, got)):
                n += 1
                if n <= 3:
                    print("   want", want, "\n   got ", got)
        bad += n
        print(f"{name} {exp}: {20 - n}/20 top rows match")
    allp = sorted([(p["rate"], bi, ri, p) for bi, t in enumerate(tops) for ri, p in enumerate(t)],
                  key=(lambda x: (x[0], x[1], x[2])) if kind == "borrow" else (lambda x: (-x[0], x[1], x[2])))
    n = 0
    for i in range(20):
        want = [ws.cell(overall_row + i, c).value for c in (4, 5, 7)]
        want[0:0] = [ws.cell(overall_row + i, 2).value.date().isoformat()]
        p = allp[i][3]
        got = [p["expiry"], p["k1"], p["k2"], p["rate"]]
        if want[0] != got[0] or want[1] != got[1] or want[2] != got[2] or abs(want[3] - got[3]) > 1e-9:
            n += 1
            print("   overall want", want, "got", got)
    bad += n
    print(f"{name} overall: {20 - n}/20 rows match")


b = sheet_blocks("Borrow", "borrow", [(1, 2, 108, 109), (36, 37, 111, 112), (71, 72, 114, 115)])
l = sheet_blocks("Lend", "lend", [(1, 2, 73, 74), (36, 37, 76, 77)])
sheet_blocks("BorroB", "borrow", [(1, 2, 73, 74), (36, 37, 76, 77)])
sheet_blocks("LendB", "lend", [(1, 2, 73, 74), (36, 37, 76, 77)])
check_top("Borrow Top Pairs", "borrow", b, [32, 55, 78], 9)
check_top("Lend Top Pairs", "lend", l, [32, 55], 9)
print("ALL MATCH" if not bad else f"{bad} mismatches")
