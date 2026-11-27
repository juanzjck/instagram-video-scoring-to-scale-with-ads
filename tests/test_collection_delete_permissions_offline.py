"""Offline tests for deleting a whole collection via the trash (TASK-7-02 / FEAT-015): admin only, preview first,
typed name, soft (rename into uploads/_trash/), auto parent moves run 001, an explicit parent keeps its source,
409 while anything runs, partial failure retryable. Tmp uploads; users injected with dependency overrides, never
data/users.json. No key or network."""

import hashlib
import json
import os

import pytest
from fastapi.testclient import TestClient

from app import auth, collection, config, dataset, jobs, trash
from app.main import app
from tests.test_claude_code import SRC, uploads  # noqa: F401

ADMIN = auth.User(id="user_admin", email="admin@partgram.ai", name="Admin", role=auth.Role.ADMIN)
BRAND = auth.User(id="user_nike", email="brand@nike.la", name="Nike", role=auth.Role.BRAND, brand_name="Nike")
TESTER = auth.User(id="user_tester", email="t@partgram.ai", name="Tess", role=auth.Role.TESTER)
GHOST = "col-19990101-000000-000000"


@pytest.fixture
def as_user():
    """Switch the request user (None = no login). The real require_admin checks the injected user."""
    def _as(user):
        app.dependency_overrides.pop(auth.require_admin, None)
        if user is None:
            app.dependency_overrides.pop(auth.get_current_user, None)
            app.dependency_overrides.pop(auth.get_current_user_optional, None)
            return
        app.dependency_overrides[auth.get_current_user] = lambda: user
        app.dependency_overrides[auth.get_current_user_optional] = lambda: user
    yield _as
    app.dependency_overrides.pop(auth.get_current_user, None)
    app.dependency_overrides.pop(auth.get_current_user_optional, None)


def digest(folder):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def sessions_digest():
    """Every file under uploads/ (sessions, collections, trash)."""
    return digest(config.UPLOADS)


def ids_listed():
    return {s["id"] for s in dataset.list_sessions()}


def audit_lines():
    p = trash.root() / trash.AUDIT
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines()] if p.is_file() else []


def auto_parent(n_children=2):
    """SRC becomes run 001 of an auto-created parent, plus n children (as Start pipeline does)."""
    cid, _ = collection.ensure_for(SRC)
    kids = [collection.add_run(cid, SRC)[0] for _ in range(n_children)]
    return cid, kids


def delete(api, cid, name):
    return api.request("DELETE", f"/api/collections/{cid}", json={"confirm_name": name})


def test_admin_deletes_parent_and_all_children(uploads, as_user):
    as_user(ADMIN)
    api = TestClient(app)
    c = collection.create(SRC, "Delete me", children=2)
    cid, kids = c["id"], c["child_ids"]
    dataset.open_session(kids[0])                              # an open member is closed
    before = {k: digest(uploads / k) for k in kids}
    r = delete(api, cid, "Delete me")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["complete"] and body["collection_moved"] and sorted(body["moved"]) == sorted(kids)
    assert body["closed_open_session"] and config.DATASET_ID is None
    assert not ids_listed() & set(kids)
    assert api.get("/api/collections").json() == []
    assert api.get(f"/api/collections/{cid}").status_code == 404
    e = trash.entry(body["trash_eid"])                         # one entry holds parent and members
    assert e["kind"] == "collection" and e["cid"] == cid and e["deleted_by"] == {"user_id": ADMIN.id, "role": "admin"}
    assert e["collection_snapshot"]["children"] == kids and e["collection_snapshot"]["name"] == "Delete me"
    folder = trash.root() / e["eid"]
    assert (folder / "collection" / cid / collection.FILE).is_file()
    for k in kids:
        assert digest(folder / "sessions" / k) == before[k]   # locked GT, decisions, iterations: every byte kept
        assert not (uploads / k).exists()
    items = {i["id"]: i for i in e["items"]}
    assert items[kids[1]]["collection"] == {"id": cid, "name": "Delete me", "index": 2, "position": 1}
    line = audit_lines()[-1]
    assert line["action"] == "delete" and line["kind"] == "collection" and line["cid"] == cid
    assert sorted(line["ids"]) == sorted(kids) and line["path"] == f"_trash/{e['eid']}" and line["by"]["user_id"] == ADMIN.id


def test_auto_parent_moves_source_run_001(uploads, as_user):
    as_user(ADMIN)
    api = TestClient(app)
    cid, kids = auto_parent(2)
    pv = api.get(f"/api/collections/{cid}/delete-preview").json()
    assert pv["source_action"] == "deleted" and SRC in [m["id"] for m in pv["members"]]
    name = collection._read(cid)["name"]
    r = delete(api, cid, name)
    assert r.status_code == 200, r.text
    assert set(r.json()["moved"]) == {SRC, *kids}
    assert not (uploads / SRC).exists() and not ids_listed()


