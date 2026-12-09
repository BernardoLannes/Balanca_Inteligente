from __future__ import annotations

import base64
from collections import defaultdict, deque
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import time


COOKIE_NAME = "balanca_session"
PUBLIC_EXACT_PATHS = {
    "/login",
    "/sw.js",
    "/manifest.webmanifest",
    "/api/auth/login",
    "/api/auth/logout",
    "/api/auth/status",
    "/static/icon.png",
    "/static/icon-192.png",
    "/static/favicon.png",
    "/static/manifest.json",
}


class RateLimiter:
    """Proteção simples contra força bruta no endpoint de login (por IP)."""

    def __init__(self, max_attempts: int = 8, window_seconds: int = 300) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, key: str, now: float) -> deque[float]:
        q = self._failures[key]
        cutoff = now - self.window_seconds
        while q and q[0] < cutoff:
            q.popleft()
        return q

    def is_blocked(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        q = self._prune(key, now)
        if len(q) >= self.max_attempts:
            retry_after = max(1, int(self.window_seconds - (now - q[0])))
            return True, retry_after
        return False, 0

    def record_failure(self, key: str) -> None:
        now = time.monotonic()
        q = self._prune(key, now)
        q.append(now)

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt_b = salt if salt is not None else secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt_b, n=16384, r=8, p=1, dklen=32)
    return f"scrypt${base64.b64encode(salt_b).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_b64, dk_b64 = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=len(expected))
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


class AuthManager:
    """
    Gerencia autenticação opcional via cookie assinado (HMAC-SHA256).
    Ativada automaticamente quando `AUTH_PASSWORD` ou `AUTH_PASSWORD_HASH` estiver definido.
    """

    def __init__(
        self,
        data_dir: Path,
        username: str | None = None,
        password: str | None = None,
        password_hash: str | None = None,
        session_secret: str | None = None,
        session_days: int = 90,
    ) -> None:
        self.username = (username if username is not None else os.getenv("AUTH_USERNAME", "admin")).strip() or "admin"
        raw_pw = password if password is not None else os.getenv("AUTH_PASSWORD", "")
        raw_hash = password_hash if password_hash is not None else os.getenv("AUTH_PASSWORD_HASH", "")
        self.session_days = max(1, int(session_days))
        self.rate_limiter = RateLimiter(max_attempts=8, window_seconds=300)

        if raw_hash.strip():
            self._password_hash: str | None = raw_hash.strip()
        elif raw_pw:
            self._password_hash = hash_password(raw_pw)
        else:
            self._password_hash = None

        self._secret = self._load_or_create_secret(data_dir, session_secret)

    def _load_or_create_secret(self, data_dir: Path, explicit: str | None) -> bytes:
        env_secret = explicit if explicit is not None else os.getenv("AUTH_SECRET", "")
        if env_secret.strip():
            return env_secret.strip().encode("utf-8")

        secret_file = data_dir / ".session_secret"
        data_dir.mkdir(parents=True, exist_ok=True)
        if secret_file.exists():
            content = secret_file.read_text(encoding="utf-8").strip()
            if content:
                return content.encode("utf-8")

        generated = secrets.token_hex(32)
        secret_file.write_text(generated, encoding="utf-8")
        try:
            os.chmod(secret_file, 0o600)
        except OSError:
            pass
        return generated.encode("utf-8")

    @property
    def enabled(self) -> bool:
        return self._password_hash is not None

    def check_credentials(self, username: str, password: str) -> bool:
        if not self.enabled or not self._password_hash:
            return True
        user_ok = hmac.compare_digest(username.strip().lower(), self.username.lower())
        pw_ok = verify_password(password, self._password_hash)
        return user_ok and pw_ok

    def create_session_token(self, username: str) -> str:
        now = int(time.time())
        exp = now + self.session_days * 86400
        payload = f"{username}|{now}|{exp}".encode("utf-8")
        sig = hmac.new(self._secret, payload, hashlib.sha256).digest()
        return (
            base64.urlsafe_b64encode(payload).decode("ascii")
            + "."
            + base64.urlsafe_b64encode(sig).decode("ascii")
        )

    def verify_session_token(self, token: str | None) -> str | None:
        if not self.enabled:
            return self.username
        if not token or "." not in token:
            return None
        try:
            payload_b64, sig_b64 = token.split(".", 1)
            payload = base64.urlsafe_b64decode(payload_b64.encode("ascii"))
            expected_sig = hmac.new(self._secret, payload, hashlib.sha256).digest()
            expected_sig_b64 = base64.urlsafe_b64encode(expected_sig).decode("ascii")
            if not hmac.compare_digest(sig_b64, expected_sig_b64):
                return None
            parts = payload.decode("utf-8").split("|")
            if len(parts) != 3:
                return None
            user, _iat_s, exp_s = parts
            if int(exp_s) < int(time.time()):
                return None
            return user
        except Exception:
            return None

    def is_public_path(self, path: str) -> bool:
        return path in PUBLIC_EXACT_PATHS
