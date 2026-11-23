"""Offline tests for Admin-mandated production prompt configuration (TASK-2-01 / FEAT-004)."""

import pytest
from app import auth, prompt_versions as pv


@pytest.fixture
def admin_headers():
    admin = auth.get_user_by_email("admin@partgram.ai")
    token = auth.create_access_token(admin)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def brand_headers():
    brand = auth.get_user_by_email("brand@nike.la")
    token = auth.create_access_token(brand)
    return {"Authorization": f"Bearer {token}"}


def test_admin_set_production_prompt(admin_client):
    # Set to P6
    res = admin_client.post("/api/prompts/production", json={"id": "P6"})
    assert res.status_code == 200
    assert res.json().get("system_default_prompt") == "P6"

    # Verify via GET endpoint
    get_res = admin_client.get("/api/prompts/production")
    assert get_res.status_code == 200
    assert get_res.json().get("system_default_prompt") == "P6"

    # Verify alias route
    alias_res = admin_client.post("/api/prompt-versions/set-production", json={"id": "P6"})
    assert alias_res.status_code == 200
    assert alias_res.json().get("system_default_prompt") == "P6"


def test_brand_set_production_prompt_forbidden(brand_nike_client):
    res = brand_nike_client.post("/api/prompts/production", json={"id": "P6"})
    assert res.status_code == 403


def test_p5_cannot_be_production_prompt(admin_client):
    res = admin_client.post("/api/prompts/production", json={"id": "P5"})
    assert res.status_code == 400
    assert "baseline" in res.json().get("detail", "").lower()


def test_unknown_prompt_rejected(admin_client):
    res = admin_client.post("/api/prompts/production", json={"id": "P999.9"})
    assert res.status_code == 400


def test_system_default_unit():
    # Unit level check of pv.set_system_default and pv.system_default
    pv.set_system_default("P6")
    assert pv.system_default() == "P6"
    listing = pv.listing()
    assert listing.get("system_default") == "P6"
    assert any(v["id"] == "P6" and v.get("is_production") is True for v in listing["versions"])
