"""Pytest configuration and shared test fixtures for PartGram tests."""

from __future__ import annotations

import json
import os
import sys

# Tests never reach a real database or object store. Blank (not deleted), so a .env cannot set them again on import.
for _k in ("DATABASE_URL", "S3_ENDPOINT", "S3_ACCESS_KEY", "S3_SECRET_KEY", "S3_BUCKET", "REQUIRE_JWT_SECRET"):
    os.environ[_k] = ""
# The same provider, model and (fake) key everywhere, so a result never depends on the developer's .env.
os.environ.update(LLM_PROVIDER="anthropic", LLM_MODEL="claude-offline-default", ANTHROPIC_API_KEY="offline-test-key")

import pytest
from fastapi.testclient import TestClient

from app import auth, collection, config, jobs, trash, prompt_versions as pv
from app.auth import Role, User
from app.main import app


@pytest.fixture
def admin_user() -> User:
    u = auth.get_user_by_email("admin@partgram.ai")
    if u:
        return User(id=u.id, email=u.email, name=u.name, role=u.role, brand_name=u.brand_name)
    return User(id="user_admin", email="admin@partgram.ai", name="Admin", role=Role.ADMIN)


@pytest.fixture
def brand_user_nike() -> User:
    u = auth.get_user_by_email("brand@nike.la")
    if u:
        return User(id=u.id, email=u.email, name=u.name, role=u.role, brand_name=u.brand_name)
    return User(id="user_nike", email="brand@nike.la", name="Nike Brand", role=Role.BRAND, brand_name="Nike")


@pytest.fixture
def brand_user_adidas() -> User:
    u = auth.get_user_by_email("brand@adidas.la")
    if u:
        return User(id=u.id, email=u.email, name=u.name, role=u.role, brand_name=u.brand_name)
    return User(id="user_adidas", email="brand@adidas.la", name="Adidas Brand", role=Role.BRAND, brand_name="Adidas")


def login_headers(user: User) -> dict[str, str]:
    """The Authorization header of `user`. A token counts only while its account exists (SEC-002), so the account is
    added to the test's temp users file when it is missing."""
    users = auth.load_users()
    if user.id not in {u.id for u in users}:
        auth.save_users(users + [auth.UserInDB(**user.model_dump(), password_hash="salt:x")])
    return {"Authorization": f"Bearer {auth.create_access_token(user)}"}


@pytest.fixture
def admin_token(admin_user: User) -> str:
    return auth.create_access_token(admin_user)


@pytest.fixture
def brand_nike_token(brand_user_nike: User) -> str:
    return auth.create_access_token(brand_user_nike)


@pytest.fixture
def brand_adidas_token(brand_user_adidas: User) -> str:
    return auth.create_access_token(brand_user_adidas)


