# Backup content and recovery contract

Snapshot request: 11 December 2026, Asia/Kolkata.

## Two destinations, two scopes

The user explicitly selected:
1. Public GitHub: source, clean templates, KT documentation and existing
   distributable builds.
2. Shared/Hritik: complete private snapshot, database history, configuration,
   logs, environments, old backups and selected Windows runtime state.

The public copy cannot restore private simulator/portfolio history by itself.
The private archive is not a new deployment and does not refresh market data.

The backup package contains these logical layers:

| File/folder | Meaning |
| --- | --- |
| PRIVATE_COMPLETE.tar.gz | Complete regular-file project snapshot plus captured external runtime roots |
| FULL_MANIFEST.json | Archive hash/size, capture count, SQLite checks, roots and exclusions |
| SOURCE_INVENTORY.jsonl | Exact archive file path, byte count, SHA-256, mode, original timestamp and capture mode |
| ROOTS_AND_EXCLUSIONS.json | Explicit roots, directory exclusions and symbolic-link records |
| original-git-history.bundle | Verified original repository's reachable history/refs |
| ORIGINAL_GIT_LFS_OBJECTS.tar.gz | Hash-verified locally available original Git LFS objects |
| metadata/ | Private host/dependency/service evidence; never copied into public GitHub |
| VERIFY_RESTORE.py | Non-starting verifier and safe empty-directory restore helper |
| KT/ | Human-readable handover and migration instructions |
| public-export/ | Public source/build archives, build catalog and checksums |
| TASK_SUPPLEMENT.tar.gz | Final documentation/tools written during the backup task, if present |
| GITHUB_*RECEIPT*.json | Actual published commit/release/assets and verification evidence |
| SHARE_*RECEIPT*.json | Actual network-copy destination and independently verified hashes |
| SHA256SUMS.txt | Final artifact hashes; use the finalized package copy |
| VERIFIED.json | Completed local member verification, not a live-feed certificate |

A failed attempt retains INCOMPLETE/FAILED metadata. Do not restore it as the
completed backup merely because an archive file exists. Use the final receipts
and verified folder named in the task result.

## What 'complete' means

All regular project files at the capture boundary are included, including
historical .backup files, existing archived backups, build outputs, dependency
environments and logs. The new backup output container is excluded from itself.
Git metadata is represented by a bundle and separately captured Git LFS cache.
Credential-management directories and nonportable browser/profile caches are
not automatically transferred as functioning sessions or trust identities.
Symbolic links are recorded instead of blindly activated. The running Windows
application's instance.lock is explicitly recorded/excluded: a live process lock
is not recoverable application data and cannot be copied while held.

SQLite backup API copies include committed WAL contents in a consistent main
database. Paired WAL/SHM files are not copied over that main snapshot during
recovery. Unpaired sidecars, if present, remain forensic regular files.

Files in an operating filesystem can change. Each captured regular file is
hashed; changed-in-place non-log data fails capture rather than silently
claiming an inconsistent copy. Logs may be fixed-length prefixes. Atomic
replacement can preserve an earlier complete version. No global cross-service
transaction is claimed. This is not a VHD/whole-machine image.

Temporary filesystem read failures receive bounded, offset-safe retries.
Persistent read/integrity failures must remain explicit and prevent a full
success statement. No source file or service is altered to manufacture a pass.

## Source versus build consistency

The public source archive is the current inspected source baseline. Existing
builds are backed up **as found**, not rebuilt from that source by this task.
A code hash/build receipt match must be established before asserting that a
particular binary implements every current source change.

BUILD_CATALOG.json lists every selected distributable path, exact hash, size,
modified time and whether screening allowed public export. A historical filename
does not make it the latest verified package. Some packages include an entire
release directory and must remain intact.

The current project contains multiple generations: all-in-one desktop, separate
app/simulator/feed, dedicated KE2-only, auto-LAN, status/browser/lifecycle and
retained cash/futures LTP changes. This snapshot keeps the generations rather
than replacing them or treating old passing tests as new certification.

Public source screening excludes runtime folders and recognizable credentials.
Any non-exported source/package is recorded by path/reason; its private source
copy remains in the Hritik snapshot. A dummy localhost user/password URL used
only to test URL rejection is distinguished from real credentials.

## Verify and restore on a new host

Use a new empty directory and local storage. For the full POSIX project snapshot,
use Linux/WSL so original Linux filenames and permissions remain meaningful.
If WSL is not installed, an authorized Windows administrator can install it with
wsl --install -d Ubuntu; complete any reboot/account setup before restoration.
Native Windows app consumers do not need WSL merely to run their frozen app.

Install python3 and pigz in the recovery Linux environment before using the helper.
Allow at least the archive size plus manifest logical_bytes for staging/restore,
and extra space for rebuilding/testing. Approximately 100 GB free is a sensible
initial allowance for this captured dataset; use the actual manifest sizes.

Run the checks and restore commands from NEW_PC_MIGRATION.md. Restoring files
does not register scheduled tasks, start multicast, import signing keys or change
browser trust. Keep the first restore offline until all paths/settings are reviewed.

Git history recovery is optional and separate from restoring current files:
- The file snapshot includes uncommitted work that an old Git HEAD may not have.
- Clone the bundle into a separate temporary history directory.
- If the restored project has no .git, copy only that recovered Git metadata into
  it, preserving the already restored working files.
- Restore the captured git-lfs/objects tree into the recovered .git/lfs/objects.
- Check Git/LFS status without checking out an old revision over current files.
- Set up new authorized SSH/Git credentials separately; management keys and
  hardware-backed publisher identities are not portable file dependencies.

The original Git origin and the public system-backup repository are different.
Verify the intended remote before any future push. Never force-push merely to
make a restored directory look clean.

## Restore drill expectations

The task's small restore test verifies SQLite WAL recovery, corruption rejection,
safe path handling, hash preservation and refusal to overwrite existing data.
The complete capture subsequently verifies every archived regular-file hash.
The network copy is independently hashed after transfer.

A full expanded 50-GB-class restore or a live-market test on a second physical
PC is a separate acceptance activity. Do not claim it was performed solely
because the archive verifier passed. Track the first new-PC drill in the KT.
