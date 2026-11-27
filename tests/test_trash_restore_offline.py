"""Offline tests for the trash (FEAT-017). TASK-7-01: every single-session delete is soft (renamed into
uploads/_trash/<ts>-<id>/ with a manifest and an audit line), a deleted run leaves its parent's run list, and an
orphan collection marker no longer crashes plan/start. Restore and purge (TASK-7-04) extend this module.
Tmp uploads; users injected with dependency overrides, never data/users.json. No key or network."""

import json
import shutil

import pytest
from fastapi.testclient import TestClient

from app import collection, config, dataset, runs, trash
from app.main import app
from tests.test_claude_code import SRC, uploads  # noqa: F401
from tests.test_collection_delete_permissions_offline import (ADMIN, BRAND, TESTER, GHOST, as_user,  # noqa: F401
                                                              audit_lines, auto_parent, digest, ids_listed)

OTHER_BRAND = BRAND.model_copy(update={"id": "user_adidas", "email": "brand@adidas.la", "brand_name": "Adidas"})


def _patch_session(sid, **kw):
    p = config.UPLOADS / sid / "session.json"
    p.write_text(json.dumps(json.loads(p.read_text()) | kw))


def test_single_delete_moves_to_trash_not_rmtree(uploads, as_user, monkeypatch):
    as_user(ADMIN)
    api = TestClient(app)
    dataset.open_session(SRC)
    before = digest(uploads / SRC)
    monkeypatch.setattr(shutil, "rmtree", lambda *a, **k: pytest.fail("a user delete must not rmtree"))
    r = api.delete(f"/api/sessions/{SRC}")
    assert r.status_code == 200, r.text
    assert SRC not in [s["id"] for s in r.json()] and SRC not in ids_listed()
    assert not (uploads / SRC).exists() and config.DATASET_ID is None          # the open session was closed
    [e] = trash.entries()
    assert e["eid"].endswith(f"-{SRC}") and trash.EID_RE.match(e["eid"])
    assert e["kind"] == "session" and e["cid"] is None and e["collection_snapshot"] is None
    assert e["deleted_by"] == {"user_id": ADMIN.id, "role": "admin"} and e["deleted_at"] and e["restored_at"] is None
    assert e["items"] == [{"id": SRC, "name": "XTB · 1", "owner_id": None, "collection": None,
                           "path": f"sessions/{SRC}", "restored_at": None, "restored_by": None}]
    assert digest(trash.root() / e["eid"] / "sessions" / SRC) == before        # locked ground truth bytes untouched
    assert trash.entry(e["eid"]) == e
    [line] = audit_lines()
    assert line["action"] == "delete" and line["ids"] == [SRC] and line["path"] == f"_trash/{e['eid']}"
    assert api.delete(f"/api/sessions/{SRC}").status_code == 404                 # already gone
    for bad in ("../x", "..", "_trash", "%2e%2e"):
        assert api.delete(f"/api/sessions/{bad}").status_code in (404, 405)
    for bad in ("../" + e["eid"], "x", e["eid"] + "/..", ""):
        with pytest.raises(KeyError):
            trash.entry(bad)


def test_brand_owner_delete_still_200_and_soft(uploads, as_user):
    _patch_session(SRC, owner_id=BRAND.id)
    api = TestClient(app)
    as_user(OTHER_BRAND)
    assert api.delete(f"/api/sessions/{SRC}").status_code == 403
    as_user(TESTER)
    assert api.delete(f"/api/sessions/{SRC}").status_code == 403
    assert (uploads / SRC).is_dir() and not trash.root().exists()
    as_user(BRAND)
    r = api.delete(f"/api/sessions/{SRC}")
    assert r.status_code == 200, r.text
    [e] = trash.entries()
    assert e["deleted_by"] == {"user_id": BRAND.id, "role": "brand"} and e["items"][0]["owner_id"] == BRAND.id
    assert (trash.root() / e["eid"] / "sessions" / SRC / "session.json").is_file()


