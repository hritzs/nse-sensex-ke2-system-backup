# WhiteGamma Live

This app replaces `WhiteGammaTemp.xlsm` with a localhost web page. It covers NIFTY, BANKNIFTY and SENSEX. Live prices come straight from the market feed on `:9002`, so Excel, RTD/greekserver and GreekExcel.xls are no longer needed.

```
NSE/BSE multicast -> C++ decoder :9001 -> feed adapter :9002 -> WhiteGamma server :8200 -> browser
                                                    ^
          bhavcopy, C120G_PnLDetail, AUTOTRD files --+   (read from the shares, re-read every 3 s)
```

## What replaced what

| Workbook | Here |
|---|---|
| `RTD("greekserver.rtdfunctions", token " 10/4/6 102")`, `[GreekExcel.xls]MarketWatch` | `feed_client.py`: one feed socket per index+expiry. Subscribes to the future plus the strikes you hold and a window around the forward |
| GreekTokens sheet / `gettoken()` (Greekticker macro, FB!B1 / C1) | `files.tokens`: the daily `\\172.16.1.85\Shared\IndexTokens.csv` and `BSEIndexTokens.csv`, read with `inputs.load_tokens()`, together with the feed's `instrument_master` |
| FB sheet: Synthetic Future per expiry (FB!C live, FB!N close), ATM bid IV, straddle | `synthetic.py` (all FB row types), Synthetic Future & ATM vol table |
| Bhavcopy sheet (`bhavcp`, `getbhavdata()`) | `inputs.load_bhavcopy()` (old NSE layout, UDiFF layout, BSE copy) |
| PrevQty / Cleaner (`PrevTrades` macro, fixed-width C120G/C982 PnLDetail) | `inputs.load_prev_positions()` |
| HPTrades / HDTrades / TNTrades + TradeSheet (3-second file watcher) | `inputs.load_trades()`, polled every `file_poll_seconds` |
| jrvarma.xla `BS*Implied`, `BS*Delta`, `Gamma`, `Vega/100`, `Theta/365`, r = 0 on forward | `black.py` |
| Nifty / Nifty2 / Banknifty / Sensex blocks: per-strike qty, LTP, IV, V, T; D7:G7 totals; FTD, Theta/Vega/Delta/Hedge G/L; ±1/2/5/10 % stress | `engine.compute()`, expiry cards and summary tables |

The formulas are the workbook's own:

- Day left = (15:40 − now) / (15:40 − 09:15), clamped to 0..1.
- T = (expiry − today + day left + extra days) / 365.
- The IV for a strike comes from the OTM option (put below the forward, call above), capped at 7. Both legs at that strike use it.
- G/L split per carried position:
  - theta = BS(prev fwd, prev IV, T now) − prev close
  - vega = BS(prev fwd, IV now, T now) − BS(prev fwd, prev IV, T now)
  - delta = LTP − BS(prev fwd, IV now, T now)
- Hedge G/L = (LTP − buy avg)·buy qty − (LTP − sell avg)·sell qty.

## Synthetic Future (FB sheet)

The app uses the FB row that Excel's `VLOOKUP(expiry, FB!B5:T20, 2)` would hit first. The tag beside each expiry shows which row that is:

