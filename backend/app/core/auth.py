"""Single-owner authentication, with credential verification at the Nginx gateway.

The gateway checks the existing htpasswd and proves the result with a private
deployment-only key. Legacy password verification is delegated to Nginx. After the owner changes
the password, a salted scrypt verifier in the private session database takes
precedence. Credentials and sessions never enter portfolio backups.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256, scrypt
from base64 import b64decode
from binascii import Error as Base64Error
from hmac import compare_digest
from pathlib import Path
import os
import re
import secrets
import sqlite3
import time
from typing import Callable
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

COOKIE_NAME = "__Host-portfolio-session"
WEEK = 7 * 24 * 3600
MONTH = 30 * 24 * 3600
RECENT_AUTH = 10 * 60
TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
PASSWORD_MIN = 12
PASSWORD_MAX = 128


def valid_new_password(value: object) -> bool:
    return isinstance(value, str) and PASSWORD_MIN <= len(value) <= PASSWORD_MAX and all(
        not (ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF) for c in value
    )


def password_digest(password: str, salt: bytes) -> bytes:
    return scrypt(password.encode("utf-8"), salt=salt, n=2**15, r=8, p=3, maxmem=64*1024*1024)


def basic_credentials(request: Request) -> tuple[str, str] | None:
    header = request.headers.get("Authorization", "")
    if not header.startswith("Basic ") or len(header) > 4096:
        return None
    try:
        user, password = b64decode(header[6:], validate=True).decode("utf-8").split(":", 1)
    except (ValueError, UnicodeError, Base64Error):
        return None
    if not user or len(user) > 256 or not password or len(password) > 512 or "\x00" in password:
        return None
    return user, password


@dataclass(frozen=True)
class AuthConfig:
    enabled: bool
    origin: str
    sessions_path: Path
    proxy_key: str

    @classmethod
    def from_settings(cls, settings):
        if not settings.auth_enabled:
            return cls(False, "", settings.auth_root / "sessions.sqlite3", "")
        public = urlsplit(str(settings.public_url or ""))
        if public.scheme != "https" or not public.hostname or public.username or public.password or public.path not in ("", "/"):
            raise RuntimeError("Authentication requires an exact HTTPS public origin.")
        origin = f"https://{public.netloc}"
        key = (settings.auth_root / "proxy.key").read_text(encoding="ascii").strip()
        if len(key) < 32:
            raise RuntimeError("Authentication proxy key is missing or invalid.")
        return cls(True, origin, settings.auth_root / "sessions.sqlite3", key)


@dataclass(frozen=True)
class Session:
    expires: int
    authenticated_at: int


class SessionStore:
    """Persistent, revocable sessions; only token digests are stored."""

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS sessions (
                digest TEXT PRIMARY KEY, expires INTEGER NOT NULL,
                authenticated_at INTEGER NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS owner_credential (
                id INTEGER PRIMARY KEY CHECK (id = 1), username TEXT NOT NULL,
                salt BLOB NOT NULL, verifier BLOB NOT NULL)""")
        if os.name != "nt":
            path.chmod(0o600)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def digest(token: str | None) -> str | None:
        if token is None or not TOKEN_PATTERN.fullmatch(token):
            return None
        return sha256(token.encode("ascii")).hexdigest()

    @staticmethod
    def _verified(db, credentials: tuple[str, str], legacy_user: str) -> bool:
        username, password = credentials
        row = db.execute("SELECT username, salt, verifier FROM owner_credential WHERE id=1").fetchone()
        if row is None:
            return bool(legacy_user and compare_digest(username.encode(), legacy_user.encode()))
        return compare_digest(username.encode(), row[0].encode()) and compare_digest(
            password_digest(password, row[1]), row[2])

    def create(self, now: int, lifetime: int, previous: str | None,
               credentials: tuple[str, str], legacy_user: str) -> str | None:
        token = secrets.token_urlsafe(32)
        digest = self.digest(token)
        previous_digest = self.digest(previous)
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if not self._verified(db, credentials, legacy_user):
                return None
            db.execute("DELETE FROM sessions WHERE expires <= ?", (now,))
            if previous_digest:
                db.execute("DELETE FROM sessions WHERE digest = ?", (previous_digest,))
            db.execute("INSERT INTO sessions VALUES (?, ?, ?)", (digest, now + lifetime, now))
        return token

    def set_password(self, db, username: str, password: str) -> None:
        salt = secrets.token_bytes(32)
        verifier = password_digest(password, salt)
        db.execute("INSERT INTO owner_credential VALUES (1, ?, ?, ?) "
                   "ON CONFLICT(id) DO UPDATE SET username=excluded.username, salt=excluded.salt, verifier=excluded.verifier",
                   (username, salt, verifier))
        db.execute("DELETE FROM sessions")

    def change_password(self, token: str | None, now: int, credentials: tuple[str, str],
                        legacy_user: str, new_password: str) -> str:
        digest = self.digest(token)
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            found = db.execute("SELECT 1 FROM sessions WHERE digest=? AND expires>?", (digest, now)).fetchone()
            if not found:
                return "expired"
            if not self._verified(db, credentials, legacy_user):
                return "invalid"
            if compare_digest(credentials[1].encode(), new_password.encode()):
                return "same"
            self.set_password(db, credentials[0], new_password)
            return "changed"

    def reset_password(self, username: str, password: str) -> None:
        if not username or ":" in username or len(username) > 256 or not valid_new_password(password):
            raise ValueError("Invalid username or password.")
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT username FROM owner_credential WHERE id=1").fetchone()
            if existing and existing[0] != username:
                raise ValueError("The existing owner cannot be renamed.")
            self.set_password(db, username, password)

    def find(self, token: str | None, now: int) -> Session | None:
        digest = self.digest(token)
        if digest is None:
            return None
        with self.connection() as db:
            row = db.execute("SELECT expires, authenticated_at FROM sessions WHERE digest = ? AND expires > ?",
                             (digest, now)).fetchone()
        return Session(*row) if row else None

    def revoke(self, token: str | None) -> None:
        digest = self.digest(token)
        if digest:
            with self.connection() as db:
                db.execute("DELETE FROM sessions WHERE digest = ?", (digest,))

    def reauthenticate(self, token: str | None, now: int, credentials: tuple[str, str],
                       legacy_user: str) -> str:
        digest = self.digest(token)
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if not self._verified(db, credentials, legacy_user):
                return "invalid"
            cursor = db.execute("UPDATE sessions SET authenticated_at=? WHERE digest=? AND expires > ?",
                                (now, digest, now))
            return "verified" if cursor.rowcount == 1 else "expired"


