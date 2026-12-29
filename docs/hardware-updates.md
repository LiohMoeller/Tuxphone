# BengalOS hardware updates

Tuxphone prefers BengalOS's hardware archive for the kernel, Qualcomm firmware
and Droid-Juicer on every supported Qualcomm phone profile. Other target
packages retain the Debian Sid policy. The recipe revision is pinned for each
build; packages are selected from the signed archive, not frozen at an old
version number.

The daily Preview pipeline checks the upstream recipe revision and, when it is
unchanged, the actual arm64 archive candidates for the three kernel
metapackages and their versioned kernel dependencies, firmware and
Droid-Juicer. It compares those to the package manifest of the most recent
verified Preview. New versions, changed recipes, or missing comparison evidence
trigger the existing full signed build and test gates. A complete hardware
version manifest ships as a small Preview release asset. The recipe revision is
adopted only after successful validation; the automatic weekly OTA and separate
manual OTA promotion rules are unchanged. Device support is not enabled by
this mechanism.

Daily qualification still runs while other release work is active. Only its
automatic public Preview and tested-pin adoption are deferred if a main-targeted
open PR (including draft) was updated within three days, or a qualification,
main Preview or OTA broker run is active. Older open PRs are logged as inactive;
new activity or an active qualifying run protects them again. Missing API
proof defers publication. The check is repeated before final publication and
before a fast-forward-only pin adoption against the exact tested main SHA.
A race during upload retains only a private draft. Manual and Monday weekly
release rules and all native test gates remain unchanged.

### OnePlus 6: SSC accelerometer (experimental)

The SDM845 profile selects only the OnePlus 6 (enchilada). Use Debian's
unmodified board-aware hexagonrpcd service and wrapper. On SDM845 it selects
`/dev/fastrpc-sdsp`, `-d sdsp`, and `/var/lib/droid-juicer/sensors/`.
Droid Juicer extracts this device's own sensor files on the first boot; the
required persistent directories are `sensors/registry` and `dsp/sdsp` below
that root. The service checks those directories and the SDSP node, orders
after Droid Juicer, and retains the package's unprivileged sandbox. The udev
rule requests the daemon when the SDSP appears.

Debian iio-sensor-proxy 3.9 supports `ssc-accel` but leaves its experimental
accelerometer backend disabled by default. Only the OnePlus 6 SDSP enables
it, retaining the existing postmarketOS mount matrix; proximity, other DSPs
and other device profiles are unchanged.

The image build checks the installed package contract, not the absence of
proprietary sensor data in the immutable image. The package/root-path
regression was checked against the published preview #334 packages
hexagonrpcd 0.4.0-2, iio-sensor-proxy 3.9-1, and Droid Juicer
0.4.3+bengalos1+nb20261227.12491081. Physical sensor operation and
orientation are not established by source/package validation or QEMU.
Test those on an actual OnePlus 6 using `monitor-sensor --accel` while
rotating the handset in each orientation.

Upstream references:
- [hexagonrpc v0.4.0](https://github.com/linux-msm/hexagonrpc/tree/v0.4.0)
- [postmarketOS SDSP startup issue](https://gitlab.com/postmarketOS/pmaports/-/issues/3007)
- [postmarketOS OnePlus 6 sensor mount matrix](https://gitlab.com/postmarketOS/pmaports/-/merge_requests/4050)
