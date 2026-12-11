# Operations and developer handover

Baseline: 11 December 2026. Commands are procedures for an authorized operator;
writing this handover does not execute them.

## Daily Linux/WSL controls

From the actual project root:
~~~bash
bash start_all.sh
bash logs_all.sh --once --lines 100
bash stop_all.sh
~~~

These are three different actions. stop_all pauses scheduled recovery before
stopping verified project processes. start_all resumes the intended supervisor.
logs_all is observational; Ctrl+C stops the log viewer. The user-service
and original foreground launcher are different ownership modes; inspect status
before deciding which one is in use.

Read-only checks:
~~~bash
ss -ltnp
systemctl --user status nse-ke2-stack.service --no-pager
./venv/bin/python scripts/bod_manager.py --status
journalctl --user -u nse-ke2-stack.service -n 100 --no-pager
~~~

The original run_all/start_system launcher has explicit restart/reuse choices.
managed_stack.py invokes --restart --gamma-weekly --with-api --lan-all. Do not
mistake a restart launcher for a passive health command or run it over an
unrelated listener. A standalone manually running process can exist even when
the systemd unit is inactive; verify actual PIDs and ports.

Linux log locations:
- logs/system-<timestamp>-<pid>/{decoder,ke2-adapter,simulator,indicative-close,api-tester}.log
- logs/bod/YYYY-MM-DD.log
- logs/control/ and logs/service-control.jsonl
- journalctl --user -u nse-ke2-stack.service
- Older dalal_backend.log belongs to the native decoder's original path.

Windows logs are under each app's actual data directory, normally
%LOCALAPPDATA%/<app folder>/logs, with per-launch worker logs and bootstrap
output. Use the app status page for the exact path. Windows apps have separate
folders and do not own each other's workers.

## Startup sequence and what readiness means

1. Resolve a complete authoritative input set or explicitly retained fallback.
2. Validate/hash the master pair and required references before activation.
3. Load native and KE2 consumers against the same generation.
4. Start feed publishers, independent indicative and optional tester.
5. Start the intended consumers, using explicit matching source URLs.
6. Verify actual quote timestamps and subscription coverage.

TCP ready is only a connection check. source_connected is only transport
connectivity. A retained LTP is not a fresh price. A dated master is not proof
of today's token coverage. A successful packet fixture is not a complete
exchange-wire or physical-PC test.

## Daily input ownership

| Input | Typical source/use | Refresh rule |
| --- | --- | --- |
| GreekTokens.csv | Authoritative NSE master -> shared/ | Exchange tokens must come from source; never synthesize missing weekly IDs |
| BSEIndexTokens.csv | Authoritative BSE outright master -> shared/ | Pair consistently with NSE generation and peer identities |
| Previous NSE/BSE FO bhavcopy | Prior available trading day | Select valid dated files; do not use future file to fill a holiday |
| Previous NSE CM bhavcopy | Indicative security mapping / cash refs | Independent from KE2 stock F&O |
| GammaShortDailydata.csv | Exact date/expiry daily features | CW reference must not be assigned to every expiry |
| EventDates.xlsx | Event sizing/availability | Missing required calendar is visible; do not fabricate dates |
| Five CW LUTs | 09:16/17/18/19/09:20+ verdict tables | Match the supplied model generation; wrong row schema must be diagnosed |
| SPAN files | Existing WhiteGamma risk calculation | Version/date and authorized downloader/configuration belong to the app |
| Previous positions/trades | Authorized user portfolio inputs | Private, user-specific and separate from market feed |

The Windows feed-only package needs master/bhavcopy inputs, not the Gamma model,
LUT or calendar. Current feed default source settings reference the Shared host;
review them for each PC. Directory-based bhavcopy selection uses the latest
available date strictly before the operating date.

Linux BOD operates at 08:45 IST with scheduled retry/health checks when installed.
Desktop input checks run while the app is open. Paths unavailable at refresh
can retain the last validated input with warnings and retry_pending. A fallback
is not relabelled as today's authoritative source.

A new candidate must not stop a working stack until validation succeeds.
Unchanged content should not cause a restart. A master update reaches every
consumer via a validated generation/restart. Per-day simulation references
stay frozen once bound by real activity. Do not clear an observed day's
fingerprint merely to suppress a startup error.

## Feed routing, recovery and timestamps

