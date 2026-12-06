"""Security primitives for the public YTVidSave deployment:

- Anonymous session tokens (signed HMAC cookie) so every user's download
  history and files stay private from other users.
- Sliding-window rate limiter (per IP).
- Client IP extraction behind Render's reverse proxy.
"""
import hmac
import hashlib
import secrets
import threading
import time
from collections import deque

from . import config


# ---------------------------------------------------------------- sessions --

def _sign(session_id: str) -> str:
    return hmac.new(config.SECRET_KEY.encode(), session_id.encode(), hashlib.sha256).hexdigest()[:16]


def new_session_token() -> str:
    """Create a signed, unguessable session token (also used as cookie value)."""
    sid = secrets.token_hex(16)
    return f"{sid}.{_sign(sid)}"


def verify_session_token(token) -> bool:
    """True if the token is well-formed and its HMAC signature is valid."""
    if not token or not isinstance(token, str):
        return False
    parts = token.split(".")
    if len(parts) != 2:
        return False
    sid, sig = parts
    if len(sid) != 32 or len(sig) != 16:
        return False
    return hmac.compare_digest(sig, _sign(sid))


def session_id_from_token(token) -> str | None:
    """Return the opaque session id stored in the DB, or None if invalid."""
    if verify_session_token(token):
        return token.split(".")[0]
    return None


# ------------------------------------------------------------ rate limiting --

class SlidingWindowLimiter:
    """In-memory per-key sliding window rate limiter (single-worker server)."""

    def __init__(self):
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window_seconds: int):
        """Return (allowed: bool, retry_after_seconds: int)."""
        now = time.monotonic()
        with self._lock:
            q = self._hits.setdefault(key, deque())
            while q and now - q[0] > window_seconds:
                q.popleft()
            if len(q) >= limit:
                retry = int(q[0] + window_seconds - now) + 1
                return False, max(retry, 1)
            q.append(now)
            return True, 0

    def prune(self):
        now = time.monotonic()
        with self._lock:
            for k in list(self._hits):
                q = self._hits[k]
                while q and now - q[0] > 86400:
                    q.popleft()
                if not q:
                    del self._hits[k]


limiter = SlidingWindowLimiter()


# ------------------------------------------------------------------- IPs ----

def client_ip(request) -> str:
    """Best-effort client IP, honoring Render's X-Forwarded-For proxy header.

    The rightmost entry is the one appended by Render's edge proxy (the
    client-supplied entries sit to its left and are not trusted).
    """
    xff = request.headers.get("x-forwarded-for")
    if xff:
        last = xff.split(",")[-1].strip()
        if last:
            return last[:64]
    client = request.client
    return client.host if client else "unknown"


# ------------------------------------------------------------- concurrency --

class ConcurrencyGuard:
    """Tracks globally and per-IP active downloads."""

    def __init__(self):
        self._lock = threading.Lock()
        self._active: dict[str, str] = {}  # job_id -> ip

    def try_acquire(self, job_id: str, ip: str, max_global: int, max_per_ip: int):
        with self._lock:
            per_ip = sum(1 for v in self._active.values() if v == ip)
            if per_ip >= max_per_ip:
                return False, "busy_ip"
            if len(self._active) >= max_global:
                return False, "busy_global"
            self._active[job_id] = ip
            return True, None

    def release(self, job_id: str):
        with self._lock:
            self._active.pop(job_id, None)

    def count_global(self) -> int:
        with self._lock:
            return len(self._active)


concurrency = ConcurrencyGuard()
