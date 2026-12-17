#!/usr/bin/python3 -I
"""Hold a logind sleep-only inhibitor for sysupdated's service lifetime."""
import os
import signal
import socket
import threading

def acquire(bus):
    obj = bus.get_object("org.freedesktop.login1", "/org/freedesktop/login1")
    # Do NOT include 'idle': Plasma maps idle inhibitors to display inhibition.
    return obj.Inhibit("sleep", "Tuxphone OTA", "System update", "block",
                       dbus_interface="org.freedesktop.login1.Manager").take()

def notify_ready(address):
    if address.startswith("@"):
        address = "\0" + address[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.connect(address)
        sock.sendall(b"READY=1")

def run(bus, address, stop):
    fd = acquire(bus)
    try:
        notify_ready(address)
        stop.wait()
    finally:
        os.close(fd)

if __name__ == "__main__":
    import dbus
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    run(dbus.SystemBus(), os.environ["NOTIFY_SOCKET"], stop)