The runtime tracks NSE, BSE derivatives and BSE indices independently. Configured
peers and compatible discovered native publishers may be hot standbys. Identity
checks require the appropriate node/source type and exact metadata fingerprints.
Discovery derives the candidate endpoint from the packet sender and checks the
advertised protocol/port; it is not cryptographic identity or public-internet
service discovery.

Default stale threshold is 10 seconds and stable local recovery is 15 seconds.
Quote freshness uses original receive age and monotonic aging; clock skew beyond
the accepted bound is rejected. OI, TCP pings and capabilities do not establish a
fresh price. A quiet long-dated option can be stale without a total exchange
outage. Inspect per-instrument and per-stream status.

Routed raw consumers reconnect on a source transition for a coherent selected
source snapshot. Never point one PC's native peer configuration at the other
PC's routed publisher. Native-only sharing prevents relay loops.

FinalLtpStore retains genuine prior observations keyed by full contract identity.
A token reused for a different expiry/strike must not inherit its old price.
Restored observations keep original/unknown age and source provenance. This
retention can display a final/quiet price while the feed remains degraded; that
is not evidence of live updates. Indicative cash/futures persistence is a
separate mechanism and has its own timestamp/unknown-origin cases.

## API handoff: practical consumer flow

1. Connect WebSocket to the intended normalized KE2 endpoint.
2. Read capabilities and save the session ID.
3. Request instrument_master; consume all chunks through more:false.
4. Choose actual listed symbol/expiry/strike combinations from metadata.
5. Send subscribe; wait for acknowledgement and immediate full snapshot.
6. Merge streaming quote updates by instrument_id and watch timestamps/status.
7. Use snapshot for current membership, unsubscribe for explicit removals.
8. On reconnect, resume an eligible inactive session or subscribe again if the
   server restarted/session expired. Never assume in-memory sessions persist
   across a process restart.

A subscription replaces that connection's existing rule set. Separate differing
expiry cycles where required. around_future cannot produce an option window
until its exact future is observed. For long expiries with no exact future,
use supported explicit listed strikes rather than a guessed anchor.

Examples (choose actual listed dates/strikes; placeholders are not market data):
~~~json
{"type":"instrument_master","request_id":"master"}
{"type":"subscribe","expiry":"<listed ISO expiry>","underlyings":[
  {"symbol":"SENSEX","segment":"FO_IDX","future":true}]}
{"type":"snapshot"}
{"type":"indices","symbols":["SENSEX"]}
{"type":"unsubscribe","instrument_ids":[12345]}
~~~

Port 9002/19002 is WebSocket JSON, not a REST route. FastAPI is a test client:
GET /health, /capabilities, /instruments, /sessions; POST /sessions and session
subscribe/snapshot/unsubscribe/reconnect/request; quotes/events/SSE observation
and Swagger /docs. Read the current OpenAPI on the selected build for exact
schema. A tester session does not alter another client's subscriptions.

Raw source events market_quote/market_oi/market_index and source_identity are
internal transport. They are not the original legacy analytics messages.
Unsupported eod/bar_1m/reference requests return explicit unsupported errors.

## Gamma and WhiteGamma developer boundaries

The simulator stores:
- observations: exact day/expiry/second/strike/side quote rows;
- lane_results: day/expiry/lane/model-fingerprint results;
- now_requests: explicit user schedules;
- settings: per-day model binding.

Sample only genuine observed quotes. Do not manufacture missing ATM pairs,
repeat stale samples to create a tick history or use a later future to populate
an absent weekly. Independent lanes share the exact intended calculation
functions while retaining their own timing and state. Missing references and
LUT verdicts follow the user-selected fixed-time comparison behavior.

WhiteGamma uses engine.py, black.py, synthetic.py, box.py and span.py for its
existing calculations. server.py owns state/files/UI and feed_client.py owns
the normalized KE2 client. Desktop packaging should not silently change those
numerical modules, trade-column parsing or portfolio semantics.

The original full backtest file has its own research/production main routine.
Starting it directly is not equivalent to starting the live isolated adapter.
Old simulation_server*.py variants remain in the backup for recovery, not as
additional simultaneous strategies.

## Safe change workflow

1. Identify which deployment/build and numerical versus transport boundary is
   affected. Read newest matching-hash evidence before assuming a regression.
2. Back up source plus the relevant database/reference generation.
3. Make isolated changes; keep legacy WS clients compatible.
4. Add meaningful tests for changed behavior. Native packets need bounds,
   truncation, decompression and token identity coverage.
