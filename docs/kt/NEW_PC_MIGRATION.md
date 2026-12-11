# Move or recover the system on another PC

Baseline: 11 December 2026. Read README.md in this directory first.
A full private restore and a clean public-source installation are different
operations. Choose the one matching the use case.

## 1. Choose the use case

| Need | Required copy | Additional setup |
| --- | --- | --- |
| Run KE2 on another feed-producing Windows PC | Complete selected Windows build directory/ZIP | Authorized exchange network, actual interface, current masters, peers, trusted execution |
| Run WhiteGamma and GammaSimulator on a consumer PC | Separate matching application packages | Reachable KE2 URLs, matching Gamma masters/references, selected private user data |
| Move the existing WSL/Linux system and its history | Complete private archive + host/runtime metadata | Linux dependencies, recreated venvs, native build, path remapping, BOD installation |
| Give another developer source and interfaces | Public GitHub snapshot and KT | Their own authorized data/settings and build dependencies |
| Disaster recovery retaining everything | Private archive + manifests + SQLite snapshots embedded in archive | Verify content first; restore into an empty offline directory; re-enable operation deliberately |
| Clean simulator with no inherited positions/history | Public build/source plus authorized fresh inputs | New per-user data directory/database; do not import the old database |

The full private backup contains historical state and private configuration.
Keep it in the authorized Hritik destination. Do not upload it to the public
repository. Developer-facing source/build archives are separate and named as such.

## 2. What the full backup preserves

The private snapshot captures regular files from the workspace: current source,
old source backups, all existing builds, DLL/.so files, masters, model references,
LUTs/calendars, data, logs, captured environments and previous backup files.
SQLite files use the SQLite backup API and integrity checks; paired WAL/SHM files
are represented by the consistent database snapshot rather than blindly copied.

Relevant Windows per-user application data and the existing Windows build Python,
if accessible, are additional private runtime roots. Browser caches/profiles and
machine credential directories are explicitly excluded; they are not portable
login/session state. Symbolic links are recorded separately so restoring an
untrusted absolute path cannot silently write outside the new restore root.

Git history is represented by verified Git bundles. Uncommitted source files
are represented by the file snapshot. /opt/uWebSockets sources and selected
host/service metadata are recorded where available. This is not a Windows/WSL
disk image: drivers, licenses, accounts, registry settings, scheduled tasks,
system services, private signing keys and share authentication need deliberate
installation/configuration on the new host.

FULL_MANIFEST.json and SOURCE_INVENTORY.jsonl are authoritative for what was
saved. Any skipped, changing, inaccessible or excluded item must be reviewed.
Do not infer completeness solely from an archive's filename or a script exit.

## 3. Verify before restoring

Copy the timestamped backup folder from:
  \\172.16.1.85\Shared\Hritik\<new NSE-KE2 backup folder>

Prefer copying the archive to local storage before extraction. On Linux/WSL:

~~~bash
cd /path/to/copied/backup
sha256sum -c SHA256SUMS.txt
python3 VERIFY_RESTORE.py verify --backup .
~~~

The verification helper checks member path safety, every saved regular-file
hash and the full manifest. Verification reads the entire archive; allow time
for the large snapshot. A database quick_check receipt is also recorded during
capture. Network-copy receipt hashes must match local artifact hashes.

Restore into a NEW empty destination:

~~~bash
python3 VERIFY_RESTORE.py restore --backup . --destination /home/NEW_USER/recovery/nse-ke2
~~~

The helper refuses a nonempty destination, does not activate services, does not
restore unsafe symlinks and verifies restored file hashes. The project is under
the resulting project/ directory. Other runtime roots are under runtime/.
Links are documented in the manifest; recreate virtual environments rather than
blindly activating old absolute links.

If the helper is unavailable, inspect members first with tar -tzf, extract only
into an empty directory, and verify each manifest hash. Never extract as an
administrator/root into the filesystem root or over a running application.

The archive is a per-file capture, not an atomic whole-machine transaction.
SQLite databases are individually consistent; cross-service transactional
consistency is not asserted. Captured live logs are bounded prefixes and are
labelled as such. For strict coordinated application recovery, schedule an
authorized cold capture with all relevant writers stopped.

## 4. Windows feed-producing PC

