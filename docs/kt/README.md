# System knowledge transfer - 11 December 2026

Start here for operations, development handover and migration. This is a
backup/KT baseline, not a declaration of new market-feed certification.

## What this system does

The project receives authorized NSE/BSE multicast, identifies contracts using
authoritative masters, decodes real market observations, and supplies independent
market-data and calculation consumers. It also contains desktop packages,
simulators, historical launch variants and operational backup tools.

Two supported deployment families coexist. Choose one deliberately on a feed PC.

1. **Linux/WSL stack**: original C++ decoder/legacy analytics, KE2 Python adapter,
   all-expiry Gamma simulator, independent indicative C++ server and FastAPI tester.
2. **Windows desktop stack**: KE2Feed, WhiteGamma and GammaSimulator have separate
   process ownership, settings and user-data folders. A dedicated newer KE2-only
   package excludes model/simulation numerical runtime dependencies.

The feed is not an order-placement application. Source failover does not instruct
a broker square-off. Portfolio and simulation calculations are separate from
market-data transport. Existing hedge/PnL/model behavior is retained in the backup.

## Current observed baseline

- Client date/timezone for this handover: 11 December 2026, Asia/Kolkata.
- No project listeners were found on WSL ports 8000/8100/9001/9002/9003 during
  inspection. No live services were started, stopped or restarted for this backup.
- The last workspace data/bod/active.json receipt is dated **3 November 2026**.
  Its old expiry list is historical; refresh authoritative inputs before relying
  on the system on a new PC. Availability of a long-dated token is not proof of
  current/next weekly completeness.
- The current Windows KE2 user-data directory exists and contains about 10 GB
  of application data. Its selected mutable state is included privately.
- The workspace inventory contains approximately 51,350 files / 39.3 GB before
  this backup's own generated outputs, plus relevant external runtime files.
- The public GitHub destination is hritzs/nse-sensex-ke2-system-backup.
  Per the user's explicit choice, source/docs/distributable builds go there;
  the complete private snapshot goes to Shared/Hritik.
- Historical receipts include both blocked Windows tests and later successful
  Windows tests. A receipt applies only to the exact binary/hash and scope named
  in it. A same-PC LAN-address check is not a test from another physical PC.
- The latest file called KE2Feed.zip and the older LATEST_RELEASE.json describe
  different archives. Consult the new artifact catalog and SHA-256, not filenames
  alone. This backup does not rebuild or silently replace those binaries.

## Read in this order

| Document | Use |
| --- | --- |
| [BACKUP_CONTENTS_AND_RECOVERY.md](BACKUP_CONTENTS_AND_RECOVERY.md) | Exact private/public backup scope and recovery contract |
| [NEW_PC_MIGRATION.md](NEW_PC_MIGRATION.md) | Restore/move a PC, choose deployment, validate and roll back |
| [OPERATIONS_AND_DEVELOPMENT.md](OPERATIONS_AND_DEVELOPMENT.md) | Daily operation, debugging, code ownership, changes |
| ../../KE2_DEVELOPER_API.md and ../../KE2_API_EXAMPLES.json | Existing client protocol/examples |
| ../../KE2_ONLY_WINDOWS.md | Newer dedicated KE2 desktop behavior and signing |
| ../../SEPARATE_WINDOWS_APPS.md | Original three-executable split and controls |
| ../../BOD_AND_SENSEX.md | Linux BOD, expiry/ref rules and exchange distinctions |
| ../architecture/HLD.md, LLD.md and ADR.md | Detailed native/server design and decisions |
| ../../standalone/ARCHITECTURE.md | Desktop distribution architecture |
| Backup FULL_MANIFEST.json / SOURCE_INVENTORY.jsonl | Exact saved files, hashes, snapshots, exceptions |
| Backup PUBLIC_EXPORT_MANIFEST.json / build catalog | Exact GitHub content and retained build variants |

Older documents describe dated deployments. If a date/port/capability conflicts,
use this index, current source/settings, exact artifact manifest and newest
matching-hash evidence. Do not reinterpret an old 'currently running' statement
as current operational state.

## Top-level architecture

~~~mermaid
flowchart LR
    M[Authoritative masters and references] --> L[Contract identity and BOD snapshots]
    N[NSE F&O multicast] --> C[C++ decoder / native DLL]
    B[BSE F&O and EQ indices] --> C
    L --> C
    C --> RAW[Native-only raw publisher]
    C --> R[Freshness and per-stream source router]
    P[Compatible peer PC native publishers] --> R
    R --> K[Normalized KE2 WebSocket]
    K --> W[WhiteGamma application]
    R --> G[Gamma simulator]
    K --> T[FastAPI tester]
    CM[NSE F&O and CM multicast] --> I[Independent indicative/cash-futures server]
    L --> I