def test_single_child_delete_prunes_parent_and_plan_survives_orphan(uploads, as_user):
    as_user(ADMIN)
    api = TestClient(app)
    cid, kids = auto_parent(2)
    assert api.delete(f"/api/sessions/{kids[0]}").status_code == 200
    rec = collection._read(cid)
    assert rec["children"] == [kids[1]]
    [rr] = rec["removed_runs"]
    assert rr["session_id"] == kids[0] and rr["index"] == 2 and rr["via"] == "single" and rr["by"]["user_id"] == ADMIN.id
    e = trash.entry(rr["trash_eid"])
    assert e["cid"] == cid and e["items"][0]["collection"] == {"id": cid, "name": "XTB · 1", "index": 2, "position": 0}
    assert api.get(f"/api/collections/{cid}").json()["removed_count"] == 1
    # run 001 (the source of an auto parent) deleted on its own: no longer listed as a run
    assert api.delete(f"/api/sessions/{SRC}").status_code == 200
    rec = collection._read(cid)
    assert rec["source_is_run"] is False and rec["source_removed"] and collection.run_ids(rec) == [kids[1]]
    # an orphan marker (its parent gone) does not crash plan / start
    orphan = kids[1]
    _patch_session(orphan, collection={"id": GHOST, "name": "gone", "index": 3},
                   run={"n": 3, "prompt_id": "P6", "provider": "anthropic", "model": "m", "status": "done",
                        "scored": 3, "videos": 3})
    dataset._activate(orphan)
    p = runs.plan()
    assert p["action"] == "child" and p["next_n"] == 2 and p["repeat_of"] == []
    assert api.get("/api/pipeline/plan").status_code == 200
    new_cid, made = collection.ensure_for(orphan)                    # Start gives it a fresh parent, keeps the old marker
    s = dataset._load_session(uploads / orphan)
    assert made and new_cid != GHOST and s["collection"]["index"] == 1 and s["former_collection"]["id"] == GHOST


# ---------------------------------------------------------------- TASK-7-04: restore, purge, admin trash routes

def _restore(api, eid, **body):
    return api.post(f"/api/admin/trash/{eid}/restore", json=body)


def _purge(api, eid, confirm):
    return api.request("DELETE", f"/api/admin/trash/{eid}", json={"confirm": confirm})