| Row | NIFTY | BANKNIFTY | Close value (FB!N) |
|---|---|---|---|
| **M** (first 2 futures) | U = MROUND(anchor,500)+CE−PE, then C = MROUND(U, 50/100)+CE−PE (LTP). The anchor is the near future for the 1st row and the previous M row after that. | Same, with gaps 100/500, always anchored on the near future | V₀ = fut close, then V = MROUND(V_prev, gap)+CEc−PEc; N = MROUND(V, gap)+CEc−PEc |
| **W** (first 4 expiries ≠ 2nd monthly) | K + mid CE − mid PE at the strike with the smallest bid/ask spread among MROUND(C5,500)−500 … +2000 | – | V = MROUND(fut close, gap)+CEc−PEc; N = MROUND(V, gap)+CEc−PEc (gaps 50/100/100/500) |
| **L** (after the 2nd monthly) | Floor/ceil strike interpolation with carry (W = 12 %, 11 %, … per row), as in FB!C13 | Smallest spread among MROUND(MROUND(C25,500),1500) … +6000 | Same interpolation on bhavcopy closes (FB!N13) |
| **S** SENSEX (Sensex!F51; FB isn't used) | Future LTP when the expiry has a future, else K + CE − PE at the table strike with the smallest \|CE − PE\| | | Same rule on closes |

- **Before 09:15 and after 17:55:** every price comes from the bhavcopy close and every row uses its close value, like the workbook's `Cl Flag` (Nifty!K2) and FB!A1. FTD and the G/L columns are therefore 0 before the open.
- **Old quotes ignored:** quotes the feed adapter still holds from an earlier day are never used.
- **Missing live quotes:** where Excel would show 0 or #N/A, the row falls back to its close value and the Method column says `close`.
- **Typed-in cells:** FB!AD17 = 26000 and FB!N19 = 26500 are kept under `synthetic.NIFTY.overrides` in `synthetic.py`.

`python3 tests/validate_synthetic.py` reproduces all 13 cached FB!N values for NIFTY and BANKNIFTY exactly.

## IV change per strike (Nifty!L16)

Each expiry card has **CE** and **PE** checkboxes for its IV change column:

| Checkbox | IV change shown |
|---|---|
| CE | Call IV now − call IV at previous close |
| PE | Put IV now − put IV at previous close |
| Both | Both pairs of columns |
| Neither | OTM side: put below the Synthetic Future, call above |

- **Now:** uses the live Synthetic Future and T = days + day-left.
- **Close:** uses the close Synthetic Future, bhavcopy close and T = days + 1, as in L16.
- The Greeks always use the OTM IV.
- The choice is remembered per expiry in the browser.

## Marking (what-if values) in the position tables

Double-click a **Put qty**, **Call qty** or **IV** cell (IV %, CE IV %, PE IV %), type a value and press Enter. Esc cancels, and an empty value removes that mark.

- **Display:** the marked cell turns purple.
- **What a mark changes:** Greeks, stress and net premium for that expiry are recalculated with the marked value.
  - **IV:** type it in % (for example `25`). An IV % mark applies to both legs of the strike. A CE IV / PE IV mark applies to that leg only.
- **What a mark doesn't change:** the G/L columns stay on your real positions.
- **Where marks are kept:** in `marks.json`, next to `server.py`, so they survive a restart.
- **Which strikes are shown:** only the strikes you hold (previous positions and today's trades), plus any you add or mark.
- **+ Strike:** type a strike and press Enter to add it to that table, for example to see its price and IV or to mark a qty on it. Only listed strikes are accepted; the message names the nearest one otherwise. Added strikes have a small **+** tag.
- **Clearing:** each position table's **↺ Refresh** button removes that table's marks and added strikes, going back to the strikes you hold with formula values.
- **V (k) / T (k):** blank when the value is 0.0, e.g. on a conversion where the legs cancel.

## Column widths

Every table keeps its own widths in the browser.

All tables:

- **Resize:** drag a header edge.
- **Fit one column:** double-click its header edge. The column is sized to its current content and then stays fixed.
- **Col width + Set all:** gives every column of that table the number you type.

Position tables (one per expiry):

- **Fixed widths (default):** standard fixed widths that don't move as prices tick.
- **Fit all:** sizes every column to its current content, then keeps those widths fixed.
- **Default:** back to the standard fixed widths.

Greeks & P&L, VAR Summary, Synthetic Future & IV:

- **Auto fit (default):** columns are sized to their content and stretched to fill the panel, so there's no blank space. The widths are worked out once. They're redone only when the window size, the columns or the rows change, or a value no longer fits, so they don't wobble with every tick.
- Dragging an edge or **Set all** switches the table to fixed widths. **Auto fit** switches it back.

## Trade files strip

The second line of the top bar has one box per trader, combining that trader's NSE and BSE trade files:

`Hardik · 12:13:23 1m ago · Buy 5,840 · Sell 5,840 · ● NSE ● BSE`

- **Time:** the later of the two files' last-modified times (IST), and how long ago. Re-checked every 3 s.
- **Buy / Sell:** total quantity of today's index trades across both files.
- **● NSE ● BSE:** green when today's file is there, red when it isn't.
- **Hover** the box for each file separately: path, modified time, trades, buy/sell, split by index.

## Borrow and Lend tabs (BorrowLend.xlsx)

Two tabs after **Synthetic Future & IV** carry the BorrowLend workbook: box spreads priced on the live best bid / ask (MarketWatch L "Buy Price" = bid, O "Sell Price" = ask).

| Workbook sheet | In the app |
|---|---|
| Borrow (NIFTY), BorroB (BANKNIFTY) | **Borrow** tab, Index = NIFTY / BANKNIFTY |
| Lend (NIFTY), LendB (BANKNIFTY) | **Lend** tab |
| Borrow Top Pairs / Lend Top Pairs | the Overall and By-expiry tables in each tab |
| Sheet2 (BR1, BR2, LN1, LN2) | the "best borrow cost / best lend yield" boxes per expiry |

- **Grid:** strikes = MROUND(near future, 500) ± 15 × 500 (31 × 31). Row = lower strike K1, column = higher strike K2; only K1 < K2 is priced.
  - Borrow cell: (K1 + CE1 bid × STT − PE1 ask × PE factor − (K2 + CE2 ask × CE factor − PE2 bid × STT)) / (K1 − K2) × 365 / days × 100.
  - Lend cell: (−(K1 + CE1 ask × CE factor − PE1 bid × STT) + (K2 + CE2 bid × STT − PE2 ask × PE factor)) / (K2 − K1) × 365 / days × 100.
  - A cell is blank when any of its four prices is missing; days = expiry − today, so an expiry on its expiry day has no values (as in the workbook).
  - CE / PE factor = 1 when "Squaring off short CE / PE" = Y, otherwise the buy cost multiplier (1.00126). STT on sell legs = 0.9975.
- **Top pairs:** only pairs with both strikes inside Future Price × (1 ± Range %), Future Price = the near future's LTP. Borrow ranks lowest first, Lend highest first; Top N per expiry and overall.
  - Difference ₹ = box width − net premium; Trading cost ₹ = the cost-multiplier and STT parts of the four legs; Diff @ input ₹ = width × input % × days / 365 − trading cost (Borrow) or + trading cost (Lend).
  - The four leg prices used are shown in the last columns.
  - **Squares off:** a row is highlighted (amber, with a bar on the left) when one or more of its four legs would close or reduce a live position: buying where you're short or selling where you're long. The live position is previous close + today's trades (marks aren't applied). The column lists those legs with the current position; hover it for the full list.
- **Settings** (top of each tab, saved in `box.json` and shared by everyone viewing): up to three expiries, Top N, input %, Range %, squaring off CE / PE. The buy cost multiplier (1.00126) and STT on sell legs (0.9975) are shown locked 🔒 and can't be changed, from the page or the API. **Defaults** puts back the workbook's values (Borrow NIFTY: 30Mar2027, 29Jun2027, 29Dec2026; BANKNIFTY: 23Nov2026, 29Dec2026; Lend NIFTY: 30Mar2027, 29Dec2026; BANKNIFTY: 27Oct2026, 29Dec2026 with squaring off Y / Y).
- **Show grid** under an expiry opens the full sheet grid as a heat map (green = better), with the top-N cells outlined and cells outside the bounds faded. It refreshes every 2 s while open and keeps its scroll position; the strike headers stay in view while you scroll.
  - **Click a cell** for a crosshair: its row and column are tinted, the two strike headers turn blue, and a line above the grid shows Row K1 × Column K2, the width, the rate and the four legs with their prices. Click it again (or **clear**) to remove it; the pick stays through refreshes.
- The grid strikes of the chosen expiries are subscribed on the feed automatically. Outside market hours there are no live bid / ask, so the grids are empty.
- `tests/validate_box.py BorrowLend.xlsx` checks the calculation against the workbook's saved values (all grids and Top Pairs match).

## Marking a Synthetic Future from another expiry

If an expiry's Synthetic Future is calculated wrongly (e.g. a far month with thin quotes), mark it from a liquid expiry in the **Synthetic Future & IV** tab:

- **Mark from:** pick the liquid expiry of the same index, e.g. 29Dec2026 for the 30Mar2027 row.
- **± points:** type the difference and press Enter: `300` means 30Mar2027 = 29Dec2026 Synthetic Future + 300; `-300` means − 300.
- The marked row turns purple and **Method** shows `= 29Dec2026 +300.00` (hover it for the calculated value). The marked value is used everywhere that expiry's Synthetic Future is used: its position table, Greeks, IV, P&L and VAR.
- The same rule is applied to the close value too (Close Syn Fut = 29Dec2026 close + 300), so FTD and IV change stay consistent and FTD is still 0 before the open.
- Set **Mark from** back to **—** to remove one mark, or press **↺ Refresh** in the tab's toolbar to remove all of them, for every index whatever the **Index** filter shows. The toolbar shows how many rows are marked across all indices. Marks are saved with the other marks in `marks.json` and survive a restart.

## Index tabs: expiry buttons and layout

- **Expiry buttons:** under the NIFTY / BANKNIFTY / SENSEX tabs there's an **All** button and one button per expiry (with its M/W/L tag). Click expiries to pick one or several (click again to drop one); only the picked tables are shown. **All** clears the picks and shows every table. Expiries without a position are greyed. The choice is remembered per index.
- **Layout:** the position tables run in date order, top to bottom and then left to right. A table goes under the previous one while the column's strike rows add up to no more than the **Column length**; otherwise it starts a new column to the right. Scroll sideways for later columns.
  - **Column length** (next to the expiry buttons): empty means the biggest table's row count. For example, if 29-Dec has 50 rows, then 03-Nov (30) and 09-Nov (20) stack in one column, but 03-Nov (30) and 09-Nov (25) sit side by side. Type another number and press Enter to change it; it's kept in the browser.

## Net premium

**Net prem ₹Cr** in Greeks & P&L is premium received minus premium paid, at current prices: positive when you're net short premium, negative when net long.

## Skew (Nifty!J10)

`Nifty!J10 = J100 = SUM(J64:J99) / 100`, with each `J64.. = (strike − F52) × V / 100`, where F52 is the expiry's Synthetic Future and V = V(k) of that strike (CU + CV) / 1000. So per expiry:

**Skew = Σ over strikes held of (strike − Synthetic Future) × V(k) / 100 / 100**

- Shown in each position card as **Skew**. **Skew /√T** = Skew ÷ √(T / T of the nearest expiry you hold) (Nifty!W:X) is in Greeks & P&L only.
- Greeks & P&L has **Skew /√T** per index (the sum over expiries, Nifty!X11) and per expiry in the drop-down rows; raw **Skew** is in Columns ▾ (off by default).
- Checked against the workbook's saved values: 03Nov, 09Nov, 23Nov and 28Dec2027 match exactly; 29Dec, 30Mar and 29Jun differ by under 1 % (the far forwards / vega differ slightly), and 27Oct differs because of the 25000 CE whose IV the workbook's add-in failed on.
- Differences on purpose: T is days + day left for every expiry (the workbook adds day left or +1 only to some blocks), and the nearest expiry is included in the total (Nifty!X5 is empty in the workbook, so X11 leaves it out).

## Token check

Live prices only come for contracts in the feed's token list (its instrument master, built from `GreekTokens.csv` / `BSEIndexTokens.csv` on the feed PC when the adapter starts). The app compares that list with your own data every second:

- **Held or traded today but not in the token list:** a red box under the top bar names them (with the position), and the Feed pill turns amber with "N not in token list". These contracts use the previous close until the feed adapter's inputs are refreshed on the feed PC; the app then picks up the new list by itself within a few minutes.
- **Previous bhavcopy expiries / strikes not in the token list:** listed in the Feed pill's drop-down, under **Token check**, together with ✓ lines when everything is covered.

### Daily token files (1.85)

The exchange lists new contracts every morning (e.g. NIFTY 25Jan2027 when the third-month future starts). The app reads the same files the workbook's Greekticker macro uses (FB!B1 / C1): `\\172.16.1.85\Shared\IndexTokens.csv` and `\\172.16.1.85\Shared\BSEIndexTokens.csv`. They appear as **tokens 1 / tokens 2** in Input files, and are re-read whenever they change.

- **Expiries** everywhere (index tabs, Synthetic Future & IV, the FB row order) are the feed's list **plus** these files. An expiry listed today shows up even before the feed adapter knows it.
- Such an expiry is marked **not in feed** (red in the Method column and on its position card) and has no live prices. A red box under the top bar names it.
- **To get live prices:** run the input refresh on the feed PC (`bash start_system.sh --refresh-inputs --restart ...`). The app re-reads the feed's list every minute while something is missing (every 5 minutes otherwise). The new expiry starts pricing by itself; **no restart of run.bat is needed**.
- Until then you can still mark it from another expiry (Mark from / ± points).
- **Layout read:** a header row with Token / Symbol / Expiry / Strike / OpType is used by name. Without a header the Greekticker layout is used: A token, D symbol, E expiry, F strike, G option type. Expiry can be a date (`25-Jan-2027`), an Excel serial or NSE seconds. Strikes in paise are divided by 100.
- The log (and the window running run.bat) shows `Tokens <path>: N lines, M index contracts, skipped ..., first line: ...` each time a file is read. Send that line if a file reads 0 contracts.

**FB rows follow the workbook's positions.** The Synthetic Future & IV tab always shows the FB rows: 2 monthlies, the weeklies, and the first 8 expiries after the 2nd monthly (FB rows 13–20), plus anything you hold. Far rows take their gap and interest by position (`far_gaps` / `far_interest`), as FB!W13:W20 does. So when a new expiry such as 25Jan2027 is listed, it becomes the first far row (gap 500, 12%, parity method) and every later far expiry moves down one row (30Mar2027 now uses row 2's 1500 / 11%, and so on). That is exactly what the workbook does once its GreekTokens sheet has the new expiry. To pin a rate to a date instead, use `synthetic.NIFTY.far_interest_by_expiry`.

