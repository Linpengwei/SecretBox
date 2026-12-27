"""Boot and tear down a managed server with ephemeral synthetic state."""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

SERVER = Path(__file__).resolve().parents[1] / "server"


@contextmanager
def disposable_server() -> Iterator[tuple[str, str, str]]:
    with tempfile.TemporaryDirectory(prefix="sb-e2e-") as home:
        env = {"SECRETBOX_HOME": home, "PATH": os.environ["PATH"]}
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = str(sock.getsockname()[1])
        base = f"http://127.0.0.1:{port}"
        command = [sys.executable, "-m", "app.manage"]
        server = subprocess.Popen([*command, "serve", "--port", port], cwd=SERVER, env=env)
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("The disposable test server exited early.")
                try:
                    with build_opener(ProxyHandler({})).open(base + "/ready", timeout=1):
                        break
                except URLError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("Test server failed to start.")

            tokens = [subprocess.check_output([*command, arg], cwd=SERVER, env=env, text=True).strip()
                      for arg in ("token", "audit-token")]
            yield base, tokens[0], tokens[1]
        finally:
            server.terminate()
            server.wait(timeout=10)
