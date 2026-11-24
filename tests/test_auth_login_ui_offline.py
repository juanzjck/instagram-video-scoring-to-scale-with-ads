"""Offline tests for Interactive Login Gateway & Session Logout (FEAT-008 / TASK-3-01 / TASK-3-03)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.auth import Role, User
from app.main import app


def test_resolve_user_by_handle_and_email():
    """Verify resolve_user handles emails, IDs, shorthand handles, and prefixes case-insensitively."""
    # 1. By exact email
    u1 = auth.resolve_user("admin@partgram.ai")
    assert u1 is not None and u1.id == "user_admin" and u1.role == Role.ADMIN

    # Case insensitive email
    u1_case = auth.resolve_user("ADMIN@PartGram.ai ")
    assert u1_case is not None and u1_case.id == "user_admin"

    # 2. By user ID
    u2 = auth.resolve_user("user_nike")
    assert u2 is not None and u2.email == "brand@nike.la"

    # 3. By handle prefix without user_
    u3 = auth.resolve_user("nike")
    assert u3 is not None and u3.id == "user_nike"

    u4 = auth.resolve_user("adidas")
    assert u4 is not None and u4.id == "user_adidas"

    # 4. By email prefix
    u5 = auth.resolve_user("admin")
    assert u5 is not None and u5.id == "user_admin"

    # 5. Non-existent returns None
    assert auth.resolve_user("nonexistent_user") is None
    assert auth.resolve_user("") is None
    assert auth.resolve_user(None) is None


def test_authenticate_user_with_shorthand():
    """Verify authenticate_user verifies password with handle as well as email."""
    # Shorthand handle
    admin = auth.authenticate_user("admin", "partgram123")
    assert admin is not None
    assert admin.role == Role.ADMIN

    nike = auth.authenticate_user("nike", "partgram123")
    assert nike is not None
    assert nike.brand_name == "Nike"

    # Bad password
    assert auth.authenticate_user("admin", "wrongpass") is None
    # Unknown handle
    assert auth.authenticate_user("ghost", "partgram123") is None


def test_login_modal_and_logout_ui_elements():
    """Verify HTML and JS contain modal dialog, form inputs, demo chips, and logout button."""
    from pathlib import Path
    static_dir = Path(__file__).resolve().parent.parent / "app" / "static"
    html = (static_dir / "index.html").read_text(encoding="utf-8")
    js = (static_dir / "app.js").read_text(encoding="utf-8")

    # Modal and form elements in HTML
    assert 'id="login-modal"' in html
    assert 'id="login-form"' in html
    assert 'id="login-ident"' in html
    assert 'id="login-pw"' in html
    assert 'id="login-error"' in html
    assert 'id="btn-login-submit"' in html
    assert 'id="btn-logout"' in html

    # Security verification: demo chips and hardcoded credentials must NOT be exposed
    assert 'class="demo-chips"' not in html
    assert 'Quick fill' not in html
    assert 'partgram123' not in js

    # JS wires login, logout, and token storage
    assert "handleLogin" in js
    assert "btnLogout" in js
    assert "partgram_token" in js
    assert "updateRoleUI" in js


def test_api_login_shorthand_and_email(unauth_client):
    """Verify /api/auth/login works with both email and shorthand username."""
    # 1. Login with shorthand username 'admin'
    res = unauth_client.post("/api/auth/login", json={"username": "admin", "password": "partgram123"})
    assert res.status_code == 200
    data = res.json()
    assert "access_token" in data
    assert data["user"]["role"] == "admin"

    # 2. Login with email
    res = unauth_client.post("/api/auth/login", json={"email": "brand@nike.la", "password": "partgram123"})
    assert res.status_code == 200
    data = res.json()
    assert data["user"]["brand_name"] == "Nike"

    # 3. Login with handle 'nike'
    res = unauth_client.post("/api/auth/login", json={"username": "nike", "password": "partgram123"})
    assert res.status_code == 200
    assert res.json()["user"]["brand_name"] == "Nike"

    # 4. Invalid credentials
    res = unauth_client.post("/api/auth/login", json={"username": "admin", "password": "wrongpassword"})
    assert res.status_code == 401
    assert "Invalid email or password" in res.json()["detail"]

    # 5. Unknown user
    res = unauth_client.post("/api/auth/login", json={"username": "nonexistent", "password": "partgram123"})
    assert res.status_code == 401
