"""Offline tests: a brand cannot read or change another brand's data through the open session (one per server) or a
collection, and a form saved by a brand belongs to that brand. Real Bearer tokens: the clients fixture drops the
conftest auto-admin override. No key or network."""

import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from app import auth, collection, config, dataset, jobs
from app.main import app
from tests.test_claude_code import SRC, uploads  # noqa: F401

READS = ["/api/dataset", "/api/session", "/api/ground-truth", "/api/manual-review?reviewer=Ana", "/api/reviews",
         "/api/decisions", "/api/campaigns", "/api/campaigns/c1/recap", "/api/videos/v1/summary", "/api/videos",
         "/api/videos/v1/card"]
WRITES = [("PUT", "/api/session", {"tables": {}, "name": "stolen"}), ("POST", "/api/dataset", {"tables": {}}),
          ("PUT", "/api/thresholds", {"min_hours": 1}), ("PUT", "/api/videos/v1/url", {"url": "https://example.com/a.mp4"}),
          ("PUT", "/api/manual-review", {"reviewer": "Ana", "rows": []}),
          ("POST", "/api/manual-review/submit", {"reviewer": "Ana", "rows": []}),
          ("DELETE", "/api/manual-review?reviewer=Ana", None), ("POST", "/api/campaigns/c1/recap", None)]


def _digest():
    return {str(p.relative_to(config.UPLOADS)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(config.UPLOADS.rglob("*")) if p.is_file()}


@pytest.fixture
def clients(uploads, admin_headers, brand_nike_headers, brand_adidas_headers):                       # noqa: F811
    """SRC belongs to Nike and is the open session."""
    for dep in (auth.get_current_user, auth.get_current_user_optional, auth.require_admin):
        app.dependency_overrides.pop(dep, None)
    p = config.UPLOADS / SRC / "session.json"
    p.write_text(json.dumps(json.loads(p.read_text()) | {"owner_id": "user_nike"}))
    dataset._activate(SRC)
    return {k: TestClient(app, headers=h, raise_server_exceptions=False) for k, h in
            (("admin", admin_headers), ("nike", brand_nike_headers), ("adidas", brand_adidas_headers))}


def test_another_brand_cannot_read_the_open_session(clients):
    for path in READS:
        assert clients["adidas"].get(path).status_code == 403, path
        for who in ("nike", "admin"):
            assert clients[who].get(path).status_code != 403, (who, path)


def test_another_brand_cannot_change_the_open_session(clients):
    before = _digest()
    for method, path, body in WRITES:
        assert clients["adidas"].request(method, path, json=body).status_code == 403, (method, path)
    r = clients["adidas"].post("/api/videos/v1/clip", files={"file": ("a.mp4", b"x", "video/mp4")})
    assert r.status_code == 403
    assert _digest() == before


def test_collections_of_another_brand_are_hidden(clients):
    cid = collection.create(SRC, "Nike runs", children=1)["id"]
    for path in (f"/api/collections/{cid}", f"/api/collections/{cid}/evaluation", f"/api/collections/{cid}/reviews"):
        assert clients["adidas"].get(path).status_code == 403, path
        assert clients["nike"].get(path).status_code == 200, path
    assert clients["adidas"].get("/api/collections").json() == []
    assert [c["id"] for c in clients["nike"].get("/api/collections").json()] == [cid]
    assert [c["id"] for c in clients["admin"].get("/api/collections").json()] == [cid]
    assert clients["adidas"].get("/api/collections/col-nope").status_code == 404


def test_job_status_hides_another_brands_verdicts(clients, monkeypatch):
    snap = {"running": True, "session_id": SRC, "done": 1, "total": 3, "videos": {"v1": {"state": "done", "verdict": "SCALE"}}}
    monkeypatch.setattr(jobs, "snapshot", lambda: json.loads(json.dumps(snap)))
    other = clients["adidas"].get("/api/pipeline/status").json()
    assert other["videos"] == {} and other["done"] == 1
    assert clients["nike"].get("/api/pipeline/status").json()["videos"] == snap["videos"]


def test_a_form_saved_by_a_brand_belongs_to_it(clients):
    config.activate(None)
    sid = clients["adidas"].put("/api/session", json={"tables": {}, "name": "Draft"}).json()["id"]
    owner = lambda: json.loads((config.UPLOADS / sid / "session.json").read_text())["owner_id"]
    assert owner() == "user_adidas"
    assert sid in [s["id"] for s in clients["adidas"].get("/api/sessions").json()]
    assert sid not in [s["id"] for s in clients["nike"].get("/api/sessions").json()]
    assert clients["admin"].put("/api/session", json={"tables": {}}).status_code == 200      # an admin edit keeps the owner
    assert owner() == "user_adidas"


def test_a_blind_link_never_switches_the_open_session(clients, unauth_client):
    """The public link used to open its session for the whole server; both sessions here have the same video ids."""
    other = dataset.copy_session(SRC)["id"]
    frames = config.UPLOADS / other / "runs" / "v1" / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    (frames / "f1.jpg").write_bytes(b"LINKED SESSION")
    (config.UPLOADS / other / "runs" / "v1" / "score_p6.json").write_text('{"verdict": "SCALE"}')
    token = clients["admin"].post(f"/api/sessions/{other}/review-links", json={"reviewer_name": "Guest"}).json()["token"]
    base = f"/api/blind-review/{token}"
    src_log = config.UPLOADS / SRC / "runs" / "decisions.jsonl"
    before = src_log.read_bytes() if src_log.exists() else None

    assert unauth_client.get(f"{base}/videos").json()["session_id"] == other
    card = unauth_client.get(f"{base}/videos/v1/card").json()
    urls = [card["video_url"], card["captions_url"], *(f["url"] for f in card["frames"])]
    assert all(u is None or u.startswith(base) for u in urls), urls
    assert unauth_client.get(f"{base}/artifacts/v1/frames/f1.jpg").content == b"LINKED SESSION"
    for bad in ("..%2Fscore_p6.json", "x%00.png", "..%2F..%2F..%2Fsession.json"):
        assert unauth_client.get(f"{base}/artifacts/v1/frames/{bad}").status_code == 404, bad
    r = unauth_client.post(f"{base}/videos/v1/decision", json={"verdict": "SCALE", "elapsed_ms": 5})
    assert r.status_code == 200, r.text

    assert config.DATASET_ID == SRC                                                       # still Nike's session
    assert (src_log.read_bytes() if src_log.exists() else None) == before
    logged = (config.UPLOADS / other / "runs" / "decisions.jsonl").read_text().splitlines()
    assert json.loads(logged[-1])["reviewer"] == "Guest"
