#!/usr/bin/python3
"""Stage Nura SoftISP data for phone-specific mkosi profiles, then fill gaps."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys

PROFILES = {
    "sdm845": ("imx371.yaml", "imx376.yaml", "imx519.yaml"),
    "sdm670": ("imx355.yaml", "imx363.yaml"),
}
DIGESTS = {
    "imx355.yaml": "096feb578f1ba3a25a3c7feca20bf8e810e9d2a62da8cd3e898499ad11540739",
    "imx363.yaml": "0d0cf3d08412b177724c4b1a100313c38fccd6ee8f8ce171d3522ed68fd46ed6",
    "imx371.yaml": "268a927e45949c7092ab2679e9678b0732dd41c028ae968e27dfba52f248856d",
    "imx376.yaml": "268a927e45949c7092ab2679e9678b0732dd41c028ae968e27dfba52f248856d",
    "imx519.yaml": "268a927e45949c7092ab2679e9678b0732dd41c028ae968e27dfba52f248856d",
}
STAGING = Path("usr/lib/tuxphone/softisp-profiles")
DESTINATION = Path("usr/share/libcamera/ipa/softisp")
HOOK = Path("mkosi.postinst.d/098-tuxphone-softisp.chroot")


def checked_bytes(path):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != DIGESTS[path.name]:
        raise ValueError(f"Unexpected Nura SoftISP profile bytes: {path.name}")
    return data


def stage(target, profile):
    if target in ("qemu", "sc7280"):
        return
    names = PROFILES[target]
    source = Path(__file__).resolve().with_name("softisp")
    data = {name: checked_bytes(source / name) for name in names}
    staging = profile / "mkosi.extra" / STAGING
    staging.mkdir(parents=True)
    for name, payload in data.items():
        (staging / name).write_bytes(payload)
    hook = profile / HOOK
    hook.parent.mkdir(parents=True, exist_ok=True)
    # A new upstream hook at the same pathname is a build error, not an override.
    with hook.open("xb") as f:
        f.write(Path(__file__).read_bytes())
        os.fchmod(f.fileno(), 0o755)


def install_profiles(root):
    staging = root / STAGING
    destination = root / DESTINATION
    names = {path.name for path in staging.iterdir()}
    if names not in [set(files) for files in PROFILES.values()]:
        raise ValueError(f"Unexpected staged SoftISP profile set: {sorted(names)}")
    data = {name: checked_bytes(staging / name) for name in sorted(names)}
    # The Debian package owns this directory and generic fallback. Never change it.
    if not (destination / "uncalibrated.yaml").is_file():
        raise ValueError("Packaged libcamera SoftISP fallback missing")
    for name, payload in data.items():
        path = destination / name
        if path.exists() or path.is_symlink():
            print(f"SoftISP: retain existing {name}")
            continue
        # Exclusive creation also protects a future package-supplied file.
        with path.open("xb") as f:
            f.write(payload)
            os.fchmod(f.fileno(), 0o644)
        if path.read_bytes() != payload:
            raise RuntimeError(f"SoftISP install verification failed: {name}")
        print(f"SoftISP: installed Nura {name}")
    shutil.rmtree(staging)


def main():
    # mkosi 27.1 runs postinstall hooks as /work/postinst final.
    # The temporary executable name does not retain the .chroot suffix.
    if sys.argv[1:] == ["final"]:
        # Run after package installation, before the resulting /usr is signed.
        status = subprocess.check_output(
            ["dpkg-query", "-W", "-f=${db:Status-Status}", "libcamera-ipa"],
            text=True,
        )
        if status != "installed":
            raise RuntimeError("Debian libcamera-ipa not installed")
        install_profiles(Path("/"))
    elif len(sys.argv) == 4 and sys.argv[1] == "stage":
        stage(sys.argv[2], Path(sys.argv[3]))
    else:
        raise SystemExit("Usage: softisp.py stage TARGET MKOSI_DEVICE_PROFILE")


if __name__ == "__main__":
    main()
