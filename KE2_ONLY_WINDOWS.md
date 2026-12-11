# KE2 Windows application

This package contains KE2Feed.exe and ke2_feed.dll. It owns the native NSE/BSE
decoder, normalized KE2 WebSocket feed, native peer stream, indicative server
and API tester. Its dashboard has Feed status, Indicative, API tester and
Settings / peers. It contains no simulator, portfolio application, model,
calendar, LUT or numerical runtime packages.

Run KE2Feed.exe on Windows x64. Python and WSL are not needed on the destination.
The DLL and native indicative worker are embedded; the separate DLL is supplied
for integrations. Existing application history and private portfolios are not
included.

Endpoints:
- Desktop and feed status: http://127.0.0.1:18301/
- Existing KE2 LAN clients: ws://FEED_PC_IP:9002/
- Additional KE2 WebSocket: ws://FEED_PC_IP:19002/
- Native peer publisher: ws://FEED_PC_IP:19001/ke2-source
- Indicative: http://127.0.0.1:18100/
- API tester: http://127.0.0.1:19003/docs

Set the actual feed-facing interface, native peers and accessible authoritative
master/bhavcopy paths in Settings / peers. The initial reference seed is dated;
the app does not download exchange masters. Automatic configured input checks
require the application to remain open. Price freshness is shown independently
for NSE F&O, BSE F&O and BSE indices. Port readiness alone is not live data.

Per-user settings and logs remain under %LOCALAPPDATA%/WhiteGammaKE2Feed.
Save and restart affects only KE2-owned workers. Stop and exit stops those
workers. It does not stop another app or the production WSL stack.

Windows Application Control can block unsigned EXEs or native dependencies.
This build does not change or disable that policy. A trusted signing and
approval process is still required on enforcing systems.

On a mirrored-WSL host, an existing WSL decoder can prevent Windows binding the
same multicast UDP ports (34330, 2003 and 2004). Stop one feed stack deliberately
before live testing the other; this package does not stop it automatically.

Build in the existing pinned Windows build environment:
  .\\standalone\\build_ke2_windows.ps1
The script prepares feed-only resources and runs standalone/KE2Feed.spec.
Output: dist/ke2-only/KE2Feed.exe
Verify: standalone/verify_ke2_build.py
Full GUI and live multicast acceptance must be performed on an approved target.

## Publisher signing

Use a publicly trusted publisher code-signing identity. A local self-signed
certificate is not a substitute for Smart App Control trust.

standalone/build_signed_ke2_windows.ps1 builds a release directory, signs each
unsigned EXE/DLL/PYD using the selected certificate, preserves existing valid
vendor signatures, and refuses files with invalid existing signatures. It verifies
every native dependency before creating the signed ZIP. Private keys stay in the
local certificate provider or hardware token.

After the trusted certificate and Windows SDK SignTool are installed, invoke
the build script with -CertificateThumbprint (the public 40-character thumbprint)
and -TimestampUrl (your provider's RFC3161 timestamp URL).

A successful build creates dist/ke2-signed/latest-signed-release.json pointing
to the signed ZIP and exact hashes. Nothing is labelled signed before verification
passes. This does not establish live feed or GUI acceptance; run those checks on
the approved target and retain the entire extracted application directory.

Signing is not available until a valid signing identity is supplied. This script
does not create a signing certificate, export a private key, install trust roots,
change Smart App Control or bypass Windows application policy.


## Local desktop window and sign-in

The KE2 control dashboard has no login or Microsoft account requirement.
If the embedded desktop browser cannot initialize, Windows opens the local
dashboard in an app-mode browser using a dedicated profile under the KE2 data
folder (browser-profile). It does not reuse the normal Edge/Chrome profile or
enable browser sync. Existing Microsoft/Windows account prompts belong to those
products and are not needed to access the local KE2 dashboard.

The default browser is no longer opened automatically on Windows after an
embedded-window failure. The interactive app window owns its feed workers. Closing that window or
choosing Stop and exit shuts down the decoder, API tester and indicative worker.
Reloading the page briefly reconnects without stopping the feed. An ordinary
status tab opened separately does not keep a closed desktop application alive.


## Window-owned lifecycle and normal LAN clients

Interactive launches wait for their own visible app page before starting workers.
Closing the embedded window or its isolated browser app window signals shutdown.
Owned workers are signalled even if input preparation is busy. Windows job
ownership remains the final cleanup when the launcher exits. The explicit
--headless option is for intentional background operation/testing.

The feed exposes the existing normalized KE2 API on port 9002 as well as 19002,
bound to publish_host (0.0.0.0 by default). Both listeners share the same
subscriptions, snapshots and source routing. Existing KE2 clients can keep port
9002. A separate legacy analytics protocol on port 9001 is not part of this
KE2-only package; do not treat a raw peer stream as that analytics protocol.

When no custom reference sources were configured, a newer bundled seed refreshes
the old bundled master snapshot at startup. Previously configured reference data
is retained. Configure authoritative daily input paths for ongoing updates.

Local acceptance records explicitly distinguish regression tests, a same-host
LAN-address connection, and testing from a separate physical client machine.
Windows Application Control may prevent runtime acceptance of unsigned builds.