1. Use the artifact catalog to select one concrete KE2 build. Compare the ZIP
   and EXE SHA-256 with the matching receipt; similarly named archives can differ.
   Existing packages are preserved as found, not rebuilt by the backup task.
2. If the build is a release directory/ZIP with _internal, copy/extract the
   **entire directory**. Copying only its EXE will not supply its DLL/PYD/resources.
   Earlier one-file builds have different packaging; consult their README.
3. Verify publisher signatures under the destination's existing application policy.
   If Smart App Control/Application Control rejects a binary, use the approved
   publisher signing/release procedure. Do not disable policy or install a
   self-signed trust root as a workaround.
4. Prepare a new writable per-user data directory. Default:
   %LOCALAPPDATA%/WhiteGammaKE2Feed. For exact state recovery, close the app and
   restore only that app's captured runtime folder to the new user's location.
   For a clean start, leave it empty and configure authoritative input paths.
5. Set the actual feed-facing IPv4 interface and publish_host. Test the provider's
   multicast delivery, including NSE F&O, BSE F&O and BSE indices. NSE CM for
   indicative/cash is independent.
6. Configure input_sources for current master/bhavcopy locations. The current
   code supports default feed sources on the internal Shared server, but a new
   account must have share access. No credentials are embedded in the backup.
7. Configure or verify native peers. Auto-discovery uses local UDP 19006 and
   239.255.75.69; it requires matching metadata and is not cross-subnet routing.
   Explicit peers use ws://OTHER_PC:19001/ke2-source. Never use a routed source
   as a native failover peer.
8. Check TCP 9002 compatibility / 19002 publication and any intended LAN-facing
   indicative HTTP 18100. The feed control HTTP 18301 remains local.
9. Launch the visible application and confirm owned-worker lifecycle. Closing
   the window should stop only its workers. Headless mode is intentional
   background operation, not the default daily desktop behavior.
10. Complete the acceptance matrix below before switching clients.

A Microsoft account/login is not required by the KE2 local dashboard. A browser
or Windows sign-in prompt belongs to that product/profile, not market feed
authentication. Newer builds use a dedicated app-mode browser profile if the
embedded window cannot initialize.

The previous PC's Node ID, IP addresses, drive letters, task account and share
permissions must be reviewed. Preserve only the intended instance identity;
do not clone the same node_id to multiple concurrently publishing PCs.

## 5. Consumer PCs: WhiteGamma and GammaSimulator

WhiteGamma.exe and GammaSimulator.exe are independent. Their default folders:
- WhiteGamma: %LOCALAPPDATA%/WhiteGammaDesktop
- GammaSimulator: %LOCALAPPDATA%/GammaSimulator

Run KE2 separately on the chosen producing PC. Configure WhiteGamma's feed_url
to ws://FEED_PC:19002/ (or the intentionally supported compatibility endpoint).
Configure GammaSimulator's source_url independently to
ws://FEED_PC:19002/ke2-source. Saving one app's settings does not configure the
other app. Use matching authoritative masters for the simulator's source
identity validation.

Application defaults are HTTP 18200 / control 18201 and simulator HTTP 18000 /
control 18401. Closing WhiteGamma must leave the simulator and feed running;
closing GammaSimulator must leave feed and WhiteGamma running.

For historical simulator recovery, keep the database, model file, reference
snapshots, event calendar and LUT generation together. Do not point two
instances at one live SQLite database on an SMB share. Copy recovery data to
a local directory first. Use a separate data directory for a clean replay or
model generation rather than rewriting an observed day's binding.

For WhiteGamma portfolio recovery, review the captured config.json, marks/UI
state and each authorized trade/previous-position path. Old network drive
letters and user names often need remapping. Re-downloaded SPAN files and dated
bhavcopy inputs are not substitutes for missing portfolio transactions.

## 6. WSL/Linux restoration

Select a stable project path; the old path was:
  /home/administrator/projects/nse-fo-low-latency-decoder

Restored venvs and build caches are forensic copies. Recreate them on a different
OS/Python/username and compile in a fresh build directory. Preserve old binaries
for rollback.

