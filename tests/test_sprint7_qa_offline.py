"""QA gap tests for sprint-7 (recoverable deletes, FEAT-015..017, TASK-7-07). Tmp uploads; users injected with
dependency overrides, never data/users.json. No key or network."""

import ast
import os
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import collection, config, dataset, trash
from app.main import app
from tests.test_claude_code import SRC, uploads  # noqa: F401
from tests.test_collection_delete_permissions_offline import (ADMIN, BRAND, as_user,  # noqa: F401
                                                              auto_parent, digest, ids_listed)
from tests.test_trash_restore_offline import _patch_session


def _restore(api, eid, **body):
    return api.post(f"/api/admin/trash/{eid}/restore", json=body)


@pytest.mark.xfail(reason="BUG: DELETE /api/sessions/{id} accepts a request with no login (get_current_user_optional + "
                          "_check_session_access returns early for None), so anyone can trash any session; "
                          "TASK-7-01 says admin or owning brand only", strict=True)
def test_unauthenticated_session_delete_is_refused(uploads, as_user):
    _patch_session(SRC, owner_id=BRAND.id)
    as_user(None)
    r = TestClient(app).delete(f"/api/sessions/{SRC}")
    assert r.status_code == 401, r.text
    assert (uploads / SRC).is_dir() and not trash.entries()


def test_partial_collection_move_with_run001_restores_cleanly(uploads, as_user, monkeypatch):
    """The parent folder fails to move after every run moved (auto parent, run 001 included): a retry finishes in a
    second entry, the first entry's runs are blocked until the parent is back, then everything returns as it was."""
    as_user(ADMIN)
    api = TestClient(app)
    cid, kids = auto_parent(2)
    before = {k: digest(uploads / k) for k in [SRC] + kids}
    real = os.rename

    def flaky(src, dst):
        if os.path.basename(str(dst)) == cid:
            raise OSError("parent stuck")
        return real(src, dst)
    monkeypatch.setattr(trash.os, "rename", flaky)
    b = api.request("DELETE", f"/api/collections/{cid}", json={"confirm_name": "XTB · 1"}).json()
    assert not b["complete"] and not b["collection_moved"] and sorted(b["moved"]) == sorted(kids + [SRC])
    first = b["trash_eid"]
    assert collection._read(cid)["children"] == [] and not ids_listed()
    monkeypatch.setattr(trash.os, "rename", real)
    b2 = api.request("DELETE", f"/api/collections/{cid}", json={"confirm_name": "XTB · 1"}).json()
    assert b2["complete"] and b2["collection_moved"] and b2["moved"] == []
    second = b2["trash_eid"]
    r = _restore(api, first)
    assert r.status_code == 409 and second in r.json()["detail"]                # names the entry holding the parent
    assert _restore(api, second).status_code == 200
    assert _restore(api, first).status_code == 200
    rec = collection._read(cid)
    assert rec["children"] == kids and rec["source_is_run"] is True and "source_removed" not in rec
    assert {k: digest(uploads / k) for k in before} == before                   # locked ground truth bytes unchanged
    assert trash.entries() == []


def test_purge_refuses_symlinked_entry_pointing_outside_trash(uploads, as_user, tmp_path):
    as_user(ADMIN)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / trash.MANIFEST).write_text('{"eid": "x", "items": []}')
    (outside / "keep.txt").write_text("user data")
    trash.root().mkdir(parents=True, exist_ok=True)
    eid = "20990101-000000-000000-evil"
    (trash.root() / eid).symlink_to(outside, target_is_directory=True)
    with pytest.raises(KeyError):
        trash.purge(eid)
    r = TestClient(app).request("DELETE", f"/api/admin/trash/{eid}", json={"confirm": eid})
    assert r.status_code == 404
    assert (outside / "keep.txt").read_text() == "user data"


def test_brand_single_delete_of_run001_then_restore_rejoins_parent(uploads, as_user):
    _patch_session(SRC, owner_id=BRAND.id)
    cid, kids = auto_parent(1)
    as_user(BRAND)
    api = TestClient(app)
    assert api.delete(f"/api/sessions/{SRC}").status_code == 200
    rec = collection._read(cid)
    assert rec["source_is_run"] is False and rec["source_removed"] and rec["children"] == kids
    [row] = rec["removed_runs"]
    assert row["session_id"] == SRC and row["via"] == "single" and row["by"]["user_id"] == BRAND.id
    as_user(ADMIN)
    [e] = trash.entries()
    assert _restore(api, e["eid"]).status_code == 200
    rec = collection._read(cid)
    assert rec["source_is_run"] is True and "source_removed" not in rec and rec["children"] == kids
    assert rec["removed_runs"][0]["restored_at"]                                   # audit trail kept, marked restored


def test_concurrent_delete_and_restore_do_not_deadlock(uploads, as_user):
    """Lock order: collection delete and restore take collection._eval_lock then trash._lock; a single delete takes
    trash._lock only. Run them side by side and require every thread to finish."""
    as_user(ADMIN)
    c1 = collection.create(SRC, "One", children=2)
    c2 = collection.create(SRC, "Two", children=2)
    m = collection.delete(c1["id"], by=None)
    errors = []

    def go(f):
        try:
            f()
        except Exception as e:                                               # noqa: BLE001
            errors.append(e)
    jobs = [lambda: trash.restore(m["eid"]), lambda: collection.delete(c2["id"]),
            lambda: dataset.delete_session(SRC)]
    threads = [threading.Thread(target=go, args=(f,), daemon=True) for f in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)
    assert not any(t.is_alive() for t in threads), "a delete/restore thread is stuck (lock order)"
    assert not errors, errors
    assert sorted(ids_listed()) == sorted(c1["child_ids"])


def test_trash_module_makes_no_llm_calls_and_does_not_parse_answer_keys():
    src = Path(config.ROOT / "app" / "trash.py").read_text(encoding="utf-8")
    names = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.ImportFrom):
            names |= {a.name for a in node.names} | {node.module or ""}
        elif isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
    assert not names & {"llm", "anthropic", "openai", "evaluate", "scoring", "vision", "pandas", "csv"}
