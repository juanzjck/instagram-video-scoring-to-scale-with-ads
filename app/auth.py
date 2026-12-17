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

from . import config, store

USERS_FILE = config.ROOT / "data" / "users.json"
DEFAULT_JWT_SECRET = "partgram-secret-demo-token-key-2026"   # public (it is in the source): local development only


def _jwt_secret() -> bytes:
    """JWT_SECRET from the environment; blank counts as unset, so a token is never signed with an empty key."""
    value = os.environ.get("JWT_SECRET") or ""
    return (value if value.strip() else DEFAULT_JWT_SECRET).encode("utf-8")


JWT_SECRET = _jwt_secret()


def check_jwt_secret() -> None:
    """With REQUIRE_JWT_SECRET=1 (the Docker stack) refuse to start on a missing or public secret (SEC-001)."""
    if (os.environ.get("REQUIRE_JWT_SECRET") or "").strip().lower() in ("1", "true", "yes") \
            and JWT_SECRET.strip() == DEFAULT_JWT_SECRET.encode("utf-8"):
        raise RuntimeError("JWT_SECRET is missing or is the public default. Set a random value "
                           "(python -c 'import secrets; print(secrets.token_urlsafe(48))') and start again.")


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
    email: Optional[str] = None
    username: Optional[str] = None
    password: str

    @property
    def identifier(self) -> str:
        return (self.username or self.email or "").strip()


class CreateUserRequest(BaseModel):
    email: str
    name: str = ""
    role: Role = Role.BRAND
    brand_name: Optional[str] = None
    password: str


class UpdateUserRequest(BaseModel):
    name: Optional[str] = None
    role: Optional[Role] = None
    brand_name: Optional[str] = None
    password: Optional[str] = None


class AdminUserResponse(BaseModel):
    id: str
    email: str
    name: str = ""
    role: Role
    brand_name: Optional[str] = None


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
# Signed media links (SEC-005)
# ---------------------------------------------------------------------------
# <img> and <video> cannot send the Authorization header, so a payload the caller was allowed to read carries links that
# open one file of one session for 12 to 13 hours. Rounded to the hour, so a redrawn page reuses the browser's cache.

MEDIA_LINK_HOURS = 12


def _media_signature(path: str, session_id: str, expires: int) -> str:
    message = json.dumps(["media-link", path, session_id, expires]).encode("utf-8")
    return hmac.new(JWT_SECRET, message, hashlib.sha256).hexdigest()


def sign_media_url(url: Optional[str], session_id: Optional[str]) -> Optional[str]:
    """`url` with a signature for this path in this session; unchanged when there is no url or no session."""
    if not url or not session_id:
        return url
    path, _, query = url.partition("?")
    expires = (int(time.time()) // 3600 + MEDIA_LINK_HOURS + 1) * 3600
    signed = f"sid={session_id}&exp={expires}&sig={_media_signature(path, session_id, expires)}"
    return f"{path}?{query}&{signed}" if query else f"{path}?{signed}"


def media_signature_ok(path: str, session_id: str, expires: int, signature: str) -> bool:
    good = hmac.compare_digest(_media_signature(path, session_id, expires).encode(), signature.encode("utf-8"))
    return good and time.time() < expires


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
    """Load users from Postgres when configured, else from data/users.json or the default seeds.

    With Postgres there is no fallback: an outage answers 503 and an empty table means no users, so a failing
    database can never switch on the seed accounts, whose password is public."""
    if store.enabled():
        try:
            return [UserInDB(**u) for u in store.load_users()]
        except Exception as e:
            raise _users_unavailable() from e
    if USERS_FILE.exists():
        try:
            data = json.loads(USERS_FILE.read_text(encoding="utf-8"))
            raw_users = data.get("users", [])
            return [UserInDB(**u) for u in raw_users]
        except Exception:
            pass
    return [UserInDB(**u) for u in _DEFAULT_SEED_USERS]


def _users_unavailable() -> HTTPException:
    return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="User accounts are not available now")


def save_users(users: List[UserInDB]) -> None:
    """Persist the user list: to Postgres when configured (one transaction), else to data/users.json atomically."""
    if store.enabled():
        try:
            store.save_users([u.model_dump(mode="json") for u in users])
        except Exception as e:
            raise _users_unavailable() from e
        return
    USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "users": [
            u.model_dump() if hasattr(u, "model_dump") else u.dict()
            for u in users
        ]
    }
    tmp_path = USERS_FILE.with_suffix(f".tmp.{os.getpid()}")
    tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp_path.replace(USERS_FILE)


