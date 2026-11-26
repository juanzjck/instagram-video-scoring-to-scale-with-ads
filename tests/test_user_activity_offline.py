"""Offline tests for per-user attribution and the admin activity overview (FEAT-014: TASK-6-01..03).

New decisions, manual-review sheets and runs carry the logged-in user's id + role; app/activity.py groups everything per
user without opening a session, attributes legacy rows to the session owner (inferred) and owner-less sessions to
"unowned"; the admin routes are admin-only and never leak secrets. Users are injected with dependency overrides, never
data/users.json. No key or network."""

import json
import shutil

import pytest
from fastapi.testclient import TestClient

from app import activity, auth, config, dataset
from app.main import app
from tests.test_claude_code import SRC, VIDEOS, uploads  # noqa: F401
from tests.test_model_governance_offline import ADMIN, BRAND, _wait, as_user, brand_session  # noqa: F401

TESTER = auth.User(id="user_tester", email="tester@partgram.ai", name="Tess Tester", role=auth.Role.TESTER)
ADIDAS = auth.User(id="user_adidas", email="brand@adidas.la", name="Adidas Brand", role=auth.Role.BRAND, brand_name="Adidas")
LEGACY = {"ts": "2026-01-01T00:00:00+00:00", "video_id": "v2", "reviewer": "old name", "action": "do_not_scale",
          "human_verdict": "DO_NOT_SCALE", "ai_verdict": "SCALE", "agrees_with_ai": False, "note": "legacy", "mode": "card"}
BLIND = {"ts": "2026-01-02T00:00:00+00:00", "video_id": "v3", "reviewer": "guest_ana", "action": "scale",
         "human_verdict": "SCALE", "ai_verdict": None, "note": "", "mode": "blind_card"}


@pytest.fixture
def users(monkeypatch):
    """The user list activity.py sees: injected, never data/users.json. Each one carries a password hash to prove
    it never reaches a payload."""
    rows = [auth.UserInDB(**u.model_dump(), password_hash="salt:SECRETHASH") for u in (ADMIN, BRAND, TESTER, ADIDAS)]
    monkeypatch.setattr(auth, "load_users", lambda: rows)
    activity._cache.clear()
    return rows


def _write(path, data):
    path.write_text(json.dumps(data))


def _add_session(up, sid, owner=None, decisions=(), sheets=None, run=None, collection=None):
    folder = up / sid
    (folder / "runs").mkdir(parents=True)
    _write(folder / "session.json", {"id": sid, "name": f"Campaign {sid[-3:]}", "form": {}, "owner_id": owner,
                                     "updated_at": "2026-02-01T00:00:00+00:00", "manual_review": sheets or {},
                                     **({"run": run} if run else {}), **({"collection": collection} if collection else {})})
    (folder / "videos.csv").write_text("video_id,creator_id\nv1,c1\nv2,c1\n")
    if decisions:
        (folder / "runs" / "decisions.jsonl").write_text("".join(json.dumps(d) + "\n" for d in decisions))
    return folder


# ---------------------------------------------------------------- TASK-6-01: attribution at write time

