import os
import socket
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import ota_sleep_guard


class TestOtaSleepGuard(unittest.TestCase):
    def test_queries_sysupdated_jobs(self):
        bus = Mock()
        obj = bus.get_object.return_value
        obj.ListJobs.return_value = [(1, "acquire", 50, "/job/1")]
        self.assertTrue(ota_sleep_guard.jobs_active(bus))
        obj.ListJobs.return_value = [(1, "install", 10, "/job/1")]
        self.assertTrue(ota_sleep_guard.jobs_active(bus))
        obj.ListJobs.return_value = []
        self.assertFalse(ota_sleep_guard.jobs_active(bus))

    def test_query_failure_fails_closed(self):
        bus = Mock()
        bus.get_object.side_effect = RuntimeError("sysupdated not ready")
        self.assertIsNone(ota_sleep_guard.jobs_active(bus))

    def test_sleep_only_and_ready_before_polling(self):
        read, write = os.pipe()
        bus = Mock()
        login = bus.get_object.return_value
        login.Inhibit.return_value.take.return_value = write
        stop = threading.Event()
        ready = threading.Event()
        with patch.object(ota_sleep_guard, "notify_ready", side_effect=lambda _: ready.set()), \
             patch.object(ota_sleep_guard, "jobs_active", return_value=False) as query:
            worker = threading.Thread(target=ota_sleep_guard.run, args=(bus, "mock", stop, 0.01))
            worker.start()
            try:
                self.assertTrue(ready.wait(3))
                query.assert_called()
                login.Inhibit.assert_called_once_with("sleep", "Tuxphone system update",
                    "System update", "block", dbus_interface="org.freedesktop.login1.Manager")
                os.set_blocking(read, False)
                self.assertEqual(os.read(read, 1), b"")
            finally:
                stop.set()
                worker.join(3)
                self.assertFalse(worker.is_alive())
                os.close(read)

    def test_real_notify_socket(self):
        try:
            probe = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        except PermissionError:
            self.skipTest("Unix datagram sockets forbidden by execution sandbox")
        probe.close()
        read, write = os.pipe()
        bus = Mock()
        login = bus.get_object.return_value
        login.Inhibit.return_value.take.return_value = write
        stop = threading.Event()
        with tempfile.TemporaryDirectory() as directory:
            address = directory + "/notify"
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as receiver:
                receiver.bind(address)
                receiver.settimeout(3)
                with patch.object(ota_sleep_guard, "jobs_active", return_value=False):
                    worker = threading.Thread(target=ota_sleep_guard.run, args=(bus, address, stop, 0.01))
                    worker.start()
                    try:
                        self.assertEqual(receiver.recv(256), b"READY=1")
                    finally:
                        stop.set()
                        worker.join(3)
                        self.assertFalse(worker.is_alive())
                        os.close(read)


if __name__ == "__main__":
    unittest.main()
