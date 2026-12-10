"""Sign up, log in, log out. The app sends the returned token as 'Authorization: Bearer <token>' on every call."""
import threading
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from backend.api.dependencies import bearer_token, current_user, device_id
from backend.services import auth, store

router = APIRouter(prefix="/api/v1/auth", tags=["Accounts"])


class SignUpBody(BaseModel):
    name: str
    email: str
    password: str


class LogInBody(BaseModel):
    email: str
    password: str


# Failed log-ins per email and per client address: after this many in the window, wait before trying again.
_MAX_FAILS, _WINDOW = 10, 15 * 60
_fails: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()


def _blocked(keys: list[str]) -> bool:
    now = time.monotonic()
    with _lock:
        for k in keys:
            q = _fails[k]
            while q and now - q[0] > _WINDOW:
                q.popleft()
            if len(q) >= _MAX_FAILS:
                return True
    return False


def _failed(keys: list[str]) -> None:
    with _lock:
        for k in keys:
            _fails[k].append(time.monotonic())


@router.post("/signup", status_code=201, summary="Create an account and log in")
def sign_up(body: SignUpBody, device: str = Depends(device_id)):
    problem = auth.check_signup(body.name, body.email, body.password)
    if problem:
        raise HTTPException(400, problem)
    session = auth.sign_up(body.name, body.email, body.password, device)
    if session is None:
        raise HTTPException(409, "An account with this email already exists. Log in instead.")
    return session


@router.post("/login", summary="Log in with email and password")
def log_in(body: LogInBody, request: Request, device: str = Depends(device_id)):
    keys = ["email:" + body.email.strip().lower(), "ip:" + (request.client.host if request.client else "?")]
    if _blocked(keys):
        raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
    session = auth.log_in(body.email, body.password, device)
    if session is None:
        _failed(keys)
        raise HTTPException(401, "That email and password don't match. Try again.")
    return session


@router.get("/me", summary="The logged-in user")
def me(user: dict = Depends(current_user)):
    return store.user_json(user)


@router.post("/logout", status_code=204, summary="Log out this phone")
def log_out(token: str = Depends(bearer_token)):
    auth.log_out(token)