def test_decision_and_sheet_and_run_record_user_id(brand_session, as_user, users):     # noqa: F811
    c = TestClient(app)
    log = config.UPLOADS / SRC / "runs" / "decisions.jsonl"
    legacy = json.dumps(LEGACY) + "\n"
    log.write_text(legacy)
    as_user(BRAND)

    r = c.post("/api/videos/v1/decision", json={"action": "scale", "reviewer": "Nike reviewer", "elapsed_ms": 1200})
    assert r.status_code == 200, r.text
    assert (r.json()["user_id"], r.json()["role"], r.json()["reviewer"]) == (BRAND.id, "brand", "Nike reviewer")
    text = log.read_text()
    assert text.startswith(legacy)                                           # append-only: the old line is untouched
    lines = [json.loads(x) for x in text.splitlines()]
    assert len(lines) == 2 and "user_id" not in lines[0] and lines[1]["user_id"] == BRAND.id

    row = {"video_id": "v1", "decision": "SCALE", "reason": "strong saves", "minutes_spent": "2"}
    assert c.put("/api/manual-review", json={"reviewer": "Nike reviewer", "rows": [row]}).status_code == 200
    r = c.post("/api/manual-review/submit", json={"reviewer": "Nike reviewer", "rows": [row]})
    assert r.status_code == 200, r.text
    sheet = json.loads(brand_session.read_text())["manual_review"]["Nike reviewer"]
    assert (sheet["user_id"], sheet["role"], sheet["submitted_by"]) == (BRAND.id, "brand", BRAND.id)
    assert "user_id" not in (config.UPLOADS / SRC / "manual_review.csv").read_text().splitlines()[0]   # CSV contract kept

    s = json.loads(brand_session.read_text())
    _write(brand_session, s | {"llm": {"provider": "claude_code", "model": "claude-test"}})
    r = c.post("/api/pipeline/start", json={})
    assert r.status_code == 200, r.text
    assert (r.json()["run"]["started_by"], r.json()["run"]["started_by_role"]) == (BRAND.id, "brand")
    _wait()
    run = json.loads(brand_session.read_text())["run"]
    assert (run["started_by"], run["started_by_role"], run["status"]) == (BRAND.id, "brand", "done")
    assert log.read_text().startswith(legacy)


# ---------------------------------------------------------------- TASK-6-02: aggregation

def test_overview_groups_by_user(uploads, users):                                        # noqa: F811
    _add_session(uploads, "20260201-000000-000001", owner=BRAND.id, decisions=[
        {"ts": "2026-02-01T10:00:00+00:00", "video_id": "v1", "reviewer": "N", "user_id": BRAND.id, "role": "brand",
         "action": "scale", "human_verdict": "SCALE", "ai_verdict": "SCALE", "note": "ok", "mode": "card", "elapsed_ms": 500},
        {"ts": "2026-02-01T11:00:00+00:00", "video_id": "v2", "reviewer": "Admin", "user_id": ADMIN.id, "role": "admin",
         "action": "override", "human_verdict": "DEFER_TO_HUMAN", "ai_verdict": "SCALE", "note": "why", "mode": "card"}],
        run={"n": 1, "prompt_id": "P6", "provider": "claude_code", "model": "m", "started_at": "2026-02-01T09:00:00+00:00",
             "status": "done", "scored": 2, "videos": 2, "errors": 0, "started_by": BRAND.id, "started_by_role": "brand"},
        sheets={"Nike": {"rows": {"v1": {"decision": "SCALE", "reason": "r", "minutes_spent": "1"}},
                         "submitted_at": "2026-02-01T08:00:00+00:00", "user_id": BRAND.id, "role": "brand"}})
    _add_session(uploads, "20260201-000000-000002", owner=ADIDAS.id)
    before = config.current_paths()

    ov = activity.per_user_overview()
    by = {u["user_id"]: u for u in ov["users"]}
    assert set(by) >= {ADMIN.id, BRAND.id, TESTER.id, ADIDAS.id}
    nike = by[BRAND.id]
    assert (nike["role"], nike["kind"], nike["sessions_owned"], nike["runs_started"], nike["sheets_submitted"]) == \
        ("brand", "user", 1, 1, 1)
    assert nike["sessions"][0]["name"] == "Campaign 001"
    assert nike["sessions"][0]["run_status"] == "done"
    assert nike["decisions"]["by_verdict"]["SCALE"] == 1 and nike["decisions"]["agreement"] == \
        {"agree": 1, "compared": 1, "rate": 1.0}
    assert by[ADMIN.id]["decisions"]["by_verdict"]["DEFER_TO_HUMAN"] == 1 and by[ADMIN.id]["sessions_owned"] == 0
    assert by[ADIDAS.id]["sessions"][0]["run_status"] is None                # no run: blank, not "0"
    assert by[TESTER.id]["decisions"]["agreement"]["rate"] is None            # nothing compared: None, not 0
    assert config.current_paths() == before                                   # no session was opened

    d = activity.user_detail(BRAND.id)
    sess = d["sessions"][0]
    assert sess["owned"] and sess["run"]["prompt_id"] == "P6" and sess["run"]["inferred"] is False
    assert [(x["video_id"], x["human_verdict"], x["ai_verdict"], x["agrees_with_ai"]) for x in sess["decisions"]] == \
        [("v1", "SCALE", "SCALE", True)]                                       # the admin's decision is not the owner's
    assert d["runs"][0]["started_by"] == BRAND.id
    assert activity.user_detail(ADMIN.id)["sessions"][0]["owned"] is False
    assert activity.user_detail(BRAND.id, session_id="20260201-000000-000002")["sessions"] == []
    assert activity.user_detail("nobody-at-all") is None

    inputs = activity.per_session_reviewer_inputs("20260201-000000-000001", BRAND.id)
    v1 = next(v for v in inputs["videos"] if v["video_id"] == "v1")
    assert v1["sheet"]["decision"] == "SCALE" and v1["decisions"][0]["note"] == "ok" and v1["elapsed_ms"] == 500
    assert v1["ai_verdict"] == "SCALE"                                       # from the decision when nothing is cached
    v2 = next(v for v in inputs["videos"] if v["video_id"] == "v2")
    assert v2["sheet"] is None and v2["decisions"] == []                      # the admin's v2 call is not Nike's
    assert activity.per_session_reviewer_inputs("no-such-session", BRAND.id) is None