def resolve_user(identifier: str) -> Optional[UserInDB]:
    """Resolve a user by shorthand handle, user ID, or email address (case-insensitive)."""
    if not identifier:
        return None
    ident = identifier.strip().lower()
    users = load_users()

    # 1. Exact match on email
    for u in users:
        if u.email.strip().lower() == ident:
            return u

    # 2. Exact match on user ID
    for u in users:
        if u.id.strip().lower() == ident:
            return u

    # 3. Match user ID without 'user_' prefix (e.g. 'admin' -> 'user_admin', 'nike' -> 'user_nike')
    for u in users:
        uid = u.id.strip().lower()
        if uid.startswith("user_") and uid[5:] == ident:
            return u

    # 4. Match email prefix before '@' (e.g. 'admin' -> 'admin@partgram.ai')
    for u in users:
        prefix = u.email.strip().lower().split("@")[0]
        if prefix == ident:
            return u

    return None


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


def create_user(req: CreateUserRequest) -> UserInDB:
    """Create a new user account, hash their password, and save to users.json."""
    email_clean = req.email.strip().lower()
    if not email_clean or "@" not in email_clean:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A valid email address is required",
        )
    if not req.password or len(req.password.strip()) < 4:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 4 characters long",
        )

    users = load_users()
    for u in users:
        if u.email.strip().lower() == email_clean:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"User with email '{req.email}' already exists",
            )

    prefix = email_clean.split("@")[0].replace(".", "_").replace("-", "_")
    cand_id = f"user_{prefix}"
    if any(u.id == cand_id for u in users):
        cand_id = f"user_{prefix}_{uuid.uuid4().hex[:6]}"

    new_user = UserInDB(
        id=cand_id,
        email=email_clean,
        name=req.name.strip() if req.name else prefix.capitalize(),
        role=req.role,
        brand_name=req.brand_name.strip() if req.brand_name else None,
        password_hash=hash_password(req.password.strip()),
    )
    users.append(new_user)
    save_users(users)
    return new_user


def update_user(user_id: str, req: UpdateUserRequest, current_admin: Optional[User] = None) -> UserInDB:
    """Update user profile or role. Blocks self-demotion if current_admin is demoting self."""
    users = load_users()
    target_idx = None
    for idx, u in enumerate(users):
        if u.id == user_id:
            target_idx = idx
            break

    if target_idx is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User '{user_id}' not found",
        )

    target_user = users[target_idx]

    # Self-demotion check
    if current_admin and current_admin.id == user_id:
        if req.role is not None and req.role != Role.ADMIN:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Administrators cannot demote their own account",
            )

    updated_name = req.name.strip() if req.name is not None else target_user.name
    updated_role = req.role if req.role is not None else target_user.role
    updated_brand = req.brand_name if req.brand_name is not None else target_user.brand_name
    updated_hash = (
        hash_password(req.password.strip())
        if req.password and req.password.strip()
        else target_user.password_hash
    )

    updated_user = UserInDB(
        id=target_user.id,
        email=target_user.email,
        name=updated_name,
        role=updated_role,
        brand_name=updated_brand,
        password_hash=updated_hash,
    )
    users[target_idx] = updated_user
    save_users(users)
    return updated_user


def delete_user(user_id: str, current_admin: Optional[User] = None) -> bool:
    """Delete a user account. Blocks self-deletion if current_admin is deleting self."""
    if current_admin and current_admin.id == user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot delete their own account",
        )

    users = load_users()
    target_idx = None
    for idx, u in enumerate(users):
        if u.id == user_id:
            target_idx = idx
            break

    if target_idx is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User '{user_id}' not found",
        )

    users.pop(target_idx)
    save_users(users)
    return True


def authenticate_user(identifier: str, password: str) -> Optional[User]:
    user_db = resolve_user(identifier)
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
        # The stored account decides, never the token's own claims: a deleted user is out at once, a changed role
        # counts at once, and a blind review link's token is not a login (SEC-002).
        user_db = get_user_by_id(uid)
        if not user_db:
            return None
        return User(
            id=user_db.id,
            email=user_db.email,
            name=user_db.name,
            role=user_db.role,
            brand_name=user_db.brand_name,
        )
    except HTTPException:                                    # user storage is down: say so, not "invalid token"
        raise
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