def _lock_sha(sid):
    import hashlib
    p = config.UPLOADS / sid / "ground_truth.csv"
    s = json.loads((config.UPLOADS / sid / "session.json").read_text())
    s["ground_truth"]["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
    (config.UPLOADS / sid / "session.json").write_text(json.dumps(s))
    return s["ground_truth"]["sha256"]


def test_restore_session_sha256_identical_gt_still_locked_409(uploads, as_user, monkeypatch):
    from app import activity, auth, prompt_versions
    monkeypatch.setattr(auth, "get_user_by_id", lambda uid: None)            # the owner was deleted meanwhile
    sha = _lock_sha(SRC)
    _patch_session(SRC, owner_id=BRAND.id, prompts={"active": "P6.99", "adoptions": [{"id": "P6.99"}]})
    as_user(ADMIN)
    api = TestClient(app)
    before = digest(uploads / SRC)
    assert api.delete(f"/api/sessions/{SRC}").status_code == 200
    [e] = trash.entries()
    listing = api.get("/api/admin/trash").json()
    assert listing["count"] == 1 and listing["total_bytes"] > 0 and listing["entries"][0]["pending_ids"] == [SRC]
    assert listing["entries"][0]["bytes"] > 0
    detail = api.get(f"/api/admin/trash/{e['eid']}").json()
    assert detail["entry"]["eid"] == e["eid"] and detail["preview"]["blocked"] == []
    assert {w["code"] for w in detail["preview"]["warnings"]} == {"owner_missing", "prompt_missing"}
    r = _restore(api, e["eid"])
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["restored"] == [SRC] and b["entry_removed"] and b["ground_truth"][SRC] == {
        "locked_at": "2026-10-18T00:31:37+00:00", "sha256": sha, "recorded_sha256": sha, "match": True}
    assert {w["code"] for w in b["warnings"]} == {"owner_missing", "prompt_missing"}
    assert digest(uploads / SRC) == before                                   # every byte, original id
    assert config.DATASET_ID != SRC                                           # never activated
    assert not (trash.root() / e["eid"]).exists() and trash.entries() == []
    assert prompt_versions.active_in(dataset._load_session(uploads / SRC)) == prompt_versions.system_default()
    # reappears in sessions and activity; the locked ground truth is still locked
    assert SRC in ids_listed() and SRC in [s["id"] for s in api.get("/api/sessions").json()]
    assert SRC in json.dumps(activity.per_user_overview())
    dataset.open_session(SRC)
    assert api.put("/api/ground-truth", json={"rows": []}).status_code == 409
    lines = audit_lines()
    assert [x["action"] for x in lines] == ["delete", "restore"]
    assert lines[1]["ids"] == [SRC] and lines[1]["manifest"]["restored_at"] and lines[1]["by"]["user_id"] == ADMIN.id


def test_restore_run_reattached_at_original_index_removed_runs_marked(uploads, as_user):
    as_user(ADMIN)
    api = TestClient(app)
    cid, kids = auto_parent(3)                                               # SRC = run 001, kids = runs 002..004
    r = api.post(f"/api/collections/{cid}/runs/delete",
                 json={"ids": [kids[0], kids[2]], "confirm": "delete 2 runs", "reason": "outage"})
    eid = r.json()["trash_eid"]
    assert collection._read(cid)["children"] == [kids[1]]
    # restore one of the two: back between, the entry stays with the other
    b = _restore(api, eid, ids=[kids[0]]).json()
    assert b["restored"] == [kids[0]] and not b["entry_removed"]
    rec = collection._read(cid)
    assert rec["children"] == [kids[0], kids[1]]
    rr = {x["session_id"]: x for x in rec["removed_runs"]}
    assert rr[kids[0]]["restored_at"] and rr[kids[0]]["restored_by"]["user_id"] == ADMIN.id
    assert rr[kids[2]]["restored_at"] is None and len(rec["removed_runs"]) == 2       # never erased
    assert api.get(f"/api/collections/{cid}").json()["removed_count"] == 1
    m = trash.entry(eid)
    assert [i["id"] for i in m["items"] if i["restored_at"]] == [kids[0]] and m["restored_at"] is None
    assert _restore(api, eid, ids=[kids[0]]).status_code == 422                # already restored
    assert _restore(api, eid).json()["entry_removed"]
    assert collection._read(cid)["children"] == kids
    # run 001 of the auto parent deleted alone, then restored: source_is_run again
    assert api.delete(f"/api/sessions/{SRC}").status_code == 200
    assert collection._read(cid)["source_is_run"] is False
    [e] = trash.entries()
    assert _restore(api, e["eid"]).status_code == 200
    rec = collection._read(cid)
    assert rec["source_is_run"] is True and "source_removed" not in rec and collection.run_ids(rec)[0] == SRC
    assert dataset._load_session(uploads / SRC)["collection"]["id"] == cid


def test_restore_run_parent_missing_409_or_standalone(uploads, as_user):
    as_user(ADMIN)
    api = TestClient(app)
    c = collection.create(SRC, "Parent", children=2)
    cid, kids = c["id"], c["child_ids"]
    assert api.delete(f"/api/sessions/{kids[0]}").status_code == 200
    run_eid = collection._read(cid)["removed_runs"][0]["trash_eid"]
    col = api.request("DELETE", f"/api/collections/{cid}", json={"confirm_name": "Parent"}).json()
    before = digest(uploads)
    r = _restore(api, run_eid)
    assert r.status_code == 409 and col["trash_eid"] in r.json()["detail"]    # names the entry holding the parent
    assert digest(uploads) == before
    pv = api.get(f"/api/admin/trash/{run_eid}").json()["preview"]
    assert pv["items"][0]["parent"] == {"id": cid, "status": "missing", "held_by": col["trash_eid"], "full": False}
    # the collection entry lists the run held elsewhere
    other = api.get(f"/api/admin/trash/{col['trash_eid']}").json()["preview"]["other_trash"]
    assert other == [{"id": kids[0], "eid": run_eid}]
    b = _restore(api, run_eid, standalone=True)
    assert b.status_code == 200 and b.json()["results"][0]["standalone"]
    s = dataset._load_session(uploads / kids[0])
    assert "collection" not in s and s["former_collection"]["id"] == cid
    assert kids[0] in ids_listed()


def test_restore_collection_with_members(uploads, as_user):
    as_user(ADMIN)
    api = TestClient(app)
    cid, kids = auto_parent(2)
    before = {k: digest(uploads / k) for k in [SRC] + kids}
    col = api.request("DELETE", f"/api/collections/{cid}", json={"confirm_name": "XTB · 1"}).json()
    assert col["complete"] and not ids_listed()
    eid = col["trash_eid"]
    # parent and run 002 only: run 001 and 003 stay in the trash
    b = _restore(api, eid, ids=[kids[0]]).json()
    assert b["collection_restored"] and b["restored"] == [kids[0]] and not b["entry_removed"]
    rec = collection._read(cid)
    assert rec["children"] == [kids[0]] and rec["source_is_run"] is False and rec["source_removed"]
    assert [x["id"] for x in api.get("/api/collections").json()] == [cid]
    b = _restore(api, eid).json()                                            # the rest: into the live parent
    assert sorted(b["restored"]) == sorted([SRC, kids[1]]) and b["entry_removed"] and not b["collection_restored"]
    rec = collection._read(cid)
    assert rec["children"] == kids and rec["source_is_run"] is True and "source_removed" not in rec
    assert {k: digest(uploads / k) for k in before} == before
    assert api.get(f"/api/collections/{cid}").json()["children"] == 3


def test_restore_id_conflict_409_nothing_changed(uploads, as_user):
    as_user(ADMIN)
    api = TestClient(app)
    c = collection.create(SRC, "Clash", children=2)
    cid, kids = c["id"], c["child_ids"]
    col = api.request("DELETE", f"/api/collections/{cid}", json={"confirm_name": "Clash"}).json()
    (uploads / kids[1]).mkdir()                                              # someone took one id meanwhile
    before = digest(uploads)
    r = _restore(api, col["trash_eid"])
    assert r.status_code == 409 and kids[1] in r.json()["detail"]
    assert digest(uploads) == before and not (collection.root() / cid).exists()   # parent not moved either
    assert trash.entry(col["trash_eid"])["restored_at"] is None
    (uploads / kids[1]).rmdir()
    assert _restore(api, col["trash_eid"]).status_code == 200
    assert _restore(api, col["trash_eid"]).status_code == 404               # entry gone once empty


def test_purge_typed_confirm_permanent_and_audited(uploads, as_user, monkeypatch):
    as_user(ADMIN)
    api = TestClient(app)
    assert api.delete(f"/api/sessions/{SRC}").status_code == 200
    [e] = trash.entries()
    eid = e["eid"]
    for bad in ("", "yes", eid[:-1]):
        assert _purge(api, eid, bad).status_code == 422
    assert (trash.root() / eid).is_dir()
    removed = []
    real = shutil.rmtree
    monkeypatch.setattr(shutil, "rmtree", lambda p, *a, **k: (removed.append(p), real(p, *a, **k)))
    r = _purge(api, eid, eid)
    assert r.status_code == 200, r.text
    assert r.json()["ids"] == [SRC] and r.json()["bytes"] > 0
    assert removed == [(trash.root() / eid).resolve()]                     # only the entry folder, under the root
    assert not (trash.root() / eid).exists() and not (uploads / SRC).exists() and trash.entries() == []
    assert audit_lines()[-1]["action"] == "purge" and audit_lines()[-1]["eid"] == eid
    assert _purge(api, eid, eid).status_code == 404
    assert api.get("/api/admin/trash").json()["count"] == 0


def test_trash_routes_permissions_409_and_traversal(uploads, as_user, monkeypatch):
    from app import jobs
    as_user(ADMIN)
    api = TestClient(app)
    cid, kids = auto_parent(1)
    assert api.delete(f"/api/sessions/{kids[0]}").status_code == 200
    [e] = trash.entries()
    eid = e["eid"]
    calls = [lambda: api.get("/api/admin/trash"), lambda: api.get(f"/api/admin/trash/{eid}"),
             lambda: _restore(api, eid), lambda: _purge(api, eid, eid)]
    for user, code in ((BRAND, 403), (TESTER, 403), (None, 401)):
        as_user(user)
        assert [f().status_code for f in calls] == [code] * 4
    as_user(ADMIN)
    before = digest(uploads)
    monkeypatch.setattr(jobs, "running", lambda: True)
    assert _restore(api, eid).status_code == 409 and _purge(api, eid, eid).status_code == 409
    monkeypatch.setattr(jobs, "running", lambda: False)
    (collection.root() / cid / "test_summary.json").write_text(json.dumps({"children": {SRC: {"status": "running"}}}))
    assert _restore(api, eid).status_code == 409 and _purge(api, eid, eid).status_code == 409
    (collection.root() / cid / "test_summary.json").unlink()
    assert digest(uploads) == before
    for bad in ("..", "x", eid + "x", "_trash", "%2e%2e", "20260101-000000-000000-..", "20260101-000000-000000-nope"):
        assert api.get(f"/api/admin/trash/{bad}").status_code == 404, bad
        assert _restore(api, bad).status_code == 404, bad
        assert _purge(api, bad, bad).status_code == 404, bad
    with pytest.raises(KeyError):
        trash.purge("../" + eid)
    assert (trash.root() / eid).is_dir() and _restore(api, eid).status_code == 200
