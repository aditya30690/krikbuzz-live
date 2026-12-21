"""Web Push without extra dependencies: RFC 8291 message encryption (aes128gcm, RFC 8188)
and RFC 8292 VAPID authentication, using `cryptography` and PyJWT (both already installed).

Generate a key pair once:  python -m app.services.webpush   (prints .env lines; keep private)
"""

import base64
import hashlib
import hmac
import os
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# Browsers' push services. Subscriptions pointing anywhere else are rejected, so the server
# can never be used to POST to arbitrary URLs (SSRF).
PUSH_HOSTS = (
    "fcm.googleapis.com",
    "updates.push.services.mozilla.com",
    ".push.services.mozilla.com",
    ".notify.windows.com",
    "web.push.apple.com",
    ".push.apple.com",
)
RECORD_SIZE = 4096


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def allowed_endpoint(url: str) -> bool:
    try:
        u = urlsplit(url)
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not host or u.port not in (None, 443) or len(url) > 1000:
        return False
    return any(host == h or (h.startswith(".") and host.endswith(h)) for h in PUSH_HOSTS)


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:length]


def encrypt(
    payload: bytes,
    p256dh: str,
    auth: str,
    *,
    salt: bytes | None = None,
    sender_key: ec.EllipticCurvePrivateKey | None = None,
) -> bytes:
    """Encrypt one push message for a subscription (single aes128gcm record).
    `salt`/`sender_key` are only fixed by the RFC 8291 test vector; normally random."""
    ua_pub = unb64u(p256dh)
    auth_secret = unb64u(auth)
    if len(ua_pub) != 65 or len(auth_secret) != 16:
        raise ValueError("invalid subscription keys")
    if len(payload) > RECORD_SIZE - 16 - 1 - 86:
        raise ValueError("payload too large")
    peer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub)
    as_priv = sender_key or ec.generate_private_key(ec.SECP256R1())
    as_pub = as_priv.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    shared = as_priv.exchange(ec.ECDH(), peer)
    ikm = _hkdf(auth_secret, shared, b"WebPush: info\x00" + ua_pub + as_pub, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    body = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)  # 0x02: last record, no padding
    header = salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(as_pub)]) + as_pub
    return header + body


@dataclass(frozen=True)
class Vapid:
    public_key: str  # base64url uncompressed P-256 point (given to browsers)
    private_key: str  # base64url 32-byte scalar
    subject: str  # mailto: or https: contact for the push service operator

    def _key(self) -> ec.EllipticCurvePrivateKey:
        return ec.derive_private_key(
            int.from_bytes(unb64u(self.private_key), "big"), ec.SECP256R1()
        )

    def headers(self, endpoint: str) -> dict[str, str]:
        u = urlsplit(endpoint)
        claims = {
            "aud": f"{u.scheme}://{u.netloc}",
            "exp": int(time.time()) + 12 * 3600,
            "sub": self.subject,
        }
        token = jwt.encode(claims, self._key(), algorithm="ES256")
        return {"Authorization": f"vapid t={token}, k={self.public_key}"}


def generate_keys() -> tuple[str, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    pub = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return b64u(pub), b64u(key.private_numbers().private_value.to_bytes(32, "big"))


async def send(
    client: httpx.AsyncClient,
    vapid: Vapid,
    endpoint: str,
    p256dh: str,
    auth: str,
    payload: bytes,
    *,
    ttl: int = 300,
    urgency: str = "high",
    topic: str | None = None,
) -> int:
    """POST one encrypted message. Returns the push service's HTTP status
    (201/200 delivered to the service; 404/410 subscription gone)."""
    if not allowed_endpoint(endpoint):
        raise ValueError("endpoint not allowed")
    headers = {
        **vapid.headers(endpoint),
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
        "TTL": str(ttl),
        "Urgency": urgency,
    }
    if topic:
        headers["Topic"] = topic  # a newer message with the same topic replaces an undelivered one
    r = await client.post(endpoint, content=encrypt(payload, p256dh, auth), headers=headers)
    return r.status_code


if __name__ == "__main__":  # pragma: no cover - key generation helper
    pub, priv = generate_keys()
    print(f"VAPID_PUBLIC_KEY={pub}\nVAPID_PRIVATE_KEY={priv}\nVAPID_SUBJECT=mailto:you@example.com")
