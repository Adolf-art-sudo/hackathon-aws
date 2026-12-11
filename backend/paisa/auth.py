"""PIN login, signed session tokens and role checks (Feature 3).

- PINs are stored only as salted PBKDF2-SHA256 hashes (users table); plaintext PINs live in SSM, read by
  the deploy script when seeding users. The Lambda never sees them.
- Tokens: base64url(json payload) + "." + base64url(HMAC-SHA256(secret, payload)). Secret in SSM.
- Lockout: 5 wrong PINs -> locked for 5 minutes. Every attempt first *reserves* a slot with an atomic
  conditional counter, so parallel guesses can't exceed 5 before the lock lands.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time

import boto3

ROLES = ("owner", "helper")
PIN_RE = re.compile(r"^\d{4,6}$")
USER_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{1,30}$")
ITERATIONS = 200_000
TOKEN_TTL = 12 * 3600
MAX_FAILED = 5
LOCK_SECONDS = 5 * 60

_secret: bytes | None = None


def secret() -> bytes:
    global _secret
    if _secret is None:
        resp = boto3.client("ssm").get_parameter(Name=os.environ["TOKEN_SECRET_PARAM"], WithDecryption=True)
        _secret = resp["Parameter"]["Value"].encode()
    return _secret


# ---- PIN hashing --------------------------------------------------------------
def hash_pin(pin: str, salt: bytes | None = None, iterations: int = ITERATIONS) -> dict:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, iterations)
    return {"pin_hash": digest.hex(), "salt": salt.hex(), "iterations": iterations}


def verify_pin(pin: str, user: dict) -> bool:
    if not PIN_RE.match(pin or ""):
        return False
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(user["salt"]), int(user["iterations"]))
    return hmac.compare_digest(digest.hex(), user["pin_hash"])


# ---- tokens -------------------------------------------------------------------
def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def make_token(user: dict, now: float | None = None) -> tuple[str, int]:
    exp = int(now if now is not None else time.time()) + TOKEN_TTL
    payload = json.dumps({"sub": user["user_id"], "role": user["role"], "name": user["name"], "exp": exp},
                         separators=(",", ":")).encode()
    sig = hmac.new(secret(), payload, hashlib.sha256).digest()
    return f"{_b64(payload)}.{_b64(sig)}", exp


def read_token(token: str, now: float | None = None) -> dict | None:
    """Return the session {sub, role, name, exp} or None if missing, tampered or expired."""
    try:
        body, sig = token.split(".")
        payload = _unb64(body)
        if not hmac.compare_digest(_unb64(sig), hmac.new(secret(), payload, hashlib.sha256).digest()):
            return None
        session = json.loads(payload)
    except (ValueError, TypeError):
        return None
    if session.get("role") not in ROLES or not session.get("sub"):
        return None
    if int(session.get("exp", 0)) <= (now if now is not None else time.time()):
        return None
    return session


def session_from_event(event: dict) -> dict | None:
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    auth = headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return None
    return read_token(auth[7:].strip())


# ---- login --------------------------------------------------------------------
class Locked(Exception):
    def __init__(self, until: int):
        self.until = until


def login(store, user_id: str, pin: str, now: float | None = None) -> dict | None:
    """Returns {token, exp, user} on success, None on a wrong PIN / unknown user. Raises Locked."""
    now = int(now if now is not None else time.time())
    if not USER_ID_RE.match(user_id or ""):
        return None
    user = store.get_user(user_id)
    if not user:
        return None
    # Reserve an attempt: atomic, fails if locked or if 5 attempts are already in flight/failed.
    attempts = store.reserve_login_attempt(user_id, now, MAX_FAILED)
    if attempts is None:
        raise Locked(int((store.get_user(user_id) or {}).get("locked_until", now + LOCK_SECONDS)))
    if verify_pin(pin, user):
        store.reset_login_attempts(user_id)
        store.append_audit("LOGIN_OK", user_id, {"role": user["role"]})
        token, exp = make_token(user, now)
        return {"token": token, "exp": exp, "user": public_user(user)}
    store.append_audit("LOGIN_FAILED", user_id, {"attempt": attempts})
    if attempts >= MAX_FAILED:
        until = now + LOCK_SECONDS
        store.lock_user(user_id, until)
        store.append_audit("LOGIN_LOCKED", user_id, {"until": until})
        raise Locked(until)
    return None


def public_user(user: dict) -> dict:
    return {"user_id": user["user_id"], "name": user["name"], "role": user["role"]}