@pytest.fixture
def admin_headers(admin_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture
def brand_nike_headers(brand_nike_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {brand_nike_token}"}


@pytest.fixture
def brand_adidas_headers(brand_adidas_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {brand_adidas_token}"}


@pytest.fixture
def unauth_client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def admin_client(admin_headers: dict[str, str]) -> TestClient:
    return TestClient(app, headers=admin_headers)


@pytest.fixture
def brand_nike_client(brand_nike_headers: dict[str, str]) -> TestClient:
    return TestClient(app, headers=brand_nike_headers)


@pytest.fixture
def brand_adidas_client(brand_adidas_headers: dict[str, str]) -> TestClient:
    return TestClient(app, headers=brand_adidas_headers)

# --- Real uploads/ guard (TEST-001) -------------------------------------------------------------------------------
# The real uploads/ holds the user's sessions and a live server on :8000 may write there while the suite runs, so
# the guard never snapshots it. Instead (1) every test gets its own temp uploads/ by default (isolate_uploads), and
# (2) an audit hook (sys.addaudithook) sees every file write *this test process* makes: a write, mkdir, rename, delete
# or rmtree under the real uploads/ raises PermissionError at the call site and fails the test. The live server is
# another process, so its activity can never trip the hook.
REAL_UPLOADS = config.ROOT / "uploads"                       # taken at import, before any test moves config.UPLOADS
_REAL_PREFIXES = tuple({os.path.abspath(REAL_UPLOADS), os.path.realpath(REAL_UPLOADS)})
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
_ONE_PATH = {"os.mkdir", "os.remove", "os.rmdir", "shutil.rmtree", "os.truncate", "os.chmod", "os.utime"}
_SRC_DST = {"os.rename", "shutil.move"}                       # both ends change
_DST = {"shutil.copyfile", "shutil.copytree", "os.link", "os.symlink"}   # the source is only read
_guard = {"on": False, "test": None, "hits": []}


def _in_real_uploads(p) -> bool:
    if p is None or isinstance(p, int):
        return False
    try:
        s = os.path.abspath(os.fsdecode(p))
    except (TypeError, ValueError):
        return False
    return any(s == r or s.startswith(r + os.sep) for r in _REAL_PREFIXES)


def _audit(event, args):
    if not _guard["on"]:
        return
    if event == "open":
        paths = args[:1] if isinstance(args[2], int) and args[2] & _WRITE_FLAGS else ()
    elif event in _ONE_PATH:
        if event in ("os.remove", "os.rmdir") and args[-1] not in (None, -1):
            return                                           # relative to a dir fd (rmtree internals); rmtree itself is checked
        paths = args[:1]
    elif event in _SRC_DST:
        paths = args[:2]
    elif event in _DST:
        paths = args[1:2]
    else:
        return
    hits = [os.fsdecode(p) for p in paths if _in_real_uploads(p)]
    if hits:
        _guard["hits"].append((_guard["test"], event, hits))
        raise PermissionError(f"test wrote to the real uploads/ ({event} {hits}); use the temp config.UPLOADS")


sys.addaudithook(_audit)                                     # cannot be removed; inert until the session fixture turns it on


def _app_paths() -> dict:
    """Every path the app derives from config.UPLOADS or the open session; none may point into the real uploads/."""
    out = {k: getattr(config, k) for k in ("UPLOADS", "DATA", "MEDIA", "RUNS", "DECISIONS_LOG")}
    out.update({"trash.root()": trash.root(), "collection.root()": collection.root(),
                "jobs.bulk_root()": jobs.bulk_root(), "pv._lib_path()": pv._lib_path()})
    return out


def _assert_not_real(when: str):
    bad = {k: str(v) for k, v in _app_paths().items() if v is not None and _in_real_uploads(v)}
    assert not bad, f"{when}: app paths point into the real uploads/: {bad}"


def _take_hits(nodeid):
    hits, _guard["hits"][:] = list(_guard["hits"]), []
    assert not hits, f"{nodeid} wrote to the real uploads/: {hits}"


@pytest.fixture(scope="session", autouse=True)
def real_uploads_write_guard():
    _guard["on"] = True
    try:
        yield
    finally:
        _guard["on"] = False
    _take_hits("test session")                               # e.g. a background thread that wrote after its test ended


@pytest.fixture(autouse=True)
def isolate_uploads(request, tmp_path_factory, real_uploads_write_guard):
    """Point config.UPLOADS at a fresh temp folder for every test (trash, collections, bulk jobs and the prompt library
    all derive from it at call time) and restore the open-session paths afterwards. Tests that set their own temp
    UPLOADS keep working; the paths are checked at setup and teardown. Uses its own MonkeyPatch so a test calling
    monkeypatch.undo() falls back to this temp folder, not to the real uploads/."""
    mp = pytest.MonkeyPatch()
    for k in ("UPLOADS", "DATASET_ID", "DATA", "MEDIA", "RUNS", "DECISIONS_LOG"):
        mp.setattr(config, k, getattr(config, k))           # restored after the test
    up = tmp_path_factory.mktemp("uploads")                  # outside tmp_path: tests use tmp_path as their own UPLOADS
    mp.setattr(config, "UPLOADS", up)
    _guard["test"] = request.node.nodeid
    try:
        _assert_not_real("setup")
        yield up
        _assert_not_real("teardown")
        _take_hits(request.node.nodeid)
    finally:
        mp.undo()


@pytest.fixture(autouse=True)
def isolate_users_file(tmp_path, monkeypatch):
    """Isolate users.json in a temp directory so tests never read or write the real data/users.json.
    The temp file starts from the built-in seed users (auth._DEFAULT_SEED_USERS), not from the real file:
    the real accounts belong to the user and must never be read, copied, stashed or changed by tests."""
    test_users_file = tmp_path / "users.json"
    test_users_file.write_text(json.dumps({"users": auth._DEFAULT_SEED_USERS}, indent=2), encoding="utf-8")
    monkeypatch.setattr(auth, "USERS_FILE", test_users_file)


@pytest.fixture(autouse=True)
def isolate_prompt_library(tmp_path_factory, monkeypatch, isolate_uploads):
    """Point the global prompt library (uploads/_prompts/library.json) at a temp file so no test reads or
    mutates the real one (e.g. setting the production prompt). It starts empty and already migrated, so the
    one-time import never rewrites sessions; production is the built-in P6. Tests that move
    config.UPLOADS to their own temp folder keep their library under it, as before."""
    default_uploads = isolate_uploads
    test_lib = tmp_path_factory.mktemp("prompt_library") / "library.json"   # outside tmp_path: tests use it as UPLOADS
    test_lib.write_text(json.dumps({"next": 2, "versions": [], "migrated": True,
                                    "system_default_prompt": pv.DEFAULT_ACTIVE}), encoding="utf-8")
    monkeypatch.setattr(pv, "_lib_path", lambda: test_lib if config.UPLOADS == default_uploads
                        else config.UPLOADS / "_prompts" / "library.json")



@pytest.fixture(autouse=True)
def auto_auth_for_legacy_tests(request: pytest.FixtureRequest):
    """Automatically authenticate legacy tests as Admin, while preserving strict auth in test_auth_rbac_offline."""
    if any(k in request.module.__name__ for k in ("test_auth_rbac", "test_auth_login_ui", "test_user_management", "test_mandated_prompt", "test_normal_user_pipeline", "test_blind_review", "test_admin_session_parity", "test_collection_auth")):
        yield
        return

    admin = auth.User(id="user_admin", email="admin@partgram.ai", name="System Admin", role=Role.ADMIN)
    app.dependency_overrides[auth.get_current_user] = lambda: admin
    app.dependency_overrides[auth.get_current_user_optional] = lambda: admin
    app.dependency_overrides[auth.require_admin] = lambda: admin
    try:
        yield
    finally:
        app.dependency_overrides.pop(auth.get_current_user, None)
        app.dependency_overrides.pop(auth.get_current_user_optional, None)
        app.dependency_overrides.pop(auth.require_admin, None)

