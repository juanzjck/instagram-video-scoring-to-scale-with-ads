"""QA sprint-6 (FEAT-012 / FEAT-014) gap tests: the real (unmocked) blind card through the tester route, the tester
frame route against path traversal, and two strict xfails documenting access bugs found in review.

Users live in the isolated users file (conftest isolate_users_file) or are injected; never data/users.json.
No key or network."""

import json

import pytest
from fastapi.testclient import TestClient

from app import auth, config, dataset, pipeline
from app.main import app
from app.pipeline import card as REAL_CARD          # imported before the uploads fixture stubs pipeline.card
from tests.test_claude_code import SRC, uploads  # noqa: F401
from tests.test_model_governance_offline import ADMIN, as_user  # noqa: F401
from tests.test_tester_assignment_offline import AI_KEYS, ROW, SCORE, TESTER, _keys, users  # noqa: F401

BASE = f"/api/tester/sessions/{SRC}"


def _session(sid=SRC):
    return json.loads((config.UPLOADS / sid / "session.json").read_text())


def _real_auth(rows):
    """Real JWT auth: the users file holds `rows`, and the conftest admin overrides are dropped."""
    auth.save_users(rows)
    for dep in (auth.get_current_user, auth.get_current_user_optional, auth.require_admin):
        app.dependency_overrides.pop(dep, None)


def test_tester_real_blind_card_strips_ai(uploads, as_user, users, monkeypatch):   # noqa: F811
    """pipeline.card itself (not a stub) with a cached AI answer and vision features: the tester card has no AI field
    and none of their values, while the admin card for the same video does carry them (the fixture is live)."""
    monkeypatch.setattr(pipeline, "card", REAL_CARD)
    feats = {"hook_strength": "AI-HOOK-SECRET", "frames": []}
    score = SCORE | {"score_low": 70, "score_high": 90, "confidence": "HIGH"}
    monkeypatch.setattr(pipeline, "load", lambda vid, stage, choice=None:
                        dict(score) if stage.startswith("score_") else (dict(feats) if stage == "features" else None))
    dataset.assign(SRC, TESTER.id, ADMIN.id)
    c = TestClient(app)

    as_user(TESTER)
    r = c.get(f"{BASE}/videos/v1/card")
    assert r.status_code == 200, r.text
    assert not AI_KEYS & _keys(r.json()), AI_KEYS & _keys(r.json())
    assert "AI SECRET" not in r.text and "AI-HOOK-SECRET" not in r.text
    assert r.json()["metrics"]["raw"]["likes"] is None                 # blank stays blank through the tester card

    as_user(ADMIN)
    dataset._activate(SRC)
    admin_card = c.get("/api/videos/v1/card")
    assert admin_card.status_code == 200 and "AI SECRET" in admin_card.text and "AI-HOOK-SECRET" in admin_card.text


def test_tester_frame_route_serves_only_frames(uploads, as_user, users):           # noqa: F811
    runs = config.UPLOADS / SRC / "runs"
    (runs / "v1" / "frames").mkdir()
    (runs / "v1" / "frames" / "f1.jpg").write_bytes(b"JPGDATA")
    (runs / "v1" / "score_p6.json").write_text('{"verdict": "SCALE"}')
    (runs / "recaps" / "1").mkdir(parents=True)
    (runs / "recaps" / "1" / "chart.png").write_bytes(b"SCALE-CHART")
    dataset.assign(SRC, TESTER.id, ADMIN.id)
    c = TestClient(app)
    as_user(TESTER)

    r = c.get(f"{BASE}/artifacts/v1/frames/f1.jpg")
    assert r.status_code == 200 and r.content == b"JPGDATA"
    for path in (f"{BASE}/artifacts/v1/frames/..%2Fscore_p6.json",
                 f"{BASE}/artifacts/v1/frames/%2E%2E",
                 f"{BASE}/artifacts/%2E%2E/frames/session.json",
                 f"{BASE}/artifacts/recaps/frames/..%2F1%2Fchart.png",
                 f"{BASE}/artifacts/v1/frames/..%2F..%2F..%2Fsession.json",
                 f"{BASE}/artifacts/v1/frames/missing.jpg"):
        r = c.get(path)
        assert r.status_code == 404, (path, r.status_code)
        assert b"SCALE" not in r.content


@pytest.mark.xfail(strict=True, reason="BUG: deleting a tester account does not revoke access. "
                   "auth.get_current_user_optional falls back to the token's claims when the user is no longer in "
                   "users.json, and the session keeps the assignment, so the deleted tester's unexpired JWT (7 days) "
                   "still reads and writes the assigned session")
def test_deleted_tester_token_loses_access(uploads):                                # noqa: F811
    _real_auth([auth.UserInDB(**u.model_dump(), password_hash="salt:x") for u in (ADMIN, TESTER)])
    dataset.assign(SRC, TESTER.id, ADMIN.id)
    tester = {"Authorization": f"Bearer {auth.create_access_token(TESTER)}"}
    admin = {"Authorization": f"Bearer {auth.create_access_token(ADMIN)}"}
    c = TestClient(app)
    assert c.get(f"{BASE}/videos", headers=tester).status_code == 200            # assigned and existing: allowed
    assert c.delete(f"/api/admin/users/{TESTER.id}", headers=admin).status_code == 200
    assert auth.get_user_by_id(TESTER.id) is None

    assert c.get(f"{BASE}/videos", headers=tester).status_code in (401, 403)
    assert c.post(f"{BASE}/videos/v1/decision", headers=tester,
                  json={"verdict": "SCALE", "elapsed_ms": 1}).status_code in (401, 403)


@pytest.mark.xfail(strict=True, reason="BUG: session.json is read-modify-written without a lock. A tester autosave "
                   "that loaded session.json before an admin's unassign saves its stale copy afterwards, so the "
                   "unassign is silently undone (same for assign, and for any other concurrent session.json write)")
def test_unassign_not_lost_to_concurrent_tester_autosave(uploads, as_user, users, monkeypatch):   # noqa: F811
    dataset.assign(SRC, TESTER.id, ADMIN.id)
    real_mr_input, fired = dataset._mr_input, []

    def admin_unassigns_meanwhile(rows):            # runs after the autosave loaded session.json, before it saves
        if not fired:
            fired.append(1)
            dataset.unassign(SRC, TESTER.id)
        return real_mr_input(rows)

    monkeypatch.setattr(dataset, "_mr_input", admin_unassigns_meanwhile)
    as_user(TESTER)
    assert TestClient(app).put(f"{BASE}/manual-review", json={"rows": [ROW]}).status_code == 200
    assert fired
    assert TESTER.id not in [a["user_id"] for a in _session().get("assignees") or []]
