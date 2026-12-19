# Tuxphone CI and Flathub initialization

## Validation sequence

1. Run `python3 -m unittest discover -s mobile -p 'test_*.py' -v` and
   `python3 -m unittest discover -s ci -p 'test_*.py' -v`. The Flathub
   suite uses a fake libflatpak installation and real temporary state files;
   no downloads, root, hardware or GI installation are needed. The preflight
   additionally checks tracked Python/shell source, YAML, systemd units,
   the existing installer/release-notes regressions and signed OTA fixtures.
2. Run QEMU Preview and QEMU OTA in parallel, with the full existing UI,
   PIN, encrypted-home, keyboard, Discover, SSH and signed-OTA checks.
   Both guests deliberately have no external network. Offline Flathub
   registration and actual libflatpak/GPG key persistence are checked in
   the guest; successful/interrupted online catalog updates are simulated
   separately in preflight. Do not wait for an online result in an offline VM.
3. SDM845, SDM670 and SC7280 build alongside both VMs. All five
   jobs must pass before the public Preview. Signing, partition audits,
   SHA256, GPG and artifact checks remain mandatory. Both QEMU snapshots
   are checked before and after testing. The Monday full run can promote
   itself after the weekly checks. Other runs require a separate
   [OTA request](ota-promotion.md).

Use the signed preview workflow's **Run workflow** menu:
`full` (default), `qemu`, or one of the three development devices.
A test-only or QEMU-only main push validates both VMs but creates no
release. The exclusively device-specific check scripts select their
corresponding devices; shared or unknown source changes conservatively
require the complete release path. Documentation/website changes do not
need image builds. Legacy OnePlus and standalone QEMU workflows are
manual to avoid duplicate builds. A development validation cannot be
promoted into an OTA. Daily upstream checks do not publish OTA.

QEMU test-only jobs may reuse an artifact from a completed main push
within 24 hours, including a run where the image build succeeded and a
later VM assertion failed. The fingerprint includes every tracked build
input (Git path, file mode, blob ID), recipe pin and preview/OTA mode;
only explicitly classified tests/docs are excluded. A missing or mismatched
artifact, stale source, unavailable API or failed checksum forces a fresh
build. Full releases always build both QEMU images anew. OTA and non-OTA
images are separate because the disposable signed feed and public key
must match the OTA guest. Private keys are never uploaded or cached.

## Flathub states

- No marker, no remote: create the user remote from the pinned, verified
  build-time flatpakrepo file with GPG checks; then persist the registration
  marker. Never install a system remote.
- Registered, catalog not downloaded, primary connection not Wi-Fi:
  return 75. The unit recognizes this as successful but forces a retry in
  60 seconds. A transient Flatpak, filesystem or network error also
  returns 75. Genuine unexpected errors still use Restart=on-failure.
- Registered, enabled, verified official remote, Wi-Fi as primary:
  run the user AppStream update. Stop and reap an incomplete download
  on timeout or loss of Wi-Fi; retry later. A route may change between
  probes; this is not a firewall or guaranteed per-packet Wi-Fi policy.
- Successful catalog download: atomically persist the second marker.
  A subsequent login does not repeat the initial download. A catalog
  marker alone implies prior enrollment; recover the registration marker
  rather than recreate a deleted remote.
- Existing disabled, unverified or custom source: preserve it unchanged.
  A previously enrolled source that was removed is never recreated.
  A differently named source with the official URL is also respected.
  Never rewrite Flatpak/OSTree configuration or change a user's GPG policy.
- A private advisory file lock serializes initializer instances; Discover
  and the initializer use libflatpak/OSTree's native repository locks.
  Atomic markers survive restarts; the service and its children stop with
  the graphical session. An invalid marker or blocked directory retries.
  If **all** prior state is removed, there is no robust way to distinguish
  a deliberately removed remote from an older, never-initialized profile.
  There is also a narrow unavoidable crash window between libflatpak's
  registration transaction and recording it on disk.

`ActiveState=activating`, `SubState=auto-restart`, exit status 75 is
a pending initial catalog, not a failed unit. Exit status 0 and
`inactive/dead` after actual execution means no retry is needed. Tests
snapshot these properties together, stop the initializer before changing
remote/marker state, wait for Discover to exit, and verify retry recovery
after atomically fixing an invalid marker. Never assert successful
AppStream download in an offline VM.

## Baseline — 16 December 2026 (UTC timestamps from Actions)

Ten recent comparable image workflow runs (excluding short documentation,
manual promotion and no-op upstream runs). Durations are minutes. Phone
minutes sum the three platform jobs; runner minutes sum observed
job durations, **not** GitHub billing-weighted minutes. Cancelled
jobs have partial durations and must not serve as successful-build targets.

