"""Exercise the guest DPMS probe against a minimal Wayland protocol fixture."""
import os
from pathlib import Path
import runpy
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import unittest

PROBE = runpy.run_path(str(Path(__file__).resolve().parents[1] / "qemu/test.py"))["DPMS_PROBE"]


def words(*values):
    return struct.pack("=" + "I" * len(values), *values)


def event(obj, opcode, payload=b""):
    return words(obj, ((8 + len(payload)) << 16) | opcode) + payload


def global_event(name, interface):
    data = interface.encode() + b"\0"
    return event(2, 0, words(name, len(data)) + data + b"\0" * (-len(data) % 4) + words(1))


class DpmsProbeTest(unittest.TestCase):
    def test_native_state(self):
        for supported, mode, expected in [(1, 0, "on"), (1, 3, "off"), (0, 0, None)]:
            with self.subTest(supported=supported, mode=mode), tempfile.TemporaryDirectory() as directory:
                with socket.socket(socket.AF_UNIX) as server:
                    server.bind(os.path.join(directory, "wayland-0"))
                    server.listen()
                    server.settimeout(5)
                    errors = []

                    def respond():
                        try:
                            with server.accept()[0] as client:
                                client.settimeout(5)
                                with client.makefile("rb") as stream:
                                    def request():
                                        obj, header = struct.unpack("=II", stream.read(8))
                                        return obj, header & 0xffff, stream.read((header >> 16) - 8)

                                    self.assertEqual(request(), (1, 1, words(2)))
                                    self.assertEqual(request(), (1, 0, words(3)))
                                    client.sendall(global_event(20, "wl_output")
                                                   + global_event(21, "org_kde_kwin_dpms_manager")
                                                   + event(3, 0, words(0)))
                                    for name in (20, 21):
                                        obj, opcode, payload = request()
                                        self.assertEqual((obj, opcode), (2, 0))
                                        self.assertEqual(struct.unpack_from("=I", payload)[0], name)
                                    self.assertEqual(request(), (5, 0, words(6, 4)))
                                    client.sendall(event(6, 0, words(supported))
                                                   + event(6, 1, words(mode)) + event(6, 2))
                        except Exception as error:
                            errors.append(error)

                    thread = threading.Thread(target=respond, daemon=True)
                    thread.start()
                    result = subprocess.run([sys.executable, "-I", "-c", PROBE],
                                            env=dict(os.environ, XDG_RUNTIME_DIR=directory,
                                                     WAYLAND_DISPLAY="wayland-0"),
                                            capture_output=True, text=True, timeout=15)
                    thread.join(6)
                    self.assertFalse(thread.is_alive())
                    self.assertFalse(errors, errors)
                    if expected is None:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn("Unsupported or incomplete DPMS state", result.stderr)
                    else:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(result.stdout.strip(), "dpms mode: " + expected)


if __name__ == "__main__":
    unittest.main()