## Typing over Greeks & P&L cells

The **Other** columns of Greeks & P&L (now **Net prem ₹Cr**) can be marked like the qty / IV cells:

- **Double-click** an index or expiry cell, type the value as shown (₹ crore, received = +) and press Enter; empty = back to the calculated value, Esc cancels. The cell turns purple; hover it for the calculated value.
- An index row you haven't typed over adds up its expiries, so typing over an expiry changes the index and TOTAL too (shown in italic purple).
- **↺ Refresh** in the table header clears all typed-over values; the header shows how many there are. They're saved with the other marks (`marks.json`) and shared by everyone viewing.

## Selecting cells (like Excel)

Works in every table: Greeks & P&L, VAR Summary, position tables, Synthetic Future & IV, Borrow / Lend tables and grids.

- **Drag** across cells to select a block; **Shift + click** extends it; **Esc** (or ✕) clears it.
- The bar at the bottom right shows **Count, Sum, Average, Min, Max** of the numbers selected.
- **Ctrl + C** (or **Copy**) copies the block as tab-separated text, numbers without thousands separators, ready to paste into Excel.
- The selection stays through the 1-second refreshes. Double-click to mark a qty / IV still works as before.
- In Greeks & P&L / VAR Summary an index's expiry rows open from its **name** cell (the rest of the row is for selecting).

