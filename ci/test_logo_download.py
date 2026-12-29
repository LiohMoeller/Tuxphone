"""Real curl retry against a local TLS reset fixture; no external download."""
import hashlib
from pathlib import Path
import shlex
import socket
import ssl
import struct
import subprocess
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
URL = "https://www.debian.org/logos/openlogo-nd.svg"
DIGEST = "89a3ca1a1bc91610edcc637457e7275a159309f4621829b2a0170e28970cac20"
FIXTURE = b"<svg xmlns='http://www.w3.org/2000/svg'/>"


class LogoDownloadTests(unittest.TestCase):
    def setUp(self):
        lines = (ROOT / "prepare.sh").read_text().splitlines()
        i = next(i for i, line in enumerate(lines) if line.startswith("curl ") and URL in line)
        self.command = shlex.split(lines[i])
        self.checksum = lines[i + 1]

    def test_exact_official_url_and_digest_with_finite_limits(self):
        self.assertIn(URL, self.command)
        self.assertEqual(self.checksum, f"echo '{DIGEST}  ../debian.svg' | sha256sum -c -")
        for flag, value in (("--retry", "3"), ("--connect-timeout", "15"),
                            ("--max-time", "60"), ("--retry-max-time", "180")):
            self.assertEqual(self.command[self.command.index(flag) + 1], value)
        self.assertIn("--retry-all-errors", self.command)
        self.assertNotIn("-k", self.command)
        self.assertNotIn("--insecure", self.command)

    def exercise(self, persistent=False, corrupt=False):
        try:
            listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            listener.bind(("127.0.0.1", 0))
            listener.listen()
        except PermissionError:
            self.skipTest("Execution sandbox denies local TCP fixture")
        with listener, tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work = root / "base"
            work.mkdir()
            key, cert = root / "key.pem", root / "cert.pem"
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048",
                            "-nodes", "-keyout", str(key), "-out", str(cert),
                            "-days", "1", "-subj", "/CN=localhost",
                            "-addext", "subjectAltName=IP:127.0.0.1"],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(cert, key)
            count = []
            errors = []
            stop = threading.Event()
            listener.settimeout(0.2)
            def serve():
                while not stop.is_set():
                    try:
                        conn, _ = listener.accept()
                    except socket.timeout:
                        continue
                    except OSError:
                        return
                    count.append(1)
                    try:
                        with conn:
                            conn.settimeout(5)
                            if persistent or len(count) == 1:
                                # Wait for ClientHello, then reset TCP before
                                # the TLS handshake can finish: real curl 35.
                                conn.recv(4096)
                                conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                            else:
                                with tls.wrap_socket(conn, server_side=True) as secure:
                                    data = b""
                                    while b"\r\n\r\n" not in data:
                                        chunk = secure.recv(4096)
                                        if not chunk:
                                            raise RuntimeError("Incomplete HTTP request")
                                        data += chunk
                                    body = b"wrong" if corrupt else FIXTURE
                                    secure.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: " + str(len(body)).encode()
                                                   + b"\r\nConnection: close\r\n\r\n" + body)
                    except (OSError, RuntimeError) as error:
                        errors.append(error)
            server = threading.Thread(target=serve, daemon=True)
            server.start()
            try:
                command = [f"https://127.0.0.1:{listener.getsockname()[1]}/logo.svg" if word == URL else word
                           for word in self.command]
                command += ["--cacert", str(cert), "--noproxy", "*"]
                checksum = self.checksum.replace(DIGEST, hashlib.sha256(FIXTURE).hexdigest())
                result = subprocess.run(["bash", "-ec", shlex.join(command) + "\n" + checksum],
                                        cwd=work, capture_output=True, text=True, timeout=25)
            finally:
                stop.set()
                server.join(timeout=6)
            self.assertFalse(errors, errors)
            self.assertIn("curl: (35)", result.stderr, result.stderr)
            if persistent:
                self.assertEqual(result.returncode, 35, result.stderr)
                self.assertEqual(len(count), 4)
                self.assertNotIn("OK", result.stdout)
            else:
                self.assertEqual(len(count), 2)
                if corrupt:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("FAILED", result.stdout)
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("OK", result.stdout)
                    self.assertEqual((root / "debian.svg").read_bytes(), FIXTURE)

    def test_reset_then_success(self):
        self.exercise()

    def test_persistent_reset_fails_closed(self):
        self.exercise(persistent=True)

    def test_corrupt_bytes_after_retry_are_rejected(self):
        self.exercise(corrupt=True)


if __name__ == "__main__":
    unittest.main()
