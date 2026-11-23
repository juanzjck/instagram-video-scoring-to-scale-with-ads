"""Authentication, Role-Based Access Control (RBAC), and JWT token management.

Provides User/Role models, PBKDF2 password hashing, offline HMAC-SHA256 JWT tokens,
user storage, and FastAPI dependencies (get_current_user, require_role).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
import uuid
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel, Field

from . import config

USERS_FILE = config.ROOT / "data" / "users.json"
JWT_SECRET = os.environ.get("JWT_SECRET", "partgram-secret-demo-token-key-2026").encode("utf-8")
JWT_ALGORITHM = "HS256"
DEFAULT_EXPIRATION_SECONDS = 86400 * 7  # 7 days


class Role(str, Enum):
    ADMIN = "admin"
    BRAND = "brand"
    TESTER = "tester"


class User(BaseModel):
    id: str
    email: str
    name: str = ""
    role: Role
    brand_name: Optional[str] = None


class UserInDB(User):
    password_hash: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: User


class LoginRequest(BaseModel):
    email: str
    password: str


# ---------------------------------------------------------------------------
# Password hashing (PBKDF2-HMAC-SHA256)
# ---------------------------------------------------------------------------

def hash_password(password: str, salt: Optional[str] = None) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256."""
    if not salt:
        salt = base64.b64encode(os.urandom(16)).decode("utf-8").rstrip("=")
    key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100000)
    return f"{salt}:{key.hex()}"


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plain password against salt:hex_hash."""
    if ":" not in password_hash:
        return False
    salt, expected_hex = password_hash.split(":", 1)
    key = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), 100000)
    return hmac.compare_digest(key.hex(), expected_hex)


# ---------------------------------------------------------------------------
# Lightweight Offline JWT Implementation (HS256)
# ---------------------------------------------------------------------------

def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("utf-8").rstrip("=")


def _b64url_decode(s: str) -> bytes:
    padding = 4 - (len(s) % 4)
    if padding and padding != 4:
        s += "=" * padding
    return base64.urlsafe_b64decode(s.encode("utf-8"))


def create_access_token(
    user: User,
    expires_in_seconds: int = DEFAULT_EXPIRATION_SECONDS,
    extra_claims: Optional[Dict[str, Any]] = None,
) -> str:
    """Create a signed HS256 JWT access token."""
    now = int(time.time())
    header = {"alg": JWT_ALGORITHM, "typ": "JWT"}
    payload: Dict[str, Any] = {
        "sub": user.id,
        "email": user.email,
        "role": user.role.value if isinstance(user.role, Role) else str(user.role),
        "name": user.name,
        "brand_name": user.brand_name,
        "iat": now,
        "exp": now + expires_in_seconds,
    }
    if extra_claims:
        payload.update(extra_claims)

    header_bytes = json.dumps(header, separators=(",", ":")).encode("utf-8")
    payload_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")

    signing_input = f"{_b64url_encode(header_bytes)}.{_b64url_encode(payload_bytes)}".encode("utf-8")
    signature = hmac.new(JWT_SECRET, signing_input, hashlib.sha256).digest()

    return f"{signing_input.decode('utf-8')}.{_b64url_encode(signature)}"


def decode_access_token(token: str) -> Dict[str, Any]:
    """Decode and verify a signed HS256 JWT token. Raises ValueError on error."""
    if not token or token.count(".") != 2:
        raise ValueError("Invalid token format")

    parts = token.split(".")
    signing_input = f"{parts[0]}.{parts[1]}".encode("utf-8")
    expected_sig = hmac.new(JWT_SECRET, signing_input, hashlib.sha256).digest()

    try:
        given_sig = _b64url_decode(parts[2])
    except Exception as e:
        raise ValueError(f"Invalid signature encoding: {e}") from e

    if not hmac.compare_digest(expected_sig, given_sig):
        raise ValueError("Invalid token signature")

    try:
        payload_json = _b64url_decode(parts[1]).decode("utf-8")
        payload = json.loads(payload_json)
    except Exception as e:
        raise ValueError(f"Malformed token payload: {e}") from e

    exp = payload.get("exp")
    if exp is not None and time.time() > exp:
        raise ValueError("Token has expired")

    return payload


def create_review_token(
    session_id: str,
    reviewer_name: str = "guest_tester",
    expires_in_seconds: int = 86400 * 7,
) -> str:
    """Create a signed JWT review token for external testers doing blind manual review."""
    now = int(time.time())
    header = {"alg": JWT_ALGORITHM, "typ": "JWT"}
    payload = {
        "sub": f"tester_{uuid.uuid4().hex[:8]}",
        "email": f"{reviewer_name.lower().replace(' ', '_')}@tester.partgram.ai",
        "role": Role.TESTER.value,
        "name": reviewer_name,
        "session_id": session_id,
        "mode": "blind",
        "iat": now,
        "exp": now + expires_in_seconds,
    }
    header_bytes = json.dumps(header, separators=(",", ":")).encode("utf-8")
    payload_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    signing_input = f"{_b64url_encode(header_bytes)}.{_b64url_encode(payload_bytes)}".encode("utf-8")
    signature = hmac.new(JWT_SECRET, signing_input, hashlib.sha256).digest()
    return f"{signing_input.decode('utf-8')}.{_b64url_encode(signature)}"


def decode_review_token(token: str) -> Dict[str, Any]:
    """Decode and verify a review token. Validates expiration and role."""
    payload = decode_access_token(token)
    if payload.get("role") != Role.TESTER.value or not payload.get("session_id"):
        raise ValueError("Invalid review token")
    return payload


# ---------------------------------------------------------------------------
# User Repository
# ---------------------------------------------------------------------------

_DEFAULT_SEED_USERS = [
    {
        "id": "user_admin",
        "email": "admin@partgram.ai",
        "name": "System Administrator",
        "role": "admin",
        "brand_name": None,
        "password_hash": "partgram_seed_salt:0912e3c48606aa2292faaeaa5fcdee6ffcd11e33ffcf8defc947f6825778a230",
    },
    {
        "id": "user_nike",
        "email": "brand@nike.la",
        "name": "Nike Brand Manager",
        "role": "brand",
        "brand_name": "Nike",
        "password_hash": "partgram_seed_salt:0912e3c48606aa2292faaeaa5fcdee6ffcd11e33ffcf8defc947f6825778a230",
    },
    {
        "id": "user_adidas",
        "email": "brand@adidas.la",
        "name": "Adidas Brand Manager",
        "role": "brand",
        "brand_name": "Adidas",
        "password_hash": "partgram_seed_salt:0912e3c48606aa2292faaeaa5fcdee6ffcd11e33ffcf8defc947f6825778a230",
    },
    {
        "id": "user_brand",
        "email": "brand@partgram.ai",
        "name": "Demo Brand User",
        "role": "brand",
        "brand_name": "PartGram Demo",
        "password_hash": "partgram_seed_salt:0912e3c48606aa2292faaeaa5fcdee6ffcd11e33ffcf8defc947f6825778a230",
    },
]


def load_users() -> List[UserInDB]:
    """Load users from data/users.json or return default seeds."""
    if USERS_FILE.exists():
        try:
            data = json.loads(USERS_FILE.read_text(encoding="utf-8"))
            raw_users = data.get("users", [])
            return [UserInDB(**u) for u in raw_users]
        except Exception:
            pass
    return [UserInDB(**u) for u in _DEFAULT_SEED_USERS]


def get_user_by_email(email: str) -> Optional[UserInDB]:
    email_clean = email.strip().lower()
    for u in load_users():
        if u.email.strip().lower() == email_clean:
            return u
    return None


def get_user_by_id(user_id: str) -> Optional[UserInDB]:
    for u in load_users():
        if u.id == user_id:
            return u
    return None


def authenticate_user(email: str, password: str) -> Optional[User]:
    user_db = get_user_by_email(email)
    if not user_db:
        return None
    if not verify_password(password, user_db.password_hash):
        return None
    return User(
        id=user_db.id,
        email=user_db.email,
        name=user_db.name,
        role=user_db.role,
        brand_name=user_db.brand_name,
    )


# ---------------------------------------------------------------------------
# FastAPI Security Dependencies
# ---------------------------------------------------------------------------

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token", auto_error=False)


def get_current_user_optional(token: Optional[str] = Depends(oauth2_scheme)) -> Optional[User]:
    """Return the User if valid Bearer token provided, otherwise None."""
    if not token:
        return None
    try:
        payload = decode_access_token(token)
        uid = payload.get("sub")
        if not uid:
            return None
        user_db = get_user_by_id(uid)
        if user_db:
            return User(
                id=user_db.id,
                email=user_db.email,
                name=user_db.name,
                role=user_db.role,
                brand_name=user_db.brand_name,
            )
        # Fallback to claims in token if user not found in file
        return User(
            id=uid,
            email=payload.get("email", ""),
            name=payload.get("name", ""),
            role=Role(payload.get("role", "brand")),
            brand_name=payload.get("brand_name"),
        )
    except Exception:
        return None


def get_current_user(token: Optional[str] = Depends(oauth2_scheme)) -> User:
    """Dependency that strictly requires an authenticated User. Raises 401 if missing/invalid."""
    user = get_current_user_optional(token)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_role(required_role: Role) -> Callable[[User], User]:
    """Dependency factory checking that current_user has the required role.

    Admin users satisfy any role check.
    """
    def _role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role == Role.ADMIN:
            return current_user
        if current_user.role != required_role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Forbidden: role '{required_role.value}' required, current role is '{current_user.role.value}'",
            )
        return current_user

    return _role_checker


require_admin = require_role(Role.ADMIN)
require_brand = require_role(Role.BRAND)