5. Build native targets in a separate directory. Never overwrite the only
   known-good binary during an experiment.
6. Exercise local socket fixtures and new-PC/peer cases on distinct ports and
   fresh databases. Label synthetic packets as fixtures, not live quotes.
7. Validate runtime signatures/resources, then a real authorized trading-session
   feed path. Record source timestamps and exact scope.
8. Publish immutable artifacts/checksums and update the release catalog.
9. Restart live services only under the operator's explicit authorization.
10. Preserve prior artifacts and a documented rollback.

Useful regression commands after restoring compatible dependencies:
~~~bash
./venv/bin/python -m unittest test_ke2_feed test_ke2_api tests.test_gamma_weekly tests.test_bod tests.test_service_control
./venv/bin/python -m unittest discover -s standalone/tests -v
ctest --test-dir build-restored --output-on-failure
~~~

Some tests need FastAPI in .venv-ke2-api rather than the feed venv, and Windows
tests must run on Windows. Consult pinned requirements and recorded package
lists. Do not count skipped platform tests as passed physical Windows checks.

## Native SDK and build ownership

sdk/include/ke2_feed.h is the C ABI. One native context per process; keep callback
storage alive; copy UTF-8 JSON bytes immediately; return promptly; never call a
context API from its callback. The runtime's bounded queue performs heavy work
outside native callbacks. Stop joins workers before destroy/unload.

Linux uses libke2_feed.so; Windows x64 uses ke2_feed.dll. Rebuild for target ABI,
architecture and dependencies. The SDK is a raw decoder library, not the full
application environment or a legacy-analytics replacement.

Dedicated KE2Feed.spec excludes Gamma/portfolio/numerical packages.
SeparateApps.spec creates independent compiled product entry points.
build_signed_ke2_windows.ps1 handles a full release directory so native DLL/PYD
dependencies can be verified/signed. Private signing keys are outside the
backup; valid vendor signatures are retained, invalid signatures must not be
silently replaced. No file is 'signed' merely because a build succeeded.

## Troubleshooting: first discriminating check

| Symptom | First checks and interpretation |
| --- | --- |
| No listener | Correct executable/profile, launcher/bootstrap log, occupied port, Windows policy |
| Connected but no prices | Subscribe; confirm source type/route; genuine packet/quote counters and master identity |
| Wrong/missing expiry | Current authoritative masters, snapshot paths, ID fingerprints, exact listed expiry |
| BSE stale only | FO 2004 vs EQ 2003 membership, interface, mapped outright tokens, actual quiet market |
| NSE packet rejects | Main/indicative layout, raw/LZO boundaries, exact transaction type and fixture evidence |
| Peer connected but refused | Different node, native-only route, exact master hashes, supported protocol, clock age |
| Auto peers absent | UDP 19006/group, NIC/subnet/firewall; use explicit native peer as a diagnostic |
| Retained LTP with stale status | Expected last-observation retention; inspect original timestamp/provenance |
| Gamma source disconnected | Routed raw endpoint, source_identity and matching local master generation |
| Model/reference error | Exact source/ref fingerprints and observed day; restore matching generation or use new DB |
| Indicative prices differ | Separate CM/F&O stream, bhavcopy, timestamps and raw versus derived semantics |
| Windows asks for account | Verify isolated app browser/profile; local KE2 dashboard has no Microsoft login |
| Window closed but process remains | Interactive versus intentional headless mode, lifetime logs, owned job/PIDs |
| Source old after BOD | Share access, source file date, fallback warnings/retry_pending; no missing data invented |
| LAN works only on own PC | Actual remote-PC test, bind host, firewall, VLAN, routing and client URL |
| New PC fails after copying EXE | Entire onedir package, native dependencies/signatures, local user-data paths |

## Backup and KT ownership going forward

Keep one timestamped immutable private snapshot and one exact public source/build
snapshot. Preserve the inventory, SQLite checks, local/share hashes and GitHub
receipt together. Test restore to a new empty folder. Update this KT after
changes to a port, data source, expiry rule, persisted schema, model fingerprint,
signing requirement or startup ownership.

Do not call public Git a replacement for the private simulator/portfolio data
backup. Do not call old build files a verified fresh deployment. Do not delete
the only old reference generation to save space before a recovery drill.
