"""Observe only storage capacity and mount state of a disposable QA guest."""
import json
import os
from pathlib import Path
import time

GIB = 1024**3
LOG = Path("/run/tuxphone-qa/large-home.jsonl")
HOME = "/home/user"
IMAGE = Path("/home/user.home")


def measure(now):
    outer = os.statvfs("/home")
    total = outer.f_blocks * outer.f_frsize
    outside = outer.f_bavail * outer.f_frsize
    mounted = os.path.ismount(HOME)
    inside = None
    inner_total = inner_bfree = None
    if mounted:
        inner = os.statvfs(HOME)
        inside = inner.f_bavail * inner.f_frsize
        inner_total = inner.f_blocks * inner.f_frsize
        inner_bfree = inner.f_bfree * inner.f_frsize
        if not os.path.ismount(HOME):
            return None  # a real logout raced this sample
    try:
        stat = IMAGE.stat()
        logical, allocated = stat.st_size, stat.st_blocks * 512
    except FileNotFoundError:
        logical = allocated = 0
    return dict(second=now, mounted=mounted, outer_total=total,
                outer_free=outside, inner_free=inside,
                outer_bfree=outer.f_bfree*outer.f_frsize,
                inner_total=inner_total, inner_bfree=inner_bfree,
                logical=logical, allocated=allocated)


def changed(old, new):
    if old is None or old["mounted"] != new["mounted"] or new["second"] - old["second"] >= 30:
        return True
    if new["mounted"] and (new["inner_free"] == 0 or new["inner_free"] >= new["logical"]):
        if old["inner_free"] != new["inner_free"]:
            return True
    for key in ("outer_free", "inner_free", "logical", "allocated",
                "outer_bfree", "inner_total", "inner_bfree"):
        a, b = old[key], new[key]
        if a != b and (a is None or b is None or abs(a - b) >= 100 * 1024**2):
            return True
    return False


def main():
    assert os.path.ismount("/home") and not os.path.ismount(HOME)
    start = time.monotonic()
    last = None
    # No resizing, writes to encrypted home, or authentication material.
    # Only sample the already mounted, verified QA filesystem.
    with LOG.open("x", encoding="utf-8") as stream:
        while True:
            sample = measure(int(time.monotonic() - start))
            if sample is not None and changed(last, sample):
                stream.write(json.dumps(sample, separators=(",", ":")) + "\n")
                stream.flush()
                assert sample["outer_total"] >= 90 * GIB, sample
                last = sample
            time.sleep(0.25)


if __name__ == "__main__":
    main()
