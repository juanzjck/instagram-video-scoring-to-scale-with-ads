"""SEC-002, SEC-003, SEC-005: every route needs a login unless it is on the public list, a token counts only while its
account exists, and media opens with a signed link or a login. Real login checks; temp uploads and users; no network."""

import json
import re
import shutil
import subprocess

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app import auth, config, dataset, main, pipeline
from app.auth import Role, User
from app.main import app

JS = (config.STATIC / "app.js").read_text(encoding="utf-8")
VID, SID, OTHER = "v1", "20260101-000000-aaaaaa", "20260101-000000-bbbbbb"
NIKE = User(id="user_nike", email="brand@nike.la", name="Nike", role=Role.BRAND, brand_name="Nike")
ADIDAS = User(id="user_adidas", email="brand@adidas.la", name="Adidas", role=Role.BRAND, brand_name="Adidas")
ADMIN = User(id="user_admin", email="admin@partgram.ai", name="Admin", role=Role.ADMIN)
TESTER = User(id="user_tess", email="tess@partgram.ai", name="Tess", role=Role.TESTER)


@pytest.fixture(autouse=True)
def real_login():
    """Drop the admin login conftest gives to older tests, and add a tester account to the temp users file."""
    for dep in (auth.get_current_user, auth.get_current_user_optional, auth.require_admin):
        app.dependency_overrides.pop(dep, None)
    auth.save_users(auth.load_users() + [auth.UserInDB(**TESTER.model_dump(), password_hash="salt:x")])


def as_(user):
    return TestClient(app, headers={"Authorization": f"Bearer {auth.create_access_token(user)}"})


def _session(sid, content):
    root = config.UPLOADS / sid
    (root / "runs" / VID / "frames").mkdir(parents=True)
    (root / "runs" / VID / "frames" / "f1.jpg").write_bytes(content)
    (root / "runs" / VID / "clip.mp4").write_bytes(content)
    (root / "runs" / VID / "score_p6.json").write_text('{"verdict": "SCALE"}')
    (root / "session.json").write_text(json.dumps({"id": sid, "name": sid, "owner_id": "user_nike"}))


@pytest.fixture
def sessions(monkeypatch):
    """Two sessions with different files; SID is open. Both hold one video."""
    _session(SID, b"FIRST")
    _session(OTHER, b"SECOND")
    monkeypatch.setattr(main.ingest, "load_inputs", lambda: ({VID: {"video_id": VID}}, None))
    monkeypatch.setattr(main.ingest, "clip_path", lambda vid: config.RUNS / vid / "clip.mp4")
    for k, v in config.session_paths(SID).items():
        monkeypatch.setattr(config, k, v)
    return SID


def test_every_route_needs_a_login_unless_listed():
    anon, seen = TestClient(app, raise_server_exceptions=False), set()
    for r in app.routes:
        if not isinstance(r, APIRoute):
            continue
        for method in r.methods:
            seen.add((method, r.path))
            if (method, r.path) in main.PUBLIC_ROUTES:
                continue
            res = anon.request(method, re.sub(r"\{[^}]+\}", "1", r.path))
            assert res.status_code == 401, (method, r.path, res.status_code)
    assert len(seen) > 100 and main.PUBLIC_ROUTES <= seen              # the list names no route that is gone
    assert {getattr(r, "path", None) for r in app.routes if not isinstance(r, APIRoute)} == {
        "/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc", "/static"}


def test_public_routes_still_answer_without_a_login():
    anon = TestClient(app)
    assert anon.get("/").status_code == 200 and anon.get("/static/app.js").status_code == 200
    assert anon.get("/healthz").status_code == 200
    assert anon.post("/api/auth/login", json={"email": "admin", "password": "wrong"}).json()["detail"] == "Invalid email or password"
    assert "review token" in anon.get("/api/blind-review/x/videos").json()["detail"]


def test_a_deleted_or_demoted_account_loses_access_at_once():
    nike, admin = as_(NIKE), as_(ADMIN)
    assert nike.get("/api/sessions").status_code == 200 and admin.get("/api/admin/users").status_code == 200
    auth.save_users([u.model_copy(update={"role": Role.BRAND}) if u.id == ADMIN.id else u
                     for u in auth.load_users() if u.id != NIKE.id])
    assert nike.get("/api/sessions").status_code == 401 and nike.get("/api/auth/me").status_code == 401
    assert admin.get("/api/admin/users").status_code == 403             # the token still says admin


