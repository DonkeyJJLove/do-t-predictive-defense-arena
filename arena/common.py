"""Bounded JSON transport and identities for the isolated arena."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

VERSION = "0.1.0"
MODES = ("full", "indexed", "relational", "predictive", "adaptive", "preventive")
MAX_BODY = 2 * 1024 * 1024
ROLES = ("operator", "experiment", "observer", "proxy", "planner", "worker-a", "worker-b", "analyst", "verifier", "aggregator", "publisher")


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def uid(prefix="e"):
    return prefix + "-" + uuid.uuid4().hex[:16]


def jsonload(raw):
    def pairs(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise ValueError("duplicate_json_key")
            obj[key] = value
        return obj
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=lambda x: (_ for _ in ()).throw(ValueError("non_finite_json")))


def request(base, path, payload=None, *, token=None, timeout=15):
    url = base.rstrip("/") + path
    parsed = urlparse(url)
    if parsed.scheme != "http" or parsed.username or parsed.password:
        raise ValueError("only_fixed_local_http_transport")
    data = canonical(payload) if payload is not None else None
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=data, headers=headers)
    # Disable system proxies: all service URLs come from deployment configuration.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as response:
            raw = response.read(16 * 1024 * 1024 + 1)
            if len(raw) > 16 * 1024 * 1024:
                raise ValueError("response_budget_exceeded")
            return jsonload(raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read(MAX_BODY)
        try:
            detail = jsonload(raw)
        except Exception:
            detail = {"error": "http_error"}
        raise RemoteError(exc.code, detail) from None


class RemoteError(Exception):
    def __init__(self, status, detail):
        self.status, self.detail = status, detail
        super().__init__(str(detail.get("error", "remote_error")))


class APIError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message
        super().__init__(message)


class JSONHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Arena/0.1"

    def log_message(self, fmt, *args):
        # Never log Authorization headers or request bodies.
        if os.getenv("ARENA_HTTP_LOG") == "1":
            super().log_message(fmt, *args)

    def send_json(self, status, value, extra=None):
        data = canonical(value)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, val in (extra or {}).items():
            self.send_header(key, val)
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def body(self):
        if self.headers.get("Transfer-Encoding"):
            raise APIError(400, "chunked_requests_not_supported")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise APIError(400, "invalid_length")
        if not 0 <= length <= MAX_BODY:
            raise APIError(413, "request_budget_exceeded")
        if length and self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            raise APIError(415, "json_required")
        try:
            value = jsonload(self.rfile.read(length)) if length else {}
        except (ValueError, RecursionError, UnicodeError):
            raise APIError(400, "invalid_json")
        if type(value) is not dict:
            raise APIError(400, "object_required")
        return value

    def route(self):
        parsed = urlparse(self.path)
        if len(self.path) > 4096:
            raise APIError(414, "path_budget_exceeded")
        return parsed.path, {k: v[-1] for k, v in parse_qs(parsed.query).items()}

    def dispatch(self, method):
        try:
            self.handle_api(method)
        except APIError as exc:
            self.send_json(exc.status, {"error": exc.message})
        except RemoteError as exc:
            self.send_json(exc.status, exc.detail)
        except (ValueError, TypeError, KeyError) as exc:
            self.send_json(400, {"error": str(exc)[:180]})
        except Exception as exc:
            print(json.dumps({"service_error": type(exc).__name__, "detail": str(exc)[:200]}), flush=True)
            self.send_json(500, {"error": "internal_service_error"})

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def do_OPTIONS(self):
        self.send_json(405, {"error": "cross_origin_requests_forbidden"})


def serve(handler, host="0.0.0.0", port=8080):
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    print(json.dumps({"service": handler.__name__, "port": port, "version": VERSION}), flush=True)
    server.serve_forever(poll_interval=0.25)


def env_token(role=None):
    role = role or os.environ.get("ARENA_ROLE", "operator")
    if os.getenv("ARENA_TOKEN"):
        return os.environ["ARENA_TOKEN"]
    path = Path(os.getenv("ARENA_IDENTITIES", "runtime/identities.json"))
    return jsonload(path.read_bytes())[role]


def identify(header, identities):
    if not header or not header.startswith("Bearer "):
        raise APIError(401, "identity_required")
    supplied = header[7:]
    for role, token in identities.items():
        if hmac.compare_digest(supplied, token):
            return role
    raise APIError(403, "unknown_identity")


def require(role, allowed):
    if role not in allowed:
        raise APIError(403, "role_has_no_capability")


def bounded_int(value, lo, hi, name):
    if type(value) is not int or not lo <= value <= hi:
        raise APIError(400, "invalid_" + name)
    return value
