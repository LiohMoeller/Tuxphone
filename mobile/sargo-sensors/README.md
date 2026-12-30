# Pixel 3a (Sargo) motion sensors

This overlay uses the already installed Debian iio-sensor-proxy, libssc2 and
hexagonrpcd. It contains no firmware, daemon fork or new package dependency.
The original unmodified Android sensor registry and firmware are extracted
from the device by Droid Juicer (google,sargo.toml). The daemon is activated
only on Sargo when the secure ADSP node and persistent firmware/registry exist.

The mount matrix is the historic stock-firmware matrix from [postmarketOS
MR 5329](https://gitlab.com/postmarketOS/pmaports/-/merge_requests/5329/diffs).
[MR 7788](https://gitlab.com/postmarketOS/pmaports/-/merge_requests/7788/diffs)
moved the equivalent orientation adjustment into a modified proprietary
registry, which Tuxphone does not ship or generate. The rule is limited to
the secure ADSP sensor node, following the CDSP misbinding fix in
[MR 7681](https://gitlab.com/postmarketOS/pmaports/-/merge_requests/7681/diffs).

Debian's own hexagonrpcd suspend/resume units cite the Sargo suspend
workaround. Their original commands and sandbox are retained, with explicit
ordering against actual systemd sleep, a bounded native state check and a
volatile marker so an inactive daemon is not started on wake. The /usr
drop-ins and udev activation also work without re-running /etc presets on OTA.

Physical rotation in each orientation and actual suspend/resume on a
Pixel 3a remain required; packaging verification is not a hardware test.
