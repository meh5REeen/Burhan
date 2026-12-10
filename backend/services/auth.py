"""Accounts: password hashing, session tokens, and the checks on sign-up input.

Passwords are hashed with scrypt (Python's standard library, no extra package): a random salt per user, and
memory-hard so a stolen table is slow to crack. Sessions are random tokens; the database keeps only their SHA-256,
so a copy of the database cannot be used to log in.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from typing import Optional

from backend.services import store

_N, _R, _P, _LEN = 2 ** 14, 8, 1, 32
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
MIN_PASSWORD = 8


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=_LEN)
    return f"scrypt${_N}${_R}${_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        expected = base64.b64decode(digest)
        got = hashlib.scrypt(password.encode("utf-8"), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                             dklen=len(expected))
        return hmac.compare_digest(got, expected)
    except (ValueError, TypeError):
        return False


# Spent on a login for an unknown email too, so the response time does not reveal which emails are registered.
_DUMMY_HASH = hash_password(secrets.token_hex(8))


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii", "ignore")).hexdigest()


def normalize_email(email: str) -> str:
    return email.strip()


def check_signup(name: str, email: str, password: str) -> Optional[str]:
    """The first problem with the sign-up input, as a sentence for the app, or None."""
    if not name.strip():
        return "Enter your name."
    if len(name.strip()) > 80:
        return "Keep your name under 80 characters."
    if not _EMAIL.match(email.strip()) or len(email.strip()) > 254:
        return "Enter a valid email address."
    if len(password) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters for your password."
    if len(password) > 200:
        return "Use a shorter password."
    return None


def start_session(user: dict, device_id: Optional[str]) -> dict:
    """A new token for this user on this phone. Documents made on the phone before logging in move to the user."""
    token = secrets.token_urlsafe(32)
    store.create_session(token_hash(token), user["id"], device_id)
    if device_id and device_id != "anonymous":
        store.claim_device_documents(user["id"], device_id)
    return {"token": token, "user": store.user_json(user)}


def sign_up(name: str, email: str, password: str, device_id: Optional[str]) -> Optional[dict]:
    """None when the email is already registered."""
    user = store.create_user(secrets.token_hex(12), name.strip(), normalize_email(email), hash_password(password))
    return None if user is None else start_session(user, device_id)


def log_in(email: str, password: str, device_id: Optional[str]) -> Optional[dict]:
    """None when the email is unknown or the password is wrong (the caller must not say which)."""
    user = store.user_by_email(normalize_email(email))
    if user is None:
        verify_password(password, _DUMMY_HASH)
        return None
    if not verify_password(password, user["password_hash"]):
        return None
    return start_session(user, device_id)


def user_for_token(token: str) -> Optional[dict]:
    return store.user_by_session(token_hash(token)) if token else None


def log_out(token: str) -> None:
    store.delete_session(token_hash(token))