class LoginRequest(BaseModel):
    remember: bool = False


def error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"detail": {"code": code, "message": message}}, status_code=status,
                        headers={"Cache-Control": "no-store"})


def recent_auth_required(path: str, method: str) -> bool:
    if path.startswith("/api/backups/"):
        return ((method == "POST" and path in {"/api/backups/restore", "/api/backups/export"})
                or (method == "DELETE" and path.startswith("/api/backups/safety/"))
                or (method == "GET" and path.endswith("/download")))
    return (method not in SAFE_METHODS and
            (path.startswith("/api/settings/providers/") or path.startswith("/api/settings/email")
             or path == "/api/email/digest"))


def install_auth(app: FastAPI, config: AuthConfig,
                 now: Callable[[], int] = lambda: int(time.time())) -> None:
    if config.enabled:
        if len(config.proxy_key) < 32 or not config.origin.startswith("https://"):
            raise RuntimeError("Invalid authentication configuration.")
        store = SessionStore(config.sessions_path)
    else:
        store = None

    def token(request: Request) -> str | None:
        return request.cookies.get(COOKIE_NAME)

    def gateway_credentials(request: Request) -> tuple[tuple[str, str], str] | None:
        received = request.headers.get("X-Portfolio-Login-Proof", "")
        if not compare_digest(received.encode("utf-8"), config.proxy_key.encode("ascii")):
            return None
        credentials = basic_credentials(request)
        if credentials is None:
            return None
        legacy_user = request.headers.get("X-Portfolio-Verified-User", "")
        return credentials, legacy_user

    async def session(request: Request) -> Session | None:
        return await run_in_threadpool(store.find, token(request), now()) if store else None

    @app.middleware("http")
    async def require_session(request: Request, call_next):
        if not config.enabled:
            return await call_next(request)
        path, method = request.url.path, request.method
        if method not in SAFE_METHODS and request.headers.get("Origin") != config.origin:
            return error(403, "ORIGIN_REJECTED", "仅接受本网站发起的请求。")
        public = {("GET", "/api/health"), ("GET", "/api/auth/session"),
                  ("GET", "/api/auth/verify"), ("POST", "/api/auth/login"),
                  ("POST", "/api/auth/logout")}
        if (method, path) not in public:
            current = await session(request)
            if current is None:
                return error(401, "AUTH_REQUIRED", "请先登录。")
            if recent_auth_required(path, method) and current.authenticated_at + RECENT_AUTH <= now():
                return error(403, "REAUTH_REQUIRED", "此操作需要重新验证身份。")
        response = await call_next(request)
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/auth/session")
    async def auth_session(request: Request):
        if not config.enabled:
            return {"enabled": False, "authenticated": True}
        found = await session(request)
        return {"enabled": True, "authenticated": found is not None,
                "expires_at": found.expires if found else None, "public_origin": config.origin}

    @app.get("/api/auth/verify", include_in_schema=False)
    async def auth_verify(request: Request):
        # Nginx's auth_request must fail closed even if the app is misconfigured.
        if not config.enabled:
            return Response(status_code=503)
        return Response(status_code=204 if await session(request) else 401)

    @app.post("/api/auth/login")
    async def auth_login(request: Request, payload: LoginRequest):
        if not config.enabled:
            return error(503, "AUTH_UNAVAILABLE", "登录服务暂不可用。")
        checked = gateway_credentials(request)
        if not checked:
            return error(403, "INVALID_CREDENTIALS", "用户名或密码不正确。")
        lifetime = MONTH if payload.remember else WEEK
        moment = now()
        issued = await run_in_threadpool(store.create, moment, lifetime, token(request), *checked)
        if not issued:
            return error(403, "INVALID_CREDENTIALS", "用户名或密码不正确。")
        response = JSONResponse({"enabled": True, "authenticated": True,
                                 "expires_at": moment + lifetime, "public_origin": config.origin})
        response.set_cookie(COOKIE_NAME, issued, max_age=lifetime, path="/",
                            secure=True, httponly=True, samesite="strict")
        return response

    @app.post("/api/auth/logout", status_code=204)
    async def auth_logout(request: Request):
        if store:
            await run_in_threadpool(store.revoke, token(request))
        response = Response(status_code=204)
        response.delete_cookie(COOKIE_NAME, path="/", secure=True, httponly=True, samesite="strict")
        return response

    @app.post("/api/auth/reauthenticate")
    async def auth_reauthenticate(request: Request):
        if not config.enabled:
            return error(503, "AUTH_UNAVAILABLE", "登录服务暂不可用。")
        checked = gateway_credentials(request)
        if not checked:
            return error(403, "INVALID_CREDENTIALS", "用户名或密码不正确。")
        result = await run_in_threadpool(store.reauthenticate, token(request), now(), *checked)
        if result == "invalid":
            return error(403, "INVALID_CREDENTIALS", "用户名或密码不正确。")
        if result != "verified":
            return error(401, "AUTH_REQUIRED", "登录已过期。")
        return {"verified": True}

    @app.post("/api/auth/password")
    async def auth_change_password(request: Request):
        if not config.enabled:
            return error(503, "AUTH_UNAVAILABLE", "登录与身份不可用。")
        checked = gateway_credentials(request)
        if not checked:
            return error(403, "INVALID_CREDENTIALS", "当前密码不正确。")
        try:
            raw = await request.body()
            if len(raw) > 4096:
                raise ValueError()
            payload = await request.json()
            new = payload.get("new_password") if isinstance(payload, dict) else None
            confirm = payload.get("confirm_password") if isinstance(payload, dict) else None
            if not valid_new_password(new) or new != confirm:
                raise ValueError()
        except (ValueError, UnicodeError):
            return error(400, "INVALID_PASSWORD", "新密码需为 12–128 个字符，且两次输入一致。")
        result = await run_in_threadpool(store.change_password, token(request), now(), *checked, new)
        if result == "invalid":
            return error(403, "INVALID_CREDENTIALS", "当前密码不正确。")
        if result == "expired":
            return error(401, "AUTH_REQUIRED", "登录已过期。")
        if result == "same":
            return error(400, "INVALID_PASSWORD", "新密码不能与当前密码相同。")
        response = Response(status_code=204)
        response.delete_cookie(COOKIE_NAME, path="/", secure=True, httponly=True, samesite="strict")
        return response


def main():
    """NAS administrator recovery; interactive, no credentials in command arguments."""
    import argparse
    import sys
    from getpass import getpass
    from app.core.config import get_settings
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["reset-password"])
    parser.add_argument("username")
    args = parser.parse_args()
    config = AuthConfig.from_settings(get_settings())
    if not config.enabled:
        raise SystemExit("Authentication is disabled.")
    if not sys.stdin.isatty():
        raise SystemExit("Password recovery requires an interactive terminal.")
    password = getpass("New website password: ")
    if password != getpass("Confirm new website password: "):
        raise SystemExit("Passwords do not match.")
    SessionStore(config.sessions_path).reset_password(args.username, password)
    print("Website password changed; all sessions revoked.")


if __name__ == "__main__":
    main()
