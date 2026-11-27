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