def test_legacy_rows_inferred_and_unowned_grouped(uploads, users):                      # noqa: F811
    _add_session(uploads, "20260201-000000-000003", owner=BRAND.id, decisions=[LEGACY, BLIND],
                 sheets={"old sheet": {"rows": {"v1": {"decision": "SCALE"}}, "submitted_at": None}},
                 run={"n": 1, "prompt_id": "P6", "provider": "anthropic", "model": "m", "status": "partial"},
                 collection={"id": "coll1", "name": "Parent", "index": 2})
    _add_session(uploads, "20260201-000000-000004", owner=None, decisions=[LEGACY])
    _add_session(uploads, "20260201-000000-000005", owner="user_gone", decisions=[LEGACY])
    log = uploads / "20260201-000000-000003" / "runs" / "decisions.jsonl"
    raw, sess_raw = log.read_bytes(), (uploads / "20260201-000000-000003" / "session.json").read_bytes()
    dataset._activate(SRC)
    before = config.current_paths()

    by = {u["user_id"]: u for u in activity.per_user_overview()["users"]}
    nike = by[BRAND.id]
    assert nike["decisions"]["total"] == 1 and nike["decisions"]["inferred"] == 1     # legacy -> owner, inferred
    assert nike["runs_started"] == 1 and nike["sheets"] == 1
    assert nike["sessions"][0]["collection"]["id"] == "coll1"
    assert by["unowned"]["kind"] == "unowned" and by["unowned"]["decisions"]["inferred"] == 1
    assert {s["id"] for s in by["unowned"]["sessions"]} >= {"20260201-000000-000004", SRC}
    assert by["user_gone"]["kind"] == "deleted" and by["user_gone"]["name"] is None
    link = by["link: guest_ana"]
    assert link["kind"] == "link" and link["decisions"]["total"] == 1 and link["decisions"]["inferred"] == 0
    assert link["decisions"]["agreement"]["rate"] is None                      # no AI verdict: not a disagreement

    d = activity.user_detail(BRAND.id)
    s = d["sessions"][0]
    assert s["decisions"][0]["inferred"] is True and s["run"]["inferred"] is True and s["sheets"][0]["inferred"] is True
    assert log.read_bytes() == raw                                             # attribution never rewrites a line
    assert (uploads / "20260201-000000-000003" / "session.json").read_bytes() == sess_raw
    assert config.current_paths() == before                                    # the open session did not change


