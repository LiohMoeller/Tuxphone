"""Exercise the built systemd-pull with a loopback server and a mock partition."""
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import lzma
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread

data = os.urandom(512 * 1024)
body = lzma.compress(data)
digest = hashlib.sha256(body).hexdigest()


class Feed(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append(self.request_version)
        self.send_response(404 if self.path == "/missing" else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.path == "/missing":
            return
        if self.path == "/always" or len(self.server.requests) == 1:
            self.wfile.write(body[:len(body) * 65 // 100])
        else:
            self.wfile.write(body)


with HTTPServer(("127.0.0.1", 0), Feed) as server, TemporaryDirectory() as tmp:
    Thread(target=server.serve_forever, daemon=True).start()
    target = Path(tmp) / "disk.raw"
    for mode, checksum, count, offset in [
        ("interrupt", digest, 2, False), ("interrupt", digest, 2, True),
        ("always", digest, 3, True), ("missing", digest, 1, False),
        ("bad", "0" * 64, 2, False),
    ]:
        server.requests = []
        guard = b"Z" * 4096
        target.write_bytes(guard + bytes(len(data)) + guard)
        args = [sys.argv[1], "raw", "--direct", "--verify", checksum]
        if offset:
            args.extend(["--offset", "4096", "--size-max", str(len(data))])
        args.extend([f"http://127.0.0.1:{server.server_port}/{mode}", str(target)])
        result = subprocess.run(args, timeout=40)
        assert server.requests == ["HTTP/1.1"] * count, (mode, server.requests)
        assert (result.returncode == 0) == (mode == "interrupt"), mode
        assert result.returncode >= 0
        if mode == "interrupt":
            assert target.read_bytes() == (guard + data + guard if offset else data)
    server.shutdown()
