import os
import socket
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import ota_sleep_guard

class TestOtaSleepGuard(unittest.TestCase):
    def test_sleep_only_and_ready_before_daemon_start(self):
        read, write = os.pipe()
        bus = Mock()
        obj = bus.get_object.return_value
        obj.Inhibit.return_value.take.return_value = write
        stop = threading.Event()
        ready = threading.Event()
        with patch.object(ota_sleep_guard, "notify_ready", side_effect=lambda _: ready.set()) as notify:
            worker = threading.Thread(target=ota_sleep_guard.run, args=(bus, "mock", stop))
            worker.start()
            try:
                self.assertTrue(ready.wait(3))
                notify.assert_called_once_with("mock")
                obj.Inhibit.assert_called_once_with("sleep", "Tuxphone OTA", "System update", "block",
                     dbus_interface="org.freedesktop.login1.Manager")
                os.set_blocking(read, False)
                with self.assertRaises(BlockingIOError):
                    os.read(read, 1)
            finally:
                stop.set()
                worker.join(3)
                try:
                    self.assertFalse(worker.is_alive())
                    self.assertEqual(os.read(read, 1), b"")
                finally:
                    os.close(read)

    def test_real_notify_socket(self):
        try:
            probe = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        except PermissionError:
            self.skipTest("Unix datagram sockets forbidden by execution sandbox")
        probe.close()
        read, write = os.pipe()
        bus = Mock()
        obj = bus.get_object.return_value
        obj.Inhibit.return_value.take.return_value = write
        stop = threading.Event()
        with tempfile.TemporaryDirectory() as directory:
            address = directory + "/notify"
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as receiver:
                receiver.bind(address)
                receiver.settimeout(3)
                worker = threading.Thread(target=ota_sleep_guard.run, args=(bus, address, stop))
                worker.start()
                try:
                    self.assertEqual(receiver.recv(256), b"READY=1")
                    obj.Inhibit.assert_called_once_with("sleep", "Tuxphone OTA", "System update", "block",
                         dbus_interface="org.freedesktop.login1.Manager")
                    os.set_blocking(read, False)
                    with self.assertRaises(BlockingIOError):
                        os.read(read, 1)
                finally:
                    stop.set()
                    worker.join(3)
                    try:
                        self.assertFalse(worker.is_alive())
                        self.assertEqual(os.read(read, 1), b"")
                    finally:
                        os.close(read)

if __name__ == "__main__":
    unittest.main()
