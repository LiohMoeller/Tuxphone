#!/usr/bin/python3 -I
"""Bounded logind sleep inhibitor for systemd-sysupdate jobs.

The guard is attached to systemd-sysupdated, so it covers updatectl,
Tuxupdate and every other client of the system D-Bus API.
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
QUERY_FAILURE_GRACE_SECONDS = 60.0


def acquire(bus):
    obj = bus.get_object("org.freedesktop.login1", "/org/freedesktop/login1")
    # Do NOT include 'idle': Plasma maps idle inhibitors to display inhibition.
    return obj.Inhibit("sleep", "Tuxphone system update", "System update",
                       "block", dbus_interface="org.freedesktop.login1.Manager").take()


def jobs_active(bus):
    """Return True/False, or None when sysupdated cannot be queried."""
    try:
        obj = bus.get_object(SYSUPDATE_SERVICE, SYSUPDATE_PATH)
        jobs = obj.ListJobs(dbus_interface=SYSUPDATE_MANAGER)
        return any(str(job[1]) in ACTIVE_JOB_TYPES for job in jobs)
    except Exception:
        return None


def notify_ready(address):
    if address.startswith("@"):
        address = "\\0" + address[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.connect(address)
        sock.sendall(b"READY=1")


def run(bus, address, stop, interval=0.5, failure_grace=QUERY_FAILURE_GRACE_SECONDS,
        clock=time.monotonic):
    # Acquire before announcing readiness so sysupdated cannot start before
    # the guard is running. A failed status query is tolerated only briefly.
    inhibitor = acquire(bus)
    last_success = clock()
    try:
        notify_ready(address)
        while not stop.is_set():
            active = jobs_active(bus)
            now = clock()
            if active is None:
                # Retry every poll, but never keep suspend blocked forever if
                # D-Bus/sysupdated remains unavailable.
                if inhibitor is not None and now - last_success >= failure_grace:
                    os.close(inhibitor)
                    inhibitor = None
            else:
                last_success = now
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
