#!/usr/bin/env python3
"""Retry + backoff evidence harness (no external network).

Spins up a local HTTP server that fails twice (HTTP 500) then succeeds, and
fetches it through the same HttpClient the live tool uses. The resulting log
lines are the evidence that fetch failures retry with backoff.

Run: python3 tests/retry_demo.py
Output: logs/retry-demo.log (appended) + stdout.
"""
from __future__ import annotations

import logging
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tf.http_client import HttpClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CALLS = {"n": 0}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/robots.txt":
            self.send_response(404)
            self.end_headers()
            return
        CALLS["n"] += 1
        if CALLS["n"] <= 2:
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b"transient failure")
        else:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')

    def log_message(self, *a):
        pass


def main() -> int:
    log_dir = os.path.join(ROOT, "logs")
    os.makedirs(log_dir, exist_ok=True)
    logger = logging.getLogger("tenderfinder")
    logger.setLevel(logging.INFO)
    fh = logging.FileHandler(os.path.join(log_dir, "retry-demo.log"), mode="a", encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
    logger.handlers.clear()
    logger.addHandler(fh)

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    cfg = SimpleNamespace(
        cache_ttl_hours=1, max_retries=3, backoff_base_seconds=1.0,
        request_timeout_seconds=10, user_agent="GashoTechTenderFinder/1.0-retry-demo",
        max_requests=10, budget_seconds=120,
    )
    with tempfile.TemporaryDirectory() as tmp:
        client = HttpClient(cfg, tmp)
        url = f"http://127.0.0.1:{port}/probe"
        logger.warning("RETRY DEMO start against local fault-injection server %s", url)
        try:
            res = client.fetch(url)
            logger.warning("RETRY DEMO result: status=%s attempts=%d body=%r",
                           res.status, res.attempts, res.body[:40])
            print(f"OK: fetched after {res.attempts} attempt(s), status {res.status}")
        except Exception as exc:
            logger.warning("RETRY DEMO failed unexpectedly: %s", exc)
            print(f"UNEXPECTED FAILURE: {exc}")
            return 1
        finally:
            server.shutdown()
        for line in client.log_records:
            print("  " + line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
