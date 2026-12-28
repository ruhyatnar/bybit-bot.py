"""Login satu pengguna: kata sandi dari WEB_PASSWORD, sesi di memori (hilang saat restart)."""

from __future__ import annotations

import hmac
import secrets
import time
from collections.abc import Callable

COOKIE = "bot_session"
SESSION_S = 12 * 3600
MIN_PASSWORD = 12
MAX_FAILURES = 5
LOCK_S = 30


class Auth:
    def __init__(self, password: str, clock: Callable[[], float] = time.monotonic) -> None:
        if len(password) < MIN_PASSWORD:
            raise ValueError(f"kata sandi minimal {MIN_PASSWORD} karakter")
        self._password = password.encode()
        self._clock = clock
        self._sessions: dict[str, float] = {}
        self._failures = 0
        self._locked_until = 0.0

    def locked_for(self) -> float:
        """Sisa detik sebelum boleh mencoba lagi. Berlaku untuk semua, karena semua akses lokal."""
        return max(0.0, self._locked_until - self._clock())

    def login(self, password: str) -> str | None:
        """Token sesi baru, atau None jika salah atau sedang dikunci."""
        if self.locked_for() > 0:
            return None
        if not hmac.compare_digest(password.encode(), self._password):
            self._failures += 1
            if self._failures >= MAX_FAILURES:
                self._failures = 0
                self._locked_until = self._clock() + LOCK_S
            return None
        self._failures = 0
        now = self._clock()
        self._sessions = {t: end for t, end in self._sessions.items() if end > now}
        token = secrets.token_urlsafe(32)
        self._sessions[token] = now + SESSION_S
        return token

    def valid(self, token: str | None) -> bool:
        return token is not None and self._sessions.get(token, 0.0) > self._clock()

    def logout(self, token: str | None) -> None:
        self._sessions.pop(token or "", None)
