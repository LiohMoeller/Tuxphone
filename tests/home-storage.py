"""Native encrypted-home storage checks in a disposable phone VM only."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import dbus

phase, expected_fs, expected_mode, installed_mode = sys.argv[1:]
assert phase in ("initial", "relogin", "ota")
assert expected_fs in ("btrfs", "ext4")
assert expected_mode in ("fixed", "dynamic", "legacy")
assert installed_mode in ("fixed", "dynamic", "legacy")
assert (expected_mode == "legacy") == (expected_fs == "ext4")
home = Path("/home/user")
image = Path("/home/user.home")
evidence = Path("/var/lib/tuxphone/qa-home-storage.json")
data = home / ".qa-home-data"
pressure = home / ".qa-home-pressure"
seed = 2 * 1024**3
reserve_min = 1024**3 + 1024**2
precreate = Path("/var/lib/tuxphone/qa-home-precreate")

def output(*command):
    return subprocess.check_output(command, text=True, timeout=45).strip()

def owner(*command):
    return output("setpriv", "--reuid=user", "--regid=user", "--init-groups", *command)

def policy():
    bus = dbus.SystemBus()
    manager = dbus.Interface(bus.get_object("org.freedesktop.home1", "/org/freedesktop/home1"),
                             "org.freedesktop.home1.Manager")
    assert {str(row[0]) for row in manager.ListHomes(timeout=30)} == {"user"}
    raw, _, _ = manager.GetUserRecordByName("user", timeout=30)
    record = json.loads(str(raw))
    binding = record["binding"][Path("/etc/machine-id").read_text().strip()]
    # Never log a complete user record (it contains authentication metadata).
    return dict(storage=binding["storage"], fileSystemType=binding["fileSystemType"],
                **{key: record.get(key) for key in ("autoResizeMode", "rebalanceWeight",
                                                    "luksDiscard", "luksOfflineDiscard")})

def sample():
    assert output("findmnt", "-rnM", "/home", "-o", "FSTYPE") == "ext4"
    assert output("findmnt", "-rnM", str(home), "-o", "FSTYPE") == expected_fs
    source = output("findmnt", "--nofsroot", "-rnM", str(home), "-o", "SOURCE")
    device = Path(source).resolve().name
    mapper = Path("/sys/class/block") / device
    assert (mapper / "dm/uuid").read_text().startswith("CRYPT-LUKS2-")
    slave, = list((mapper / "slaves").iterdir())
    subprocess.run(["cryptsetup", "isLuks", "--type", "luks2", "/dev/" + slave.name],
                   check=True, timeout=45)
    p = policy()
    assert p["storage"] == "luks" and p["fileSystemType"] == expected_fs, p
    if expected_mode in ("fixed", "dynamic"):
        assert p == dict(storage="luks", fileSystemType="btrfs",
                         autoResizeMode="off" if expected_mode == "fixed" else "shrink-and-grow",
                         rebalanceWeight=0 if expected_mode == "fixed" else 100,
                         luksDiscard=False, luksOfflineDiscard=True), p
    else:
        # The exact previous provisioning code created a fixed non-rebalanced home.
        assert p["autoResizeMode"] == "off" and p["rebalanceWeight"] == 0, p
    size = image.stat()
    free = os.statvfs("/home")
    backing_free = free.f_bavail * free.f_frsize
    assert backing_free > 1024**3, backing_free
    if expected_mode == "fixed":
        before = int(precreate.read_text())
        target_reserve = max((before + 19) // 20, reserve_min)
        target = (before - target_reserve) // 4096 * 4096
        tolerance = 32 * 1024**2  # ext4 metadata/first-run writes, never capacity change
        assert target - tolerance <= size.st_size <= target, (target, size.st_size)
        assert backing_free >= target_reserve - tolerance, (target_reserve, backing_free)
        assert backing_free > 1024**3
    assert size.st_blocks * 512 >= size.st_size, (size.st_blocks, size.st_size)
    print("Home storage", phase, expected_fs, "logical bytes", size.st_size,
          "allocated bytes", size.st_blocks*512, "outer ext4 free bytes", backing_free,
          "policy", json.dumps(p, sort_keys=True), flush=True)
    return p, size.st_size

def storage_sample():
    assert os.path.ismount(home), "Encrypted home disappeared during background resize"
    outer = os.statvfs("/home")
    inner = os.statvfs(str(home))
    outside = outer.f_bavail * outer.f_frsize
    inside = inner.f_bavail * inner.f_frsize
    stat = image.stat()
    print("Home background cycle", phase, "outer_free", outside, "inner_free", inside,
          "logical_bytes", stat.st_size, "allocated_bytes", stat.st_blocks * 512, flush=True)
    return outside, inside


def wait_native_rebalance():
    # Native systemd-homed grows a shrink-and-grow home on activation, then
    # balances all home directories and the backing pool separately.
    # No explicit Rebalance() call here: exercise the real background path.
    deadline = time.monotonic() + 16 * 60
    consecutive = 0
    while True:
        outside, inside = storage_sample()
        # Require a real reserve both outside and inside, as the previous
        # qualified test required; observe it on two independent samples.
        if outside > 1024**3 and inside > 1024**3:
            consecutive += 1
            if consecutive == 2:
                print("QA_HOMED_BACKGROUND_RESERVE", phase, flush=True)
                return
        else:
            consecutive = 0
        if time.monotonic() >= deadline:
            raise AssertionError("Native rebalance did not restore stable backing reserve within 16 minutes")
        time.sleep(30)


def check_fixed_rebalance_is_inactive():
    before = image.stat().st_size
    for index in range(8):
        subprocess.run(["homectl", "rebalance"], check=True, timeout=180,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert image.stat().st_size == before, "Fixed home changed during explicit rebalance"
        outside, inside = storage_sample()
        assert outside > 1024**3 and inside > 1024**3, (outside, inside)
    print("QA_FIXED_HOMED_REBALANCE_NOOP", flush=True)


def verify_guard():
    # A private mount namespace lets us exercise the actual installed mobile
    # session entry point with the home unavailable, without unmounting or
    # modifying the logged-in user's real home. Also test the NSS fallback path.
    with tempfile.TemporaryDirectory(prefix="qa-home-guard-") as temp:
        uid = int(output("id", "-u", "user"))
        gid = int(output("id", "-g", "user"))
        os.chown(temp, uid, gid)
        for unavailable in ("/", str(home)):
            command = ["setpriv", "--reuid=user", "--regid=user", "--init-groups",
                       "env", "HOME=" + unavailable, "XDG_RUNTIME_DIR=" + temp,
                       "/usr/lib/tuxphone/session"]
            if unavailable == str(home):
                command = ["unshare", "--mount", "--propagation", "private",
                           "/bin/sh", "-ec", 'umount /home/user; exec "$@"', "guard", *command]
            result = subprocess.run(command, timeout=30)
            assert result.returncode == 1, result.returncode
            log = Path(temp) / "tuxphone-session.log"
            assert "Refusing graphical session: encrypted home unavailable" in log.read_text()
            log.unlink()
    assert os.path.ismount(home), "Private fixture changed the real mount"
    print("Native session refuses unavailable encrypted home before seeding Plasma; real mount unchanged.", flush=True)

default_fs = "btrfs" if phase == "ota" or expected_fs == "btrfs" else "ext4"
assert ("DefaultFileSystemType=" + default_fs
        in Path("/usr/lib/systemd/homed.conf.d/90-tuxphone.conf").read_text().splitlines())

if default_fs == "btrfs":
    # Confirm the actual installed provisioning code is the new policy even
    # when the existing home remains the old ext4 image after signed OTA.
    sys.path.insert(0, "/usr/lib/tuxphone")
    import account
    available = 64*1024**3
    expected_size = ((available - max((available + 19)//20, reserve_min))//4096*4096
                     if installed_mode == "fixed" else seed)
    assert account.home_storage_policy(available) == dict(
        diskSize=expected_size, storage="luks", fileSystemType="btrfs",
        autoResizeMode="off" if installed_mode == "fixed" else "shrink-and-grow",
        rebalanceWeight=0 if installed_mode == "fixed" else 100,
        luksDiscard=False, luksOfflineDiscard=True,
    )

if phase == "initial":
    if expected_fs == "btrfs":
        storage_sample()
    verify_guard()
    # Real data and allocation under the user identity. Native systemd-homed
    # owns resizing: no direct filesystem/image resize from QA.
    owner("sh", "-ec", 'umask 077; dd if=/dev/urandom of="$1" bs=1M count=32 status=none conv=fsync; fallocate -l 256M "$2"; sync',
          "data", str(data), str(pressure))
    if expected_mode == "dynamic":
        wait_native_rebalance()
    p, size = sample()
    if expected_mode == "dynamic":
        assert size > seed, "Fresh encrypted Btrfs home did not grow past its 2 GiB seed"
    assert data.stat().st_size == 32 * 1024**2 and pressure.stat().st_size == 256 * 1024**2
    digest = owner("sha256sum", str(data)).split()[0]
    evidence.write_text(json.dumps(dict(policy=p, logical_size=size, digest=digest)))
else:
    expected = json.loads(evidence.read_text())
    if expected_mode == "dynamic":
        wait_native_rebalance()
    p, size = sample()
    if expected_mode == "fixed":
        check_fixed_rebalance_is_inactive()
    assert p == expected["policy"], "Encrypted home policy was changed"
    if expected_mode != "dynamic":
        assert size == expected["logical_size"], "Fixed encrypted home was resized"
    assert data.stat().st_size == 32 * 1024**2 and pressure.stat().st_size == 256 * 1024**2
    assert owner("sha256sum", str(data)).split()[0] == expected["digest"], "Encrypted data changed"
    print("Home record policy, persistent data checksum and allocation verified:", phase, flush=True)
