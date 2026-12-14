"""
Password login with a signed session cookie.

Password comes from the LEAVETIME_PASSWORD env var, or is generated on first start
(printed once in the container log) and stored hashed in /data/auth.json. It can be
changed from the Settings page unless the env var is used.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time

SESSION_DAYS = 60


def _hash(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32).hex()


class LoginLimiter:
    """Block an address for a while after too many wrong passwords."""
    def __init__(self, max_fails: int = 5, window: int = 600):
        self.max, self.window, self.fails = max_fails, window, {}

    def _recent(self, ip: str) -> list[float]:
        now = time.time()
        self.fails[ip] = [t for t in self.fails.get(ip, []) if now - t < self.window]
        return self.fails[ip]

    def blocked(self, ip: str) -> bool:
        return len(self._recent(ip)) >= self.max

    def fail(self, ip: str):
        self._recent(ip).append(time.time())

    def reset(self, ip: str):
        self.fails.pop(ip, None)


class Auth:
    def __init__(self, data_dir: str):
        self.dir = data_dir
        os.makedirs(data_dir, exist_ok=True)
        self.env_password = os.environ.get("LEAVETIME_PASSWORD") or None
        self.can_change = self.env_password is None
        self.limiter = LoginLimiter()
        self.generated: str | None = None
        self.secret = self._load_secret()
        self._auth_path = os.path.join(data_dir, "auth.json")
        self.record = None
        if self.can_change:
            self.record = self._load_record()

    # --- storage -------------------------------------------------------- #
    def _load_secret(self) -> bytes:
        path = os.path.join(self.dir, "secret")
        if os.path.exists(path):
            return bytes.fromhex(open(path).read().strip())
        key = secrets.token_bytes(32)
        with open(path, "w") as f:
            f.write(key.hex())
        return key

    def _load_record(self) -> dict:
        if os.path.exists(self._auth_path):
            with open(self._auth_path) as f:
                return json.load(f)
        self.generated = secrets.token_urlsafe(9)
        return self._store(self.generated)

    def _store(self, password: str) -> dict:
        salt = secrets.token_bytes(16)
        rec = {"salt": salt.hex(), "hash": _hash(password, salt)}
        tmp = self._auth_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(rec, f)
        os.replace(tmp, self._auth_path)
        return rec

    # --- password ------------------------------------------------------- #
    def verify(self, password: str) -> bool:
        if self.env_password is not None:
            return hmac.compare_digest(password.encode(), self.env_password.encode())
        return hmac.compare_digest(_hash(password, bytes.fromhex(self.record["salt"])), self.record["hash"])

    def set_password(self, new: str):
        self.record = self._store(new)

    def _version(self) -> str:
        """Changes whenever the password changes, which signs everyone out."""
        base = self.env_password if self.env_password is not None else self.record["hash"]
        return hashlib.sha256(base.encode()).hexdigest()[:16]

    # --- sessions ------------------------------------------------------- #
    def _sig(self, exp: str) -> str:
        return hmac.new(self.secret, f"{exp}:{self._version()}".encode(), hashlib.sha256).hexdigest()

    def make_session(self) -> str:
        exp = str(int(time.time()) + SESSION_DAYS * 86400)
        return f"{exp}.{self._sig(exp)}"

    def valid_session(self, cookie: str | None) -> bool:
        if not cookie or "." not in cookie:
            return False
        exp, sig = cookie.split(".", 1)
        return exp.isdigit() and int(exp) > time.time() and hmac.compare_digest(sig, self._sig(exp))