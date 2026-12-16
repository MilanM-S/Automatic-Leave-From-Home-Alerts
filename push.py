"""Web push: VAPID keys, stored device subscriptions, and sending."""
from __future__ import annotations

import base64
import json
import os
import threading
from urllib.parse import urlparse

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from py_vapid import Vapid
from pywebpush import WebPushException, webpush


def _b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def valid_subscription(sub: dict) -> bool:
    """Basic checks on what a browser sends. Push services are always https."""
    try:
        url = urlparse(sub["endpoint"])
        keys = sub["keys"]
        ok_scheme = url.scheme == "https" or os.environ.get("LEAVETIME_ALLOW_INSECURE_PUSH") == "1"
        return bool(ok_scheme and url.hostname and len(sub["endpoint"]) < 2000
                    and isinstance(keys["p256dh"], str) and isinstance(keys["auth"], str)
                    and 0 < len(keys["p256dh"]) < 200 and 0 < len(keys["auth"]) < 100)
    except (KeyError, TypeError, ValueError):
        return False


class Push:
    def __init__(self, data_dir: str, subject: str):
        self.subject = subject
        self.lock = threading.Lock()
        os.makedirs(data_dir, exist_ok=True)
        self.key_path = os.path.join(data_dir, "vapid_private.pem")
        self.subs_path = os.path.join(data_dir, "push_subscriptions.json")
        if not os.path.exists(self.key_path):
            key = ec.generate_private_key(ec.SECP256R1())
            pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption())
            with open(self.key_path, "wb") as f:
                f.write(pem)
            os.chmod(self.key_path, 0o600)
        with open(self.key_path, "rb") as f:
            priv = serialization.load_pem_private_key(f.read(), password=None)
        # The browser needs the public key as an uncompressed point, base64url encoded
        self.public_key = _b64url(priv.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
        self.vapid = Vapid.from_file(self.key_path)
        self.subs: list[dict] = []
        if os.path.exists(self.subs_path):
            with open(self.subs_path) as f:
                self.subs = json.load(f)

    def _save(self):
        tmp = self.subs_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.subs, f)
        os.replace(tmp, self.subs_path)

    def add(self, sub: dict):
        with self.lock:
            self.subs = [s for s in self.subs if s["endpoint"] != sub["endpoint"]]
            self.subs.append({"endpoint": sub["endpoint"],
                              "keys": {"p256dh": sub["keys"]["p256dh"], "auth": sub["keys"]["auth"]}})
            self._save()

    def remove(self, endpoint: str):
        with self.lock:
            self.subs = [s for s in self.subs if s["endpoint"] != endpoint]
            self._save()

    def send_all(self, payload: dict, ttl: int = 3600) -> dict:
        """Send to every device. Devices the push service says are gone are forgotten."""
        sent = failed = removed = 0
        data = json.dumps(payload)
        for sub in list(self.subs):
            try:
                # Apple drops messages with TTL 0, so always pass a real one
                webpush(subscription_info=sub, data=data, vapid_private_key=self.vapid,
                        vapid_claims={"sub": self.subject}, ttl=ttl, timeout=15)
                sent += 1
            except WebPushException as e:
                code = getattr(e.response, "status_code", None)
                if code in (404, 410):
                    self.remove(sub["endpoint"])
                    removed += 1
                else:
                    failed += 1
                    print(f"Push failed ({code}): {e}", flush=True)
            except Exception as e:
                failed += 1
                print(f"Push failed: {e}", flush=True)
        return {"sent": sent, "failed": failed, "removed": removed}