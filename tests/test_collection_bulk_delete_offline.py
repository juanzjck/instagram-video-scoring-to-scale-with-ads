"""Offline tests for bulk-deleting selected runs of one collection (TASK-7-03 / FEAT-016): admin only, every id must
be a run of the collection, run 001 of an auto parent refused, typed 'delete N runs' + reason, soft (trash),
removed_runs recorded and shown by the collection view and evaluation. Tmp uploads; users injected with dependency
overrides, never data/users.json. No key or network."""

import json

from fastapi.testclient import TestClient

from app import collection, config, jobs, trash
from app.main import app
from tests.test_claude_code import SRC, uploads  # noqa: F401
from tests.test_collection_delete_permissions_offline import (ADMIN, BRAND, TESTER, GHOST, as_user,  # noqa: F401
                                                              auto_parent, digest, ids_listed, sessions_digest)


def bulk(api, cid, ids, confirm=None, reason="flaky provider outage"):
    return api.post(f"/api/collections/{cid}/runs/delete",
                    json={"ids": ids, "confirm": confirm if confirm is not None else f"delete {len(set(ids))} runs",
                          "reason": reason})


def test_admin_deletes_selected_runs_only_sha256_untouched(uploads, as_user):
    as_user(ADMIN)
    api = TestClient(app)
    c = collection.create(SRC, "Bulk", children=3)
    cid, kids = c["id"], c["child_ids"]
    keep = {k: digest(uploads / k) for k in (SRC, kids[1])}
    gone = {k: digest(uploads / k) for k in (kids[0], kids[2])}
    pv = api.post(f"/api/collections/{cid}/runs/delete-preview", json={"ids": [kids[0], kids[2]]}).json()
    assert [m["id"] for m in pv["runs"]] == [kids[0], kids[2]] and pv["confirm"] == "delete 2 runs" and not pv["refused"]
    r = bulk(api, cid, [kids[0], kids[2]])
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["kind"] == "runs" and b["complete"] and b["moved"] == [kids[0], kids[2]] and not b["collection_moved"]
    assert collection._read(cid)["children"] == [kids[1]]     # the parent stays with the rest
    assert {k: digest(uploads / k) for k in keep} == keep      # every other session byte-identical
    folder = trash.root() / b["trash_eid"]
    assert {k: digest(folder / "sessions" / k) for k in gone} == gone
    assert ids_listed() == {SRC, kids[1]}
    e = trash.entry(b["trash_eid"])
    assert e["reason"] == "flaky provider outage" and e["cid"] == cid
    assert [i["collection"]["index"] for i in e["items"]] == [1, 3] and e["collection_snapshot"]["children"] == kids


def test_validation_422_nothing_moved(uploads, as_user):
    as_user(ADMIN)
    api = TestClient(app)
    c = collection.create(SRC, "Strict", children=2)
    other = collection.create(SRC, "Other", children=1)
    cid, kids = c["id"], c["child_ids"]
    before = sessions_digest()
    cases = [
        bulk(api, cid, [kids[0], SRC]),                        # the explicit parent's source is not one of its runs
        bulk(api, cid, [kids[0], other["child_ids"][0]]),      # a run of another collection
        bulk(api, cid, ["../" + kids[0]]),
        bulk(api, cid, []),
        bulk(api, cid, [kids[0]], confirm="delete 2 runs"),
        bulk(api, cid, [kids[0]], confirm="yes"),
        bulk(api, cid, [kids[0]], reason="   "),
        bulk(api, cid, [kids[0]], reason=""),
    ]
    assert [r.status_code for r in cases] == [422] * len(cases), [r.text for r in cases]
    assert api.post(f"/api/collections/{cid}/runs/delete-preview", json={"ids": []}).status_code == 422
    assert sessions_digest() == before and not trash.root().exists()
    r = bulk(api, cid, [kids[0], kids[0]], confirm="delete 1 runs")    # duplicates count once
    assert r.status_code == 200 and r.json()["moved"] == [kids[0]]
    assert bulk(api, GHOST, [kids[1]]).status_code == 404


def test_run_001_refused_when_source_is_run(uploads, as_user):
    as_user(ADMIN)
    api = TestClient(app)
    cid, kids = auto_parent(2)
    before = sessions_digest()
    r = bulk(api, cid, [SRC, kids[0]])
    assert r.status_code == 422 and "whole collection" in r.json()["detail"]
    assert sessions_digest() == before
    pv = api.post(f"/api/collections/{cid}/runs/delete-preview", json={"ids": [SRC, kids[0]]}).json()
    assert [x["id"] for x in pv["refused"]] == [SRC] and [m["id"] for m in pv["runs"]] == [kids[0]]
    r = bulk(api, cid, kids)                                   # every run but 001: the parent is kept
    assert r.status_code == 200 and sorted(r.json()["moved"]) == sorted(kids)
    rec = collection._read(cid)
    assert rec["children"] == [] and rec["source"] == SRC and rec["source_is_run"] and (uploads / SRC).is_dir()


def test_removed_runs_and_evaluation_count(uploads, as_user):
    as_user(ADMIN)
    api = TestClient(app)
    c = collection.create(SRC, "Audit", children=3)
    cid, kids = c["id"], c["child_ids"]
    r = bulk(api, cid, [kids[1]], confirm="delete 1 run", reason="run used the wrong ground truth")
    assert r.status_code == 200, r.text
    eid = r.json()["trash_eid"]
    view = api.get(f"/api/collections/{cid}").json()
    assert view["removed_count"] == 1 and view["children"] == 2 and kids[1] not in view["child_ids"]
    rr = view["removed_runs"][0]
    assert rr["session_id"] == kids[1] and rr["index"] == 2 and rr["reason"] == "run used the wrong ground truth"
    assert rr["by"] == {"user_id": ADMIN.id, "role": "admin"} and rr["trash_eid"] == eid and rr["at"] and rr["via"] == "bulk"
    assert rr["restored_at"] is None
    assert [x["removed_count"] for x in api.get("/api/collections").json()] == [1]
    ev = api.get(f"/api/collections/{cid}/evaluation").json()
    assert ev["removed_count"] == 1 and ev["removed_runs"][0]["reason"] == "run used the wrong ground truth"
    assert sorted(x["id"] for x in ev["runs"]) == sorted([kids[0], kids[2]])   # recomputed from the remaining runs
    line = [json.loads(x) for x in (trash.root() / trash.AUDIT).read_text().splitlines()][-1]
    assert line["kind"] == "runs" and line["reason"] == "run used the wrong ground truth" and line["ids"] == [kids[1]]
    # run numbers keep their gap: the next run is 004, not 002
    assert collection.next_index(cid) == 4


def test_permissions_and_409_while_running(uploads, as_user, monkeypatch):
    c = collection.create(SRC, "Perm", children=2)
    cid, kids = c["id"], c["child_ids"]
    api = TestClient(app)
    before = sessions_digest()
    for user, code in ((BRAND, 403), (TESTER, 403), (None, 401)):
        as_user(user)
        assert api.post(f"/api/collections/{cid}/runs/delete-preview", json={"ids": [kids[0]]}).status_code == code
        assert bulk(api, cid, [kids[0]]).status_code == code
    as_user(ADMIN)
    assert api.post(f"/api/collections/{cid}/runs/delete-preview", json={"ids": [kids[0]]}).status_code == 200
    monkeypatch.setattr(jobs, "running", lambda: True)
    assert bulk(api, cid, [kids[0]]).status_code == 409
    monkeypatch.setattr(jobs, "running", lambda: False)
    (collection.root() / cid / "test_summary.json").write_text(json.dumps({"children": {kids[1]: {"status": "running"}}}))
    assert bulk(api, cid, [kids[0]]).status_code == 409
    assert sessions_digest() == before | {f"_collections/{cid}/test_summary.json":
                                          sessions_digest()[f"_collections/{cid}/test_summary.json"]}
    assert not trash.root().exists()
    (collection.root() / cid / "test_summary.json").unlink()
    # the open selected session is closed
    from app import dataset
    dataset.open_session(kids[0])
    r = bulk(api, cid, [kids[0]])
    assert r.status_code == 200 and r.json()["closed_open_session"] and config.DATASET_ID is None