def test_a_review_link_token_is_not_a_login():
    c = TestClient(app, headers={"Authorization": f"Bearer {auth.create_review_token(SID)}"})
    assert c.get("/api/sessions").status_code == 401


def test_media_needs_a_signed_link_or_the_right_login(sessions):
    anon = TestClient(app)
    for path in (f"/api/videos/{VID}/clip", f"/api/videos/{VID}/captions.vtt", f"/artifacts/{VID}/frames/f1.jpg"):
        assert anon.get(path).status_code == 401, path
        assert as_(TESTER).get(path).status_code == 403, path
        assert as_(ADIDAS).get(path).status_code == 403, path
        assert as_(NIKE).get(path).status_code == as_(ADMIN).get(path).status_code == 200, path
        assert anon.get(auth.sign_media_url(path + "?v=1", SID)).status_code == 200, path


def test_a_signed_link_opens_one_file_of_one_session(sessions, monkeypatch):
    anon, path = TestClient(app), f"/artifacts/{VID}/frames/f1.jpg"
    url = auth.sign_media_url(path, SID)
    assert anon.get(url).content == b"FIRST"
    assert anon.get(auth.sign_media_url(path, OTHER)).content == b"SECOND"           # not the open session's file
    assert anon.get(auth.sign_media_url(f"/api/videos/{VID}/clip", OTHER)).content == b"SECOND"
    q = url.split("?")[1]
    assert anon.get(f"/api/videos/{VID}/clip?{q}").status_code == 403                # another file
    assert anon.get(url.replace(SID, OTHER)).status_code == 403                      # another session
    assert anon.get(url[:-1] + ("0" if url[-1] != "0" else "1")).status_code == 403
    assert anon.get(re.sub(r"exp=\d+", "exp=99999999999", url)).status_code == 403
    assert anon.get(url.split("&sig")[0]).status_code == 401
    assert anon.get(path + f"?sid={SID}&exp=1&sig=%C3%A9").status_code == 403         # not ASCII: refused, no 500
    assert anon.get(auth.sign_media_url(f"/artifacts/{VID}/score_p6.json", SID)).status_code == 404
    now = auth.time.time()
    monkeypatch.setattr(auth.time, "time", lambda: now + 14 * 3600)
    assert anon.get(url).status_code == 403


def test_payload_links_are_signed(sessions, monkeypatch):
    (config.RUNS / "video_urls.json").write_text("{}")
    anon = TestClient(app)
    for url in (pipeline._frame_url(VID, "f1.jpg"), dataset._viewer(VID, {}) ["clip"]):
        assert "&sig=" in url and anon.get(url).content == b"FIRST", url
    assert pipeline._frame_url(VID, None) is None
    monkeypatch.setattr(main.ingest, "clip_path", lambda vid: None)
    assert dataset._viewer(VID, {})["clip"] is None


def test_page_sends_the_login_with_downloads_and_the_last_save():
    assert "navigator.sendBeacon" not in JS
    assert not re.search(r'href="/api/[^"]*" download', JS) and JS.count("data-download") >= 7
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    a, b = JS.index("async function downloadFile"), JS.index('document.addEventListener("click", (ev) => {\n  const a = ev.target.closest?.("a[data-download]")')
    code = JS[a:b] + """
let currentAuthToken = "T", saved = [], sent = [], answer;
const repTriggerBlobDownload = (blob, name) => saved.push(name);
globalThis.setTimeout = () => {};
globalThis.fetch = async (u, o) => { sent.push([u, o.headers.Authorization]); return answer; };
const link = () => ({ dataset: {}, textContent: "Get", getAttribute: () => "/api/x" });
const res = (cd) => ({ ok: true, headers: { get: () => cd }, blob: async () => "b" });
(async () => {
  let a = link(); answer = res('attachment; filename="a.zip"'); await downloadFile(a);
  answer = res("attachment; filename*=utf-8''campa%C3%B1a.zip"); await downloadFile(a);
  const ok = a.textContent;
  a = link(); answer = { ok: false, statusText: "x", json: async () => ({ detail: "nope" }) }; await downloadFile(a);
  console.log(JSON.stringify({ saved, sent, ok, bad: a.textContent, busy: a.dataset.busy ?? null }));
})();"""
    out = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert out == {"saved": ["a.zip", "campaña.zip"], "sent": [["/api/x", "Bearer T"]] * 3, "ok": "Get",
                   "bad": "Download failed: nope", "busy": None}