~~~

The WSL path uses the C++ executable and its separate /ke2-source route, followed
by the Python adapter. The Windows path hosts the native SDK DLL and routing in
owned workers. Native publishers never forward fallback observations as native
data. This prevents a loop between peer PCs.

Indicative receives its own NSE F&O/CM streams. Its cash/indicative observations
are not equivalent to KE2 stock F&O or BSE equity security books.

## Components and primary source map

| Area | Files | Responsibility / dependency |
| --- | --- | --- |
| Native entry/network | src/main.cpp, include/config.h | Multicast joins, queue, workers, diagnostic counters |
| Contract loading | src/contract_loader.cpp, include/contract_loader.h | Exchange token identity, contract data and dates |
| Packet decoding | src/decoder.cpp, src/parser_7208.cpp | Framing, decompression, NSE/BSE fields and bounds |
| Raw bridge | src/market_feed.cpp, include/market_feed.h | Source observations before analytics gating |
| Legacy analytics | src/analytics_engine.cpp, bs.cpp, iv.cpp, greeks.cpp | Existing derived analytics and legacy values |
| Legacy WebSocket | src/ws_server.cpp | Legacy clients plus separate raw source route |
| Metadata/KE2 | ke2_feed_server.py | Master, instrument lookup, dynamic selection and JSON protocol |
| Native SDK | sdk/include/ke2_feed.h, sdk/src/feed_sdk.cpp | C ABI shared by Windows DLL and Linux .so |
| Indicative/cash | indicative_close_server/server.cpp | Independent NSE F&O/CM dashboard and retained observations |
| Gamma adapter | gamma_weekly_engine.py | Isolated supplied-backtest calculation functions |
| Gamma HTTP/data | gamma_weekly_server.py | Listed expiries, lanes, observations, SQLite and endpoints |
| Original model | GammaShort_Backtest_Final.py | Supplied authoritative backtest functions |
| WhiteGamma | whitegammaApp/whitegammaApp/*.py, static/ | Portfolio UI, Greeks, synthetic/box/SPAN calculations |
| API tester | ke2_test_api.py | HTTP/Swagger client for the real KE2 feed |
| Desktop launcher | standalone/launcher.py, supervisor.py, worker.py | Per-app settings, windows and owned service lifetime |
| Native ingestion/routing | standalone/feed_runtime.py, failover.py | Bounded callback queue, freshness, per-stream source choice |
| Peer discovery | standalone/discovery.py | Compatible LAN native publishers, UDP discovery |
| Last prices | standalone/final_ltp.py, status_file.py | Genuine retained LTP and atomic status writes |
| BOD/inputs | scripts/bod_manager.py, refresh_market_inputs.ps1, standalone/inputs_refresh.py | Authoritative snapshots, fallback, retry, consistency |
| Operations | start_all.sh, stop_all.sh, logs_all.sh, scripts/service_control.py | Explicit start/stop/log viewing and control audit |
| Packaging | standalone/*.spec, build_*windows.ps1, prepare_*build.py | Runtime/resource allowlists, DLLs, builds/signing |
| Backup | scripts/create_complete_backup.py, scripts/backup_system.py | Complete private capture versus older selective backup |
| Other directories | analytics_py/, frontend/, dashboard_web/, v4/, Docker/KDB files | Alternate/legacy clients and deployments; not automatically live |

The inventory also preserves ad-hoc utilities and old .backup/.before variants.
They are history, not a recommendation to start multiple simulator entry points.
Their function lists and every regular file path remain in the inventory.

## Transport, ports and deployment identity

| Service | WSL/Linux default | Desktop default |
| --- | --- | --- |
| Legacy C++ analytics | WS 9001 / | Not implemented by raw peer publisher |
| Raw original decoder | WS 9001 /ke2-source | Native-only WS 19001 /ke2-source |
| Normalized KE2 | WS 9002 / | WS 19002 /; newer feed also WS 9002 compatibility |
| Routed raw for Gamma | Original raw above | WS 19002/ke2-source; private 19005 |
| Private routed KE2 | Not a separate Linux service | WS 127.0.0.1:19004 |
| Gamma simulator | HTTP 8000 | HTTP 18000; control 18401 |
| WhiteGamma application | Separate application | HTTP 18200; control 18201 |
| Indicative/cash-futures | HTTP 8100 | HTTP 18100 |
| API tester | HTTP 9003/docs | HTTP 19003/docs |
| Feed control | Not the Linux simulator UI | HTTP 127.0.0.1:18301 |
| Discovery | Desktop peer function | UDP 19006, group 239.255.75.69 |

Current settings and build version take precedence over this default table.
Newer desktop indicative may bind publish_host for LAN viewing; administrative
control remains local. The native-only route cannot be used as a legacy
analytics service. A live TCP listener or an accepted multicast join does not
prove prices are flowing.

## Exchange network and instrument identity

| Input | Group | UDP port | Uses |
| --- | --- | --- | --- |
| NSE F&O | 233.1.2.5 | 34330 | Decoder, SDK, indicative F&O |
| NSE CM | 233.1.2.5 | 34074 | Independent indicative/cash service |
| BSE F&O | 233.1.2.4 | 2004 | SENSEX and other supported outright F&O |
| BSE EQ | 233.1.2.3 | 2003 | Supported BSE indices |

Set the actual local feed-facing IPv4 interface. 172.16.1.9 and 172.16.9.119
in older notes belong to past deployments and must not be copied blindly.
Exchange multicast requires the provider/VLAN/routing/IGMP/firewall path.
Ordinary internet connectivity cannot replace it. On a mirrored WSL host,
Windows and WSL may contend for the same multicast UDP ports; choose the
intended receiver stack instead of killing arbitrary listeners.

NSE master: shared/GreekTokens.csv. BSE master: shared/BSEIndexTokens.csv.
NSE uses its actual numeric Token; BSE outright identity uses xx.Token.
Expiry formats normalize to ISO in KE2. Ambiguous global IDs are rejected.
Unknown/unlisted contracts are not invented. Both master files must describe
the same deployment generation across peers and consuming simulators.

## Data that clients can and cannot expect

Implemented KE2 operations: capabilities, instrument_master, subscribe,
unsubscribe, snapshot, resume, quote streaming, indices and heartbeat.
Explicit-strike subscriptions support listed long expiries without inventing
an exact-expiry future. around_future requires an observed matching future.

Actual LTP/bid/ask and separately decoded NSE OI are supplied when observed.
Supported BSE volume, quantities and actual indices are exported. Current
capabilities explicitly mark minute bars, EOD/reference-daily interfaces,
exchange/trade timestamps, lot/tick size and BSE OI unsupported. NSE volume
is not invented. Stock KE2 support is F&O, not an automatic cash-security feed.

received_ts is local observation/decode time. It is not an exchange timestamp.
A retained last LTP is a genuine old observation, not a new tick. Newer builds
persist these values with contract identity and provenance; freshness/degraded
status must be read independently. Indicative cash observations retained with
unknown original timestamp must stay explicitly unknown.

## Strategy and persistence decisions to retain

Gamma uses the supplied calculation functions through its isolated adapter,
rather than importing/running the original full backtest main routine.
Listed, unexpired NIFTY option expiries can include monthly/quarterly/long-dated
dates; do not call all of them weekly. Each selected expiry has independent
09:16, 09:17, 09:18, 09:19 and NOW lanes.

The user selected fixed-time comparison behavior: LUT/veto/floor do not gate
those entries, but the verdict is recorded. Missing exact daily references
record REFERENCE_UNAVAILABLE while full calculations run when valid quote inputs
exist. Other missing required inputs, such as the event calendar, remain
diagnostic/blocking according to existing code. NOW is never auto-submitted by
startup or backup. Cash/futures parity, DTE, sample/fill averaging, costs,
hedges, TP/SL and final PnL must be changed only as an explicit strategy task.

Per-day model/reference fingerprints protect already observed data. BOD retains
a bound version when observations, NOW requests or active/closed results exist.
Only transactionally empty pre-entry bindings can refresh. Preserve the database,
reference snapshots and model source together; changing only a CSV can make a
database incompatible. Paper simulation does not prove parity with tick-level
backtest replay or broker execution.

## Handover completion

A successful handover means another person can identify the exact build/data
version, restore and verify it, configure the new PC's actual network/share
paths, start the intended stack, observe genuine timestamped quotes, test
failover and stop only owned processes. File-copy success alone does not meet
the operational acceptance criteria in NEW_PC_MIGRATION.md.
