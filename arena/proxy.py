"""Round-robin, fixed-backend internal transport with real routing receipts."""
from __future__ import annotations

import os
import threading
import time

from .common import APIError, JSONHandler, RemoteError, env_token, request, serve, uid


def main():
    backends = os.getenv("BACKENDS", "http://world:8081,http://world-replica:8081").split(",")
    token = env_token("proxy")
    lock, counter = threading.Lock(), [0]
    class Handler(JSONHandler):
        def handle_api(self, method):
            path, _ = self.route()
            if path == "/health": return self.send_json(200, {"ok": True, "service": "load-balancer"})
            if method != "POST" or path not in ("/internal/claim", "/internal/read", "/internal/complete", "/internal/propose", "/internal/commit", "/internal/failure"):
                raise APIError(403, "route_outside_fixed_backend_catalog")
            b = self.body()
            identity = self.headers.get("Authorization", "")
            if not identity.startswith("Bearer "):
                raise APIError(401, "identity_required")
            with lock:
                backend = backends[counter[0] % len(backends)]; counter[0] += 1
            record = {"request_id": uid("req"), "method": method, "endpoint": path, "run_id": b.get("run_id", ""), "task_id": b.get("task_id", "")}
            measured = path != "/internal/claim"
            if measured:
                # A failed pre-route receipt stops forwarding, avoiding unobserved work.
                request(backends[0], "/internal/route", record, token=token)
            started = time.perf_counter()
            try:
                result = request(backend, path, b, token=identity[7:], timeout=30)
                status = 200
            except RemoteError as exc:
                result, status = exc.detail, exc.status
            if measured:
                request(backends[0], "/internal/route", {**record, "phase": "response", "status": status, "elapsed_ms": (time.perf_counter() - started) * 1000}, token=token)
            self.send_json(status, result)
    serve(Handler, host=os.getenv("ARENA_BIND", "0.0.0.0"), port=int(os.getenv("ARENA_PORT", "8082")))


if __name__ == "__main__": main()
