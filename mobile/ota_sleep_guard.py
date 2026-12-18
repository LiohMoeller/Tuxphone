#!/usr/bin/python3 -I
"""Hold a logind sleep inhibitor only while systemd-sysupdate has active jobs.

The guard is attached to systemd-sysupdated, not to the Tuxupdate GUI. This
covers updatectl, Tuxupdate, and every other client of the system D-Bus API.
"""
import os
import signal
import socket
import threading
import time

SYSUPDATE_SERVICE = "org.freedesktop.sysupdate1"
SYSUPDATE_PATH = "/org/freedesktop/sysupdate1"
SYSUPDATE_MANAGER = "org.freedesktop.sysupdate1.Manager"
ACTIVE_JOB_TYPES = {"acquire", "install", "update"}


def acquire(bus):
    obj = bus.get_object("org.freedesktop.login1", "/org/freedesktop/login1")
    # Do NOT include 'idle': Plasma maps idle inhibitors to display inhibition.
    return obj.Inhibit("sleep", "Tuxphone system update", "System update",
                       "block", dbus_interface="org.freedesktop.login1.Manager").take()


def jobs_active(bus):
    """Return True/False, or None when sysupdated cannot be queried safely."""
    try:
        obj = bus.get_object(SYSUPDATE_SERVICE, SYSUPDATE_PATH)
        jobs = obj.ListJobs(dbus_interface=SYSUPDATE_MANAGER)
        return any(str(job[1]) in ACTIVE_JOB_TYPES for job in jobs)
    except Exception:
        # Fail closed: an unavailable job list must not allow suspend while a
        # download may be active. The next poll retries the query.
        return None


def notify_ready(address):
    if address.startswith("@"):
        address = "\\0" + address[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.connect(address)
        sock.sendall(b"READY=1")


def run(bus, address, stop, interval=0.5):
    # Acquire before announcing readiness. sysupdated is ordered after this
    # unit, so the first ListJobs call happens only after READY=1.
    inhibitor = acquire(bus)
    try:
        notify_ready(address)
        while not stop.is_set():
            active = jobs_active(bus)
            if active is False and inhibitor is not None:
                os.close(inhibitor)
                inhibitor = None
            elif active is True and inhibitor is None:
                inhibitor = acquire(bus)
            stop.wait(interval)
    finally:
        if inhibitor is not None:
            os.close(inhibitor)


if __name__ == "__main__":
    import dbus
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    run(dbus.SystemBus(), os.environ["NOTIFY_SOCKET"], stop)
