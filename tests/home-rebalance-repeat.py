"""Focused repeated native homed rebalances, only in a disposable reused QA VM."""
import json
import os
from pathlib import Path
import re
import subprocess
import time

GIB = 1024**3
IMAGE = Path("/home/user.home")
HOME = "/home/user"
ALLOWED = re.compile(
    r"^(?:Disk space usage by all home directories to rebalance: .* — available disk space: .*|"
    r"Rebalancing home directory '[^']+' .*|Rebalancing complete\.|"
    r"Ready to resize (?:image|partition|file system) from .*|"
    r"Resizing completed\.)$"
)


def snapshot():
    outer, inner = os.statvfs("/home"), os.statvfs(HOME)
    st = IMAGE.stat()
    assert os.path.ismount(HOME) and os.path.ismount("/home")
    return dict(monotonic_us=time.monotonic_ns()//1000,
                outer=[outer.f_frsize, outer.f_blocks, outer.f_bfree, outer.f_bavail],
                inner=[inner.f_frsize, inner.f_blocks, inner.f_bfree, inner.f_bavail],
                image=[st.st_size, st.st_blocks*512])


def free(values):
    return values[0]*values[3]


def journal(since):
    # Query only numeric capacity/resize messages; never return identity or credential log data.
    result = subprocess.run(
        ["journalctl", "-b", "-u", "systemd-homed", "-o", "json", "--no-pager",
         "--grep=Disk space usage by all home directories to rebalance|Rebalancing home directory|Rebalancing complete|Ready to resize|Resizing completed"],
        check=True, capture_output=True, text=True, timeout=30)
    records = []
    for line in result.stdout.splitlines():
        entry = json.loads(line)
        message = entry.get("MESSAGE", "")
        ts = int(entry.get("__MONOTONIC_TIMESTAMP", 0))
        if ts >= since and isinstance(message, str) and ALLOWED.fullmatch(message):
            records.append((ts, message))
    return records


def validate_sample(sample):
    assert sample["outer"][0]*sample["outer"][1] >= 90*GIB
    assert free(sample["inner"]) >= GIB, "Encrypted home lost its usable reserve"
    assert free(sample["outer"]) >= GIB, "Backing reserve exhausted after completed native rebalance"


def main():
    assert os.geteuid() == 0
    assert subprocess.check_output(["findmnt","-n","-M","/home","-o","FSTYPE"], text=True).strip() == "ext4"
    assert subprocess.check_output(["findmnt","-n","-M",HOME,"-o","FSTYPE"], text=True).strip() == "btrfs"
    version = subprocess.check_output(["homectl", "--version"], text=True).splitlines()[0]
    print("QA_REBALANCE_RUNTIME", version, os.uname().release, flush=True)
    old_level = subprocess.check_output(
        ["systemctl","service-log-level","systemd-homed"], text=True).strip()
    assert old_level in {"emerg","alert","crit","err","warning","notice","info","debug"}
    start = time.monotonic_ns()//1000
    subprocess.run(["systemctl","service-log-level","systemd-homed","debug"], check=True)
    try:
        before = snapshot()
        print("QA_REBALANCE_INITIAL", json.dumps(before), flush=True)
        validate_sample(before)
        for n in range(1, 9):
            begin = time.monotonic_ns()//1000
            print("QA_REBALANCE_BEFORE", n, json.dumps(snapshot()), flush=True)
            subprocess.run(["homectl","rebalance"], check=True, timeout=180,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            after = snapshot()
            print("QA_REBALANCE_AFTER", n, json.dumps(after), flush=True)
            events = journal(begin)
            assert any(message == "Rebalancing complete." for _, message in events), "No native completion"
            assert any(message.startswith("Disk space usage by all") for _, message in events), "No real manager calculation"
            validate_sample(after)
            time.sleep(15)
        # No manual operation during this phase. Observe an actual automatic
        # native timer cycle after the forced requests have all completed.
        idle_since = time.monotonic_ns()//1000
        deadline = time.monotonic()+16*60
        while time.monotonic() < deadline:
            time.sleep(15)
            events = journal(idle_since)
            if any(message == "Rebalancing complete." for _, message in events):
                assert any(message.startswith("Disk space usage by all") for _, message in events)
                after = snapshot()
                print("QA_REBALANCE_AUTOMATIC_AFTER", json.dumps(after), flush=True)
                validate_sample(after)
                break
        else:
            raise AssertionError("No native automatic rebalance in 16 minutes")
        print("QA_REBALANCE_REPEAT_COMPLETE", flush=True)
    finally:
        subprocess.run(["systemctl","service-log-level","systemd-homed",old_level], check=True)
        for ts,message in journal(start):
            print("QA_REBALANCE_MANAGER", ts, message, flush=True)


if __name__ == "__main__":
    main()