def test_aggregation_never_opens_ground_truth_or_activates(uploads, users, monkeypatch):   # noqa: F811
    _add_session(uploads, "20260201-000000-000006", owner=BRAND.id, decisions=[LEGACY])
    (uploads / "20260201-000000-000006" / "ground_truth.csv").write_text("video_id,expected_verdict\nv1,SCALE\n")
    real_open = type(uploads).open
    real_read = type(uploads).read_text

    def guard_open(self, *a, **kw):
        assert "ground_truth" not in self.name, "activity must not open an answer key"
        return real_open(self, *a, **kw)

    def guard_read(self, *a, **kw):
        assert "ground_truth" not in self.name, "activity must not read an answer key"
        return real_read(self, *a, **kw)
    with monkeypatch.context() as m:                                          # undone before the fixture teardown
        m.setattr(type(uploads), "open", guard_open)
        m.setattr(type(uploads), "read_text", guard_read)
        m.setattr(config, "activate", lambda *a: (_ for _ in ()).throw(AssertionError("activate called")))
        m.setattr(dataset, "_activate", lambda *a: (_ for _ in ()).throw(AssertionError("_activate called")))
        activity._cache.clear()
        activity.per_user_overview()
        activity.user_detail(BRAND.id)
        activity.per_session_reviewer_inputs("20260201-000000-000006", BRAND.id)


def test_cache_follows_file_changes(uploads, users):                                      # noqa: F811
    folder = _add_session(uploads, "20260201-000000-000007", owner=BRAND.id)
    by = {u["user_id"]: u for u in activity.per_user_overview()["users"]}
    assert by[BRAND.id]["decisions"]["total"] == 0
    (folder / "runs" / "decisions.jsonl").write_text(json.dumps(LEGACY) + "\n")
    by = {u["user_id"]: u for u in activity.per_user_overview()["users"]}
    assert by[BRAND.id]["decisions"]["total"] == 1
    shutil.rmtree(folder)
    by = {u["user_id"]: u for u in activity.per_user_overview()["users"]}
    assert by[BRAND.id]["sessions_owned"] == 0


# ---------------------------------------------------------------- TASK-6-03: admin routes

def test_activity_routes_admin_only_no_secrets(uploads, users, as_user):                  # noqa: F811
    _add_session(uploads, "20260201-000000-000008", owner=BRAND.id, decisions=[LEGACY])
    dataset._activate(SRC)
    c = TestClient(app)
    for u in (BRAND, TESTER):
        as_user(u)
        assert c.get("/api/admin/users/activity").status_code == 403
        assert c.get(f"/api/admin/users/{BRAND.id}/activity").status_code == 403
    app.dependency_overrides.pop(auth.get_current_user, None)                 # no login at all
    app.dependency_overrides.pop(auth.get_current_user_optional, None)
    assert c.get("/api/admin/users/activity").status_code == 401
    assert c.get(f"/api/admin/users/{BRAND.id}/activity").status_code == 401

    as_user(ADMIN)
    before = config.current_paths()
    r = c.get("/api/admin/users/activity")
    assert r.status_code == 200, r.text
    assert "password" not in r.text and "SECRETHASH" not in r.text and "token" not in r.text
    assert any(u["user_id"] == BRAND.id and u["sessions_owned"] == 1 for u in r.json()["users"])
    r = c.get(f"/api/admin/users/{BRAND.id}/activity", params={"session_id": "20260201-000000-000008"})
    assert r.status_code == 200, r.text
    assert "SECRETHASH" not in r.text and "password" not in r.text
    assert r.json()["sessions"][0]["decisions"][0]["inferred"] is True
    assert c.get(f"/api/admin/users/{BRAND.id}/activity", params={"session_id": "nope"}).status_code == 404
    assert c.get("/api/admin/users/no-such-user/activity").status_code == 404
    assert config.current_paths() == before
