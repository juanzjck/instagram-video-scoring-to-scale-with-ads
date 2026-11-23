"""Offline tests for Admin User Management repository and endpoints (FEAT-009 / TASK-3-01 / TASK-3-02)."""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import auth
from app.auth import Role, User, CreateUserRequest, UpdateUserRequest
from app.main import app


def test_repository_crud_and_self_lockout():
    """Verify repository CRUD operations, password hashing, and admin self-lockout safeguards."""
    admin = auth.get_user_by_email("admin@partgram.ai")
    assert admin is not None
    admin_user = User(id=admin.id, email=admin.email, name=admin.name, role=admin.role)

    # 1. Create a new user
    req = CreateUserRequest(
        email="puma@puma.la",
        name="Puma Manager",
        role=Role.BRAND,
        brand_name="Puma",
        password="secretpassword",
    )
    new_user = auth.create_user(req)
    assert new_user.id.startswith("user_puma")
    assert new_user.email == "puma@puma.la"
    assert new_user.role == Role.BRAND
    assert new_user.brand_name == "Puma"
    assert auth.verify_password("secretpassword", new_user.password_hash)

    # Duplicate email should fail
    with pytest.raises(HTTPException) as exc_info:
        auth.create_user(req)
    assert exc_info.value.status_code == 400
    assert "already exists" in exc_info.value.detail

    # 2. Update user
    update_req = UpdateUserRequest(
        name="Puma Senior Manager",
        brand_name="Puma Latin America",
    )
    updated = auth.update_user(new_user.id, update_req, current_admin=admin_user)
    assert updated.name == "Puma Senior Manager"
    assert updated.brand_name == "Puma Latin America"

    # 3. Prevent Admin Self-Demotion
    demote_req = UpdateUserRequest(role=Role.BRAND)
    with pytest.raises(HTTPException) as exc_info:
        auth.update_user(admin.id, demote_req, current_admin=admin_user)
    assert exc_info.value.status_code == 400
    assert "cannot demote their own account" in exc_info.value.detail

    # 4. Prevent Admin Self-Deletion
    with pytest.raises(HTTPException) as exc_info:
        auth.delete_user(admin.id, current_admin=admin_user)
    assert exc_info.value.status_code == 400
    assert "cannot delete their own account" in exc_info.value.detail

    # 5. Delete non-admin user
    assert auth.delete_user(new_user.id, current_admin=admin_user) is True
    assert auth.get_user_by_id(new_user.id) is None


def test_admin_users_api_rbac_gating(unauth_client, brand_nike_client, admin_client):
    """Verify RBAC gating: 401 unauthenticated, 403 brand, 200 admin."""
    # 1. Unauthenticated -> 401
    res = unauth_client.get("/api/admin/users")
    assert res.status_code == 401

    res = unauth_client.post("/api/admin/users", json={"email": "hacker@test.com", "password": "pass"})
    assert res.status_code == 401

    # 2. Brand user -> 403 Forbidden
    res = brand_nike_client.get("/api/admin/users")
    assert res.status_code == 403

    res = brand_nike_client.post("/api/admin/users", json={"email": "newbrand@test.com", "password": "pass"})
    assert res.status_code == 403

    res = brand_nike_client.delete("/api/admin/users/user_nike")
    assert res.status_code == 403

    # 3. Admin user -> 200 OK
    res = admin_client.get("/api/admin/users")
    assert res.status_code == 200
    users = res.json()
    assert isinstance(users, list)
    assert len(users) >= 4
    # Ensure password hashes are never exposed in response
    for u in users:
        assert "password_hash" not in u
        assert "password" not in u
        assert "id" in u and "email" in u and "role" in u


def test_admin_create_update_delete_user_api(admin_client, unauth_client):
    """Verify admin can create, update, and delete users via REST endpoints."""
    # 1. Create user
    payload = {
        "email": "reebok@reebok.la",
        "name": "Reebok Manager",
        "role": "brand",
        "brand_name": "Reebok",
        "password": "reebokpassword",
    }
    res = admin_client.post("/api/admin/users", json=payload)
    assert res.status_code == 201
    created = res.json()
    user_id = created["id"]
    assert created["email"] == "reebok@reebok.la"
    assert created["brand_name"] == "Reebok"
    assert "password_hash" not in created

    # Newly created user can immediately authenticate via login
    login_res = unauth_client.post(
        "/api/auth/login",
        json={"email": "reebok@reebok.la", "password": "reebokpassword"},
    )
    assert login_res.status_code == 200
    token_data = login_res.json()
    assert "access_token" in token_data
    assert token_data["user"]["brand_name"] == "Reebok"

    # Also log in via handle / username
    handle = user_id.replace("user_", "")
    login_handle_res = unauth_client.post(
        "/api/auth/login",
        json={"username": handle, "password": "reebokpassword"},
    )
    assert login_handle_res.status_code == 200

    # 2. Update user
    update_res = admin_client.put(
        f"/api/admin/users/{user_id}",
        json={"name": "Reebok Global Director", "brand_name": "Reebok International"},
    )
    assert update_res.status_code == 200
    updated = update_res.json()
    assert updated["name"] == "Reebok Global Director"
    assert updated["brand_name"] == "Reebok International"

    # 3. Delete user
    del_res = admin_client.delete(f"/api/admin/users/{user_id}")
    assert del_res.status_code == 200
    assert del_res.json() == {"ok": True, "deleted": user_id}

    # Verify deleted user cannot log in
    failed_login = unauth_client.post(
        "/api/auth/login",
        json={"email": "reebok@reebok.la", "password": "reebokpassword"},
    )
    assert failed_login.status_code == 401


def test_admin_self_deletion_prevented(admin_client):
    """Verify admin cannot delete or demote their own account."""
    # Self-deletion attempt
    del_res = admin_client.delete("/api/admin/users/user_admin")
    assert del_res.status_code == 400
    assert "cannot delete their own account" in del_res.json()["detail"]

    # Self-demotion attempt
    demote_res = admin_client.put(
        "/api/admin/users/user_admin",
        json={"role": "brand"},
    )
    assert demote_res.status_code == 400
    assert "cannot demote their own account" in demote_res.json()["detail"]