## Margin (SPAN + Exposure)

Greeks & P&L has **Margin ₹Cr** and **Next-day ₹Cr** columns (and **SPAN ₹Cr** / **Exposure ₹Cr**, off by default, in Columns ▾). They are worked out from the exchange's daily SPAN risk file on the live positions: previous close positions plus today's trades (typed-over marks are not included). Hover a value to see the breakdown.

- **Port of SmartGreek's calculator** (`span.py`): scan risk (worst of the 16 risk-array scenarios per scan tier), calendar spread charge, short option minimum, minus net option value = SPAN. Exposure is charged on short options gross (AEL % per contract, else 2 % near / 3 % deep OTM / 5 % 9+ months out) and on net futures at 2 %. Margin = SPAN + Exposure.
- **Next-day** leaves out contracts that expire today.
- **SPAN floored at 0** per index, so a net-long option book does not show a negative SPAN. Set `span.floor_span` to `false` to keep it as the original does.
- **Underlying price** for exposure: the near-month future (live, or the close).
- **Files** (folder `span` next to server.py; shown in Input files as SPAN NSE / SPAN BSE / exposure % (AEL)):
  - NSE: downloaded every 5 minutes from `nsearchives.nseindia.com/archives/nsccl/span/nsccl.YYYYMMDD.{s,i5..i1}.zip` (newest available, else the previous day's).
  - BSE (SENSEX): no download address yet. Put `BSERISK*.spn` in the folder, or set `span.bse_urls`.
  - AEL `F_AEL_OPT_CONTRACTS_ddmmyyyy.csv`: tried at a few NSE addresses; you can also drop it in the folder.
  - What was tried and loaded is written to `span/span_status.txt`.
- **Not modelled** (as in SmartGreek): spot-month charge, inter-commodity spread credits, futures calendar relief on exposure.

## Keyboard shortcuts

| Keys | Does |
|---|---|
| Alt+N / Alt+B / Alt+S | NIFTY / BANKNIFTY / SENSEX tab |
| Alt+F | Synthetic Future & IV tab |
| Alt+R / Alt+L | Borrow / Lend tab |
| Alt+G / Alt+V | minimise / maximise Greeks & P&L / VAR Summary |

| Ctrl+PageDown / Ctrl+PageUp | next / previous tab (NIFTY → BANKNIFTY → … → Lend → NIFTY) |

Press **?** in the top bar for the list; hover a tab to see its key. Alt+F replaces the browser's own Alt+F menu while the page has focus. While typing in a mark / width / input box the box is left first, then the shortcut runs.

## Layout helpers

- **− / +** at the left of the Greeks & P&L and VAR Summary headers minimises / maximises each panel (remembered in the browser). With one minimised the other takes the full width.
- **Expiry navigator** (under the expiry buttons, replaces the scroll bars): one block per column of tables, labelled with its expiries; the blue box is the part on screen. Drag the box, click a block to jump there, turn the mouse wheel over the strip, or use ◀ ▶ to go one column at a time. Shift + wheel over the tables also moves sideways. It only shows when the tables are wider than the window.
- The Greeks block of each position card has grid lines between its cells.
- **Page zoom** (top bar, like Excel): **−** / **+** and the percentage. Click the percentage to reset to 100 %. Steps: 50 % … 200 %.
- **Save** (top bar): writes the layout to `ui_state.json` next to the app: open tab, column widths, Columns ▾ checkboxes, minimise state, zoom, "positions only", IV mode, expiry filters. It's loaded on the next start, so click **Save** before closing the EXE. Cell **marks** are already saved by themselves in `marks.json`.

## Greeks & P&L columns

**Columns ▾** in the Greeks & P&L header opens check boxes for every column, grouped as Greeks (Delta, Gamma, Vega, Theta), P&L (FTD, Theta/Vega/Delta/Hedge G/L) and Other (Net prem). Untick to hide; **all** / **none** switch a whole group. The choice is kept in the browser.

## Expiry drop-downs

In **Greeks & P&L** and **VAR Summary**, click an index row (▶) to open its expiry-wise rows underneath; click again to close. Each table opens and closes on its own, and the browser remembers which rows are open. An expiry is listed when it has a position, a futures quantity, a mark, or any P&L or stress value.

In the **Synthetic Future & IV** tab, **Columns ▾** lets you show or hide each column. Besides the results, you can show the inputs of the FB calculation, which are hidden by default:
- **Live calculation:** near future LTP, anchor, rough step, Temp strike and Temp CE/PE, Temp Fut (FB U), K, CE/PE used, bid/ask, spread, candidate strikes, Floor Strike / Ceil Strike (FB X/Y), CE@Floor, PE@Floor, CE@Ceil, PE@Ceil, Floor Future / Ceil Future (FB Z/AA), interest, days.
- **Close calculation:** near future close, V strike and V CE/PE close, V, K close, CE/PE close, AC/AD/AE/AF, overrides.
- **ATM IV:** T, CE/PE IV, close ATM, close CE/PE and close CE/PE IV.

## Checked against the workbook

`python3 tests/validate_vs_workbook.py` recomputes the NIFTY book from your 23-Oct bhavcopy and positions. It uses the pre-open state the workbook was saved in, then compares against the values cached in the .xlsm:

| Expiry | Forward | Delta | Gamma | Vega | Theta |
|---|---|---|---|---|---|
| 27-Oct | exact | −5,917 vs −5,947 | ≈ | −36,829 vs −38,406 | 184,986 vs 204,082 |
| 03-Nov | exact | exact | exact | exact | exact |
| 09-Nov, 23-Nov | exact | exact | | | |
| 29-Dec | 22,805 vs 22,812 | −66,265 vs −66,169 | | | |

- **27-Oct gap:** one strike explains all of it. jrvarma.xla failed to solve the 25000 CE at ₹0.55 with 2 days left and returned 0.10. The correct IV is 0.48. That single strike accounts for exactly 30.2 delta, 1,578 vega and 19,096 theta.
- **29-Dec gap:** this came from the old forward method and is now fixed. See *Synthetic Future* above.

## Desktop application (native window, no browser)

The same app runs in its own window: `desktop_app.py` starts the server on 127.0.0.1 and opens a native window (pywebview, Edge WebView2 on Windows) on it. Closing the window stops the server. Everything (config, feed, files, marks, SPAN, API) is the same as with run.bat.

**Run from source:** double-click **`run_desktop.bat`**. It installs the packages (including `pywebview`) the first time.

**Build the EXE:** double-click **`build_desktop.bat`**. It makes a clean `.buildenv` virtual environment (so Anaconda's numpy / Qt / IPython are not packed in), builds with `WhiteGammaLive.spec`, and copies `WhiteGammaLive.exe` next to `config.json`.

- **Files next to the EXE:** `config.json` is read from there (else the copy baked in at build time). `marks.json`, `box.json`, `ui_state.json`, the `span\` folder, `trade_check.txt` and `whitegamma.log` are written there.
- **UI updates without a rebuild:** a `static\` folder next to the EXE is used instead of the baked-in page. Rebuild only for changes to the `.py` files.
- **Port:** 8200, or a free port if run.bat already has 8200. The window only listens on 127.0.0.1; use run.bat to serve other PCs.
- **Linux / macOS:** `bash run_desktop.sh` (or `bash run_desktop.sh config.wsl.json`).

## Run it on another Windows PC (e.g. 172.16.1.104), feed on 172.16.9.119

1. Copy this folder to the PC, then double-click `run.bat`. It finds Python (Anaconda is fine), installs the three packages once, runs `check_feed.py`, and opens <http://127.0.0.1:8200/>.
2. `config.json` already points to `ws://172.16.9.119:9002/`. It reads the shares through their `//172.16.x.x/...` paths, so nothing needs to be mounted. The Windows user needs read access to those shares.
3. On 172.16.9.119, the feed adapter must listen on the LAN. `bash run_all.sh` does this; so does `start_system.sh ... --lan`. Windows firewall and WSL port forwarding there must also allow TCP 9002. To check from the PC, run `Test-NetConnection 172.16.9.119 -Port 9002` in PowerShell, then `python check_feed.py`.

## Open it from other PCs

`config.json` sets `"http_host": "0.0.0.0"`, so the app listens on the network.

1. On the host PC, run **`allow_lan.bat`** once. It asks for administrator rights and opens TCP 8200 in Windows Firewall.
2. Start the app with `run.bat`. The window prints the address to share, for example `http://172.16.1.104:8200/`.
3. On any other PC on the LAN, open that address in a browser. Nothing needs installing there.

Every viewer sees the same live data. By default (`"marks_from": "all"`) any viewer can mark values and press ↺ Refresh, and the marks are shared by everyone. Set `"marks_from": "local"` to allow marking only on the host PC; other PCs can still view. There is no login, so keep it on the office LAN only.

## Run it on the feed machine itself (WSL)

Use `config.wsl.json` (feed on 127.0.0.1, shares mounted by `mount_shares.sh`):

```bash
cd /home/administrator/projects/nse-fo-low-latency-decoder
unzip whitegamma_live.zip            # creates ./whitegamma
sudo bash whitegamma/mount_shares.sh # mounts \\172.16.1.85, \\172.16.9.170, ... under /mnt/wg
bash run_all.sh                      # decoder + feed adapter as today (terminal 1)
PY=/path/to/python bash whitegamma/run.sh config.wsl.json   # terminal 2
```

Open <http://127.0.0.1:8200/>. To open it from another PC, set `"http_host": "0.0.0.0"` in `config.json` and allow TCP 8200 in the firewall.

Without the live feed, `bash whitegamma/demo.sh /path/to/the/feed/adapter.py` runs a synthetic decoder. It goes through your real feed adapter, using the sample files exported from the workbook.

## config.json

- `feed_url`: the feed adapter address (default `ws://127.0.0.1:9002/`).
- `files.*`: path templates.
  - `{prev:%d%b%Y!}` gives `23OCT2026` (the `!` upper-cases).
  - `{prev:%d%m%Y}` gives `23102026`; `{today:%m%d}` gives `1026`.
  - If the exact bhavcopy or positions file is missing, the newest matching file is used. The file pill turns amber.
  - Trade files never fall back to an older day.
- `files.tokens`: the daily token files (see Token check). Remove the entry to use only the feed's list.
- `master_refresh_gap_seconds` (60) / `master_refresh_seconds` (300): how often the feed's list is fetched again while the token files list something it lacks, and otherwise.
- `prev_date_file`: the `bhavdat.csv` the workbook used, where A2 is the previous trading date. You can set `prev_date` explicitly instead. Without either, the app uses the previous weekday minus `holidays`.
- `trade_columns`: 0-based columns in AUTOTRD.txt. The default is the HPTrades mapping: D symbol, E expiry, F strike, G type, N side 1/2, O qty, P price.
- `indices.*`:
  - `board_expiries`: how many near expiries appear on the FB board.
  - `fwd_round`: the strike grid for parity (NIFTY 100, BANKNIFTY/SENSEX 500).
  - `chain_strikes_each_side`: the feed subscription window.
- `price_source`: `"ltp"` (as in the sheet) or `"mid"`.
- `expiry_extra_days`: the Nifty!BJ24:BK28 table, as `{"2026-12-29": 1}`.

## Please confirm

1. **AUTOTRD.txt layout.** The trade parser follows the HPTrades column mapping. All of today's HP/HD/TN sheets were empty, so I couldn't see a real file. If a trade file shows rows = 0 while trades exist, send one line of it.
2. **Positions source.** I read `\\172.16.1.85\Gdata\C120G_PnLDetail_<ddmmyyyy>.TXT`. That's the file `CPTrades` copies to the C982 name. It's parsed with the same fixed-width columns.
3. **SENSEX trades.** Read from the BSE trade files, the same six files merge_trades_watcher.py pastes into Excel: `<MMDD>AUTOTRD.txt` in each trader's `...\BSE\FO` folder. They're pipe-delimited: F trading symbol (e.g. `SENSEX26N0582000CE`), G B/S, H qty, I price, M trade date. In `config.json` they're the `files.trades` entries with `"format": "bse"`. As in the watcher, only rows dated today are used: column V for NSE files, column M for BSE files. Monthly expiries are worked out as the last Thursday, then moved to the listed expiry of that month if the exchange shifted it.

## Not ported

- Manual helpers: ref-IV snapshots (`RefAct`/`RefAll`, rows 72–221), IV overrides (L14 "C"/"P"), and the per-expiry carry inputs in G12/S12.
- FINNIFTY and MIDCPNIFTY (hidden sheets). Add them to `indices` to enable.

Endpoints: `GET /` (page), `GET /api/state` (the full JSON snapshot), `POST /api/reload` (re-read files), `WS /ws` (one snapshot per second).
