"""Sessions and login limits for the PUBLIC website.

Sessions: after a correct access key the server hands out a random session id in a cookie
(HttpOnly: scripts cannot read it; SameSite=Lax: other sites cannot make the browser send it on a form post;
Secure when served over HTTPS). Only the session id travels afterwards, never the key, and never in a URL.
CSRF: each session has a second random value that every decision form must send back.
LoginLimiter: after `max_fails` wrong keys from one address, that address waits `lockout_s`.
"""
import secrets
import time
from dataclasses import dataclass
from typing import Callable

from agents.users import User


@dataclass
class Session:
    user: User
    csrf: str
    expires: float


class Sessions:
    def __init__(self, ttl_s: float = 12 * 3600, clock: Callable[[], float] = time.time):
        self.ttl_s, self.clock = ttl_s, clock
        self._items: dict[str, Session] = {}

    def create(self, user: User) -> tuple[str, Session]:
        self._purge()
        sid = secrets.token_urlsafe(32)
        self._items[sid] = Session(user, secrets.token_urlsafe(16), self.clock() + self.ttl_s)
        return sid, self._items[sid]

    def get(self, sid: str) -> Session | None:
        s = self._items.get(sid or "")
        if s and s.expires > self.clock():
            return s
        self._items.pop(sid or "", None)
        return None

    def delete(self, sid: str) -> None:
        self._items.pop(sid or "", None)

    def _purge(self) -> None:
        now = self.clock()
        for k in [k for k, v in self._items.items() if v.expires <= now]:
            del self._items[k]


class LoginLimiter:
    def __init__(self, max_fails: int = 5, lockout_s: float = 300.0, clock: Callable[[], float] = time.time):
        self.max_fails, self.lockout_s, self.clock = max_fails, lockout_s, clock
        self._fails: dict[str, list[float]] = {}

    def blocked(self, ip: str) -> bool:
        recent = [t for t in self._fails.get(ip, []) if self.clock() - t < self.lockout_s]
        self._fails[ip] = recent
        return len(recent) >= self.max_fails

    def fail(self, ip: str) -> None:
        self._fails.setdefault(ip, []).append(self.clock())

    def ok(self, ip: str) -> None:
        self._fails.pop(ip, None)
