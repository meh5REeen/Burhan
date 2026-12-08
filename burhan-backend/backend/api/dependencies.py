import re
from typing import Optional

from fastapi import Header, HTTPException

from backend.config import get_settings

_DEVICE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def device_id(x_device_id: Optional[str] = Header(default=None, alias="X-Device-Id")) -> str:
    """Anonymous installation id from the app. Documents are only visible to the device that created them."""
    if x_device_id is None:
        return "anonymous"
    if not _DEVICE_RE.match(x_device_id):
        raise HTTPException(400, "X-Device-Id must be 1-64 letters, digits, '-' or '_'.")
    return x_device_id


def max_upload_bytes() -> int:
    return get_settings().MAX_UPLOAD_MB * 1024 * 1024


def bearer_token(authorization: Optional[str] = Header(default=None)) -> str:
    """The session token from 'Authorization: Bearer <token>'."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Log in to continue.", headers={"WWW-Authenticate": "Bearer"})
    return authorization[7:].strip()


def current_user(authorization: Optional[str] = Header(default=None)) -> dict:
    """The logged-in user; 401 when the token is missing, unknown or logged out."""
    from backend.services import auth
    user = auth.user_for_token(bearer_token(authorization))
    if user is None:
        raise HTTPException(401, "Your session has ended. Log in again.", headers={"WWW-Authenticate": "Bearer"})
    return user


def owner_id(authorization: Optional[str] = Header(default=None)) -> str:
    """Documents belong to the logged-in user."""
    return current_user(authorization)["id"]