Prerequisite build dependencies follow current CMake:
C++20 compiler, CMake, make, OpenSSL, zlib, LZO2, hiredis, ZeroMQ and
uWebSockets/uSockets. DISABLE_KDB is defined; linkage to a library does not mean
a Redis/KDB service must run for the direct multicast path. Recreate
/opt/uWebSockets from the captured native source or the recorded exact commit,
including uSockets and its static library, before configuring.

Example Ubuntu package names (review availability on the selected release):
~~~bash
sudo apt-get update
sudo apt-get install build-essential cmake pkg-config python3-venv python3-pip libssl-dev zlib1g-dev liblzo2-dev libhiredis-dev libzmq3-dev
python3 -m venv venv-new
./venv-new/bin/python -m pip install -r requirements-ke2.txt -r requirements-gamma.txt
python3 -m venv .venv-ke2-api-new
./.venv-ke2-api-new/bin/python -m pip install -r requirements-ke2-api.txt
cmake -S . -B build-restored -DCMAKE_BUILD_TYPE=Release
cmake --build build-restored --target nse_decoder test_bse_feed feed_transport_fixture -j2
ctest --test-dir build-restored --output-on-failure
~~~

Do not copy a CMakeCache.txt from the old PC into this build. Adapt service
paths to the newly created environments before installing/startup; the existing
control scripts expect their documented venv/ and .venv-ke2-api/ paths.

The indicative native server is its own target/source and needs its existing
data files. The native SDK is built from sdk/CMakeLists.txt; Windows cross-build
helpers are in scripts/build_feed_sdk.py and sdk/cmake. Native .so files are
architecture/glibc dependent. A Windows DLL cannot be loaded as a Linux .so.

Review absolute paths in data/bod/config.json, installed.json, active.json,
frozen snapshots, generated run configurations, app settings, systemd user
units and Windows task arguments. Keep old receipt metadata immutable as
historical evidence; create a new validated operational snapshot for the new
path instead of editing archived receipts to pretend they were produced there.

The service is a **systemd user service**. Use systemctl --user, not an
unrelated system-level unit. The installer scripts create/refresh files and
can start the stack. Run them only when the new PC is ready to operate:
~~~bash
./venv/bin/python scripts/install_bod.py
~~~
Windows task registration needs the actual WSL distro, Linux user and new project
path. See scripts/install_bod_task.ps1. It registers the 08:45 IST daily/login
task and five-minute retries. Account login, WSL availability, share reachability
and machine power state are operational requirements. Registration and service
start are not passive read-only checks.

## 7. Acceptance before client cutover

| Check | Passing evidence |
| --- | --- |
| Backup integrity | Local and share hashes agree; all archive members verify |
| Exact artifact | Recorded ZIP/EXE/DLL hash and README match the selected build |
| Fresh inputs | Current authoritative master pair; required listed expiries; dated bhavcopy/references identified |
| Native network | Genuine packets and decoded observations per required exchange; counter errors explained |
| Real quotes | Actual NIFTY, SENSEX and stock F&O rows with timestamps; no invented sample prices |
| Cash/indicative | Independent CM stream updates and original/unknown timestamp semantics respected |
| Local/peer failover | Local source first; one real outage switches to a matching healthy peer; stable local recovery returns |
| All sources lost | Honest degraded/stale state; retained LTP stays labelled old |
| Contract rollover | New source files activate consistently; no token-to-wrong-contract mapping |
| Three-app lifecycle | Closing one app leaves other app/service groups alive; no orphaned workers |
| Simulator recovery | Correct exact model/reference fingerprint, expected lanes/history, no automatic NOW request |
| Separate PC LAN | Check from the actual other PC, not just this PC's own LAN IP |
| Reboot/startup | Intended task/desktop startup only, no duplicate WSL/Windows decoder |
| Rollback | Old instance/data retained and documented way to reconnect clients |

This backup does not perform exchange trading-session or broker execution
acceptance. Record the new PC's acceptance results with date, build SHA,
source/input versions and actual scope.

## 8. Cutover and rollback

Keep the old PC and data intact until the new one passes. Stop the new test
instance's workers before changing port ownership. Move client URLs only
after genuine data checks. Do not run duplicate order/execution consumers;
this project's feed itself does not place orders.

If validation fails, stop only the new instance, restore the prior client URL
and retain failed logs/settings for diagnosis. Do not overwrite the only
recovery database, delete a bound reference generation or kill unknown port
owners as a rollback shortcut.
