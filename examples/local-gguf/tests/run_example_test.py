#!/usr/bin/env python3
"""TEST FIXTURE ONLY. Drives the example harness end to end against
the stub model server (no real model, no downloads, loopback only)
for BOTH routes, and asserts each run's scorecard verdict is PASS.

Run:  python examples/local-gguf/tests/run_example_test.py
"""

from __future__ import annotations

import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parent / "local_gguf_example.py"
STUB = HERE / "stub_model_server.py"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_ready(port: int) -> None:
    for _ in range(50):
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/v1/chat/completions",
                data=b"{}", headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=2)
            return
        except Exception:
            time.sleep(0.1)
    raise RuntimeError("stub server did not come up")


def main() -> int:
    port = free_port()
    stub = subprocess.Popen([sys.executable, str(STUB), str(port)])
    failures = []
    try:
        wait_ready(port)
        for route in ("mcp", "core"):
            db = str(Path(tempfile.mkdtemp()) / f"store-{route}.db")
            run = subprocess.run(
                [sys.executable, str(EXAMPLE),
                 "--endpoint",
                 f"http://127.0.0.1:{port}/v1/chat/completions",
                 "--model", "stub-model",
                 "--route", route, "--db", db],
                capture_output=True, text=True, timeout=120)
            print(f"===== route: {route} (exit {run.returncode}) =====")
            print(run.stdout)
            if run.stderr:
                print(run.stderr, file=sys.stderr)
            if run.returncode != 0 or "VERDICT: PASS" not in run.stdout:
                failures.append(route)
    finally:
        stub.terminate()
    if failures:
        print(f"FAILED routes: {failures}")
        return 1
    print("EXAMPLE TEST: both routes PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