| Run | Result | Elapsed | QEMU preview | QEMU OTA | Phone sum | Runner sum |
|---|---|---:|---:|---:|---:|---:|
| [#218](https://github.com/LiohMoeller/Tuxphone/actions/runs/49863944636) | failure | 31.3 | 28.2 | 31.0 | 56.8 | 116.1 |
| [#217](https://github.com/LiohMoeller/Tuxphone/actions/runs/49856645711) | failure | 34.6 | 34.3 | 27.5 | 57.3 | 119.3 |
| [#216](https://github.com/LiohMoeller/Tuxphone/actions/runs/49850688717) | failure | 27.9 | 26.0 | 27.4 | 56.0 | 109.4 |
| [#214](https://github.com/LiohMoeller/Tuxphone/actions/runs/49848116395) | failure | 7.0 | 6.4 | 2.4 | 19.4 | 28.2 |
| [#212](https://github.com/LiohMoeller/Tuxphone/actions/runs/49844348586) | cancelled | 16.5 | 15.9 | 15.9 | 30.4 | 62.3 |
| [#207](https://github.com/LiohMoeller/Tuxphone/actions/runs/49810063857) | success | 95.3 | 37.3 | 82.5 | 50.2 | 182.5 |
| [#206](https://github.com/LiohMoeller/Tuxphone/actions/runs/49805044750) | failure | 22.2 | 11.0 | 14.7 | 60.9 | 86.7 |
| [#205](https://github.com/LiohMoeller/Tuxphone/actions/runs/49800603327) | failure | 24.1 | 22.8 | 23.9 | 59.0 | 105.7 |
| [#204](https://github.com/LiohMoeller/Tuxphone/actions/runs/49795739039) | failure | 25.4 | 15.8 | 24.9 | 56.9 | 97.7 |
| [#203](https://github.com/LiohMoeller/Tuxphone/actions/runs/49791249952) | failure | 25.2 | 20.6 | 24.7 | 52.9 | 98.4 |

Across completed successful image-build steps in these runs:
- Phone build/sign/audit: 16.2 min average (25 steps); verification/staging
  1.6 min average, individual artifact uploads ~0.3 min.
- QEMU preview build/audit 9.1 min average (9), OTA image pair 15.0 min (9).
- The successful run #207 used 28.1 min on preview boot/tests and 63.7 min
  on signed OTA boot/tests, with ~9.7 min publishing its flash/QEMU release.
- In #218 SDM845, builder dependency setup/clone took ~1.2 min; mkosi
  started at 17:50:53 UTC and flash compression started ~6.2 min later.
  The flash and /usr XZ streams alone took ~5.1 min each; signature
  verification was completed after compression and integrity checks.
  QEMU readiness was logged at 18:07:57 following a ~9.8 min image build.
  The subsequent VM failures wasted ~56–57 phone runner-minutes each
  in runs #216–218.

The available workflow logs combine package download, unpack, image
assembly and signing in the build step; do not infer a separate precise
duration for every sub-operation from these aggregate figures.

## Parallel work and KVM

The release job downloads the three flash images and the Preview VM
in separate directories with one artifact action. Each worker checks
its manifest before splitting. Any missing or damaged input blocks
the upload. The OTA request separately checks the four published
downloads in parallel and verifies all three feeds concurrently. The
parts of each image are still hashed in order. Only one job dispatches.

In the OTA VM build, the initial disk conversion and comparison run
alongside the second mkosi build. Both must finish before packaging.
The guest still performs setup, update, reboot and data persistence
checks in order on the same snapshot.

The default runner is `ubuntu-24.04-arm`. An operator with two isolated,
ephemeral Linux ARM64 workers can assign them the `tuxphone-arm64-kvm`
label and set repository variable `TUXPHONE_QEMU_KVM=true`. Restrict
the runner group to this trusted main workflow, with no access from
untrusted branches or PRs. The workers need Docker, the existing build
dependencies and working KVM access. Verify `accelerator=kvm` in the
boot log. Without a matching worker, opted-in jobs queue. Unset the
variable to use hosted runners for future runs.

## Optimization and measurement

* Preserve mkosi's existing in-job incremental cache for the second OTA
  image only. Use mkosi v27.1's official package-cache directory and
  `--cache-only=never` on the first/fresh build to refresh Debian Sid
  repository metadata. A cache contains downloaded packages, not signed
  OS images, signing inputs, a GPG home or an entire builder directory.
  One shared architecture/series/tool-version/day key is saved by the
  preview builder and restored by subsequent QEMU and device builders.
  The distro package manager still validates current repository metadata
  and package hashes; a cache is not a version pin.
* Native hosted ARM64 runners already exist; probe real KVM access and
  fall back to the tested TCG configuration. Report the actual
  accelerator and timings for boot, first login and signed OTA. Do not
  assume nested virtualization is provided. Keep the existing 2 vCPU /
  4 GiB guest configuration until comparative measurements justify a change.
* Compress split flash images with XZ preset 1 by default, use bounded
  multithreaded XZ, retain the OTA preset and 2 GiB asset-limit fallback.
  Keep all SHA256, sparse-image, XZ and GPG checks. Log compressed sizes
  and compression durations; do not assume that a lower preset also
  reduces upload size.
* Run `python3 ci/timing.py owner/repo RUN_ID` with authenticated gh to
  retrieve observed job and step durations. Compare a complete new release,
  a warm-cache release, a test-only run and a targeted device run against
  the baseline. Compare boot/login/OTA timing, cache exact hits and
  restored prefix hits, artifact sizes and total runner-minutes.
  Record post-change results only after the respective jobs run.
  The target is a 50% shorter average development cycle, not fewer tests.
  Each job runs its checks independently. Publication waits for them all.
