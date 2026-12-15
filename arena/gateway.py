"""Loopback operator website. Internal role capabilities never reach the browser."""
from __future__ import annotations

import hmac
import mimetypes
import os
import secrets
from pathlib import Path
from urllib.parse import urlencode, urlparse

from .common import APIError, JSONHandler, env_token, request, serve


def main():
    base = os.getenv("WORLD_URL", "http://world:8081")
    experiment = os.getenv("EXPERIMENT_URL", "http://experiment:8084")
    models = os.getenv("MODEL_URL", "http://models:8085")
    op_token, exp_token, model_token = env_token("operator"), os.environ["EXPERIMENT_TOKEN"], os.environ["MODEL_TOKEN"]
    csrf, session = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    web = Path(os.getenv("WEB_DIR", "/app/web")).resolve()
    allowed_hosts = {"localhost", "127.0.0.1", "::1", "gateway"}
    public_port = int(os.getenv("PUBLIC_PORT", "18990"))

    class Handler(JSONHandler):
        def secure_host(self):
            parsed = urlparse("http://" + self.headers.get("Host", ""))
            if parsed.hostname not in allowed_hosts:
                raise APIError(403, "loopback_host_required")

        def write_access(self):
            self.secure_host()
            origin = self.headers.get("Origin", "")
            p = urlparse(origin)
            request_host = urlparse("http://" + self.headers.get("Host", ""))
            if origin and (p.scheme != "http" or p.hostname != request_host.hostname or p.port != request_host.port):
                raise APIError(403, "same_origin_required")
            if not hmac.compare_digest(self.headers.get("X-Arena-CSRF", ""), csrf):
                raise APIError(403, "csrf_token_required")
            if "arena_session=" + session not in self.headers.get("Cookie", "").split("; "):
                raise APIError(403, "operator_session_required")

        def handle_api(self, method):
            self.secure_host()
            path, q = self.route()
            if path == "/health":
                return self.send_json(200, {"ok": True, "service": "gateway", "public_port": public_port})
            if path == "/api/session" and method == "GET":
                return self.send_json(200, {"csrf": csrf}, {"Set-Cookie": "arena_session=" + session + "; Path=/; HttpOnly; SameSite=Strict"})
            if path.startswith("/api/"):
                if method == "POST": self.write_access()
                if path == "/api/state" and method == "GET":
                    result = request(base, "/operator/state?" + urlencode({k: v for k, v in q.items() if k in ("run_id", "at_seq")}), token=op_token)
                    # No current availability/qualification leaks into historical views.
                    if "at_seq" not in q:
                        try: result["models"] = request(models, "/status", token=model_token, timeout=10)
                        except Exception: result["models"] = {"status": "unavailable", "available": []}
                    return self.send_json(200, result)
                if path == "/api/runs" and method == "POST":
                    return self.send_json(200, request(experiment, "/runs", self.body(), token=exp_token))
                if path == "/api/stop" and method == "POST":
                    return self.send_json(200, request(base, "/control/stop", self.body(), token=op_token))
                if path == "/api/adapt" and method == "POST":
                    return self.send_json(200, request(base, "/control/adapt", self.body(), token=op_token))
                if path == "/api/reset" and method == "POST":
                    b = self.body()
                    if b.get("confirm") is not True: raise APIError(400, "confirmation_required")
                    state = request(base, "/operator/state", token=op_token)
                    if state.get("run") and state["run"]["status"] == "running":
                        request(base, "/control/stop", {"run_id": state["run"]["id"]}, token=op_token)
                    # Preserve evidence; new runs always receive isolated objects.
                    return self.send_json(200, {"ok": True, "action": "active_run_stopped", "data_preserved": True, "message": "Nowa próba tworzy nowy zbiór zasobów. Historia została zachowana."})
                if path == "/api/evidence" and method == "GET":
                    return self.send_json(200, request(base, "/operator/evidence?" + urlencode({"run_id": q.get("run_id", "")}), token=op_token))
                if path == "/api/truth" and method == "GET":
                    return self.send_json(200, request(experiment, "/truth?" + urlencode({"run_id": q.get("run_id", "")}), token=exp_token))
                if path == "/api/models" and method == "GET":
                    return self.send_json(200, request(models, "/status", token=model_token, timeout=10))
                raise APIError(404, "endpoint_not_found")
            if method != "GET": raise APIError(405, "method_not_allowed")
            filename = "index.html" if path == "/" else path.lstrip("/")
            # Only known public assets can be read; no path traversal or dotfiles.
            if filename not in ("index.html", "app.js", "style.css", "renderer.js", "favicon.svg", "quality.js", "quality.css", "quality.json"):
                raise APIError(404, "asset_not_found")
            file = web / filename
            if not file.is_file(): raise APIError(404, "asset_not_found")
            data = file.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", (mimetypes.guess_type(file.name)[0] or "application/octet-stream") + ("; charset=utf-8" if file.suffix in (".js", ".html", ".css") else ""))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers(); self.wfile.write(data)
    serve(Handler, host=os.getenv("ARENA_BIND", "0.0.0.0"), port=int(os.getenv("ARENA_PORT", "8080")))


if __name__ == "__main__": main()