def test_manual_parent_keeps_original_source(uploads, as_user):
    as_user(ADMIN)
    api = TestClient(app)
    src_before = digest(uploads / SRC)
    c = collection.create(SRC, "Manual", children=1)
    pv = api.get(f"/api/collections/{c['id']}/delete-preview").json()
    assert pv["source_action"] == "kept" and SRC not in [m["id"] for m in pv["members"]]
    r = delete(api, c["id"], "Manual")
    assert r.status_code == 200 and r.json()["moved"] == c["child_ids"]
    assert digest(uploads / SRC) == src_before and ids_listed() == {SRC}


def test_preview_lists_targets_and_changes_nothing(uploads, as_user):
    as_user(ADMIN)
    api = TestClient(app)
    c = collection.create(SRC, "Preview", children=2)
    k0 = c["child_ids"][0]
    (uploads / k0 / "runs").mkdir(exist_ok=True)
    (uploads / k0 / "runs" / "decisions.jsonl").write_text('{"v": 1}\n{"v": 2}\n')
    (uploads / k0 / "runs" / "iterations").mkdir()
    (uploads / k0 / "runs" / "iterations" / "0001.json").write_text("{}")
    dataset.assign(k0, TESTER.id, assigned_by=ADMIN.id)
    dataset.open_session(k0)
    before = sessions_digest()
    r = api.get(f"/api/collections/{c['id']}/delete-preview")
    assert r.status_code == 200, r.text
    pv = r.json()
    m0 = next(m for m in pv["members"] if m["id"] == k0)
    assert m0["decisions"] == 2 and m0["iterations"] == 1 and m0["open_now"] and not m0["running"]
    assert m0["index"] == 1 and m0["assignees"][0]["user_id"] == TESTER.id
    assert m0["ground_truth_locked"] is True                  # copied from the source's locked ground truth
    assert pv["open_now"] and pv["running"] is False and len(pv["members"]) == 2
    assert sessions_digest() == before and not trash.root().exists()


def test_permissions_conflicts_and_bad_ids(uploads, as_user, monkeypatch):
    c = collection.create(SRC, "Guarded", children=1)
    cid = c["id"]
    api = TestClient(app)
    before = sessions_digest()
    for user, code in ((BRAND, 403), (TESTER, 403), (None, 401)):
        as_user(user)
        assert api.get(f"/api/collections/{cid}/delete-preview").status_code == code
        assert delete(api, cid, "Guarded").status_code == code
    as_user(ADMIN)
    assert delete(api, cid, "guarded").status_code == 422      # the exact name
    assert delete(api, cid, "").status_code == 422
    for bad in (GHOST, "col-x", "..%2F..%2Fetc", "20260101-000000-000000"):
        assert delete(api, bad, "Guarded").status_code == 404
        assert api.get(f"/api/collections/{bad}/delete-preview").status_code == 404
    monkeypatch.setattr(jobs, "running", lambda: True)
    assert delete(api, cid, "Guarded").status_code == 409
    monkeypatch.setattr(jobs, "running", lambda: False)
    ts = collection.root() / cid / "test_summary.json"
    ts.write_text(json.dumps({"children": {c["child_ids"][0]: {"status": "running"}}}))
    before = sessions_digest()
    assert delete(api, cid, "Guarded").status_code == 409
    assert sessions_digest() == before and not trash.root().exists()
    ts.write_text(json.dumps({"children": {c["child_ids"][0]: {"status": "done"}}}))
    assert delete(api, cid, "Guarded").status_code == 200


def test_partial_failure_reports_and_is_retryable(uploads, as_user, monkeypatch):
    as_user(ADMIN)
    api = TestClient(app)
    c = collection.create(SRC, "Flaky", children=3)
    cid, kids = c["id"], c["child_ids"]
    real = os.rename

    def flaky(src, dst):
        if os.path.basename(str(dst)) == kids[1]:
            raise OSError("disk says no")
        return real(src, dst)
    monkeypatch.setattr(trash.os, "rename", flaky)
    r = delete(api, cid, "Flaky")
    assert r.status_code == 200, r.text
    b = r.json()
    assert not b["complete"] and not b["collection_moved"] and [f["id"] for f in b["failed"]] == [kids[1]]
    assert sorted(b["moved"]) == sorted([kids[0], kids[2]])
    assert collection._read(cid)["children"] == [kids[1]]     # the survivor stays, so a retry can finish
    assert ids_listed() == {SRC, kids[1]}
    monkeypatch.setattr(trash.os, "rename", real)
    r2 = delete(api, cid, "Flaky")
    assert r2.status_code == 200 and r2.json()["complete"] and r2.json()["moved"] == [kids[1]]
    assert api.get("/api/collections").json() == [] and ids_listed() == {SRC}
    assert len(trash.entries()) == 2
