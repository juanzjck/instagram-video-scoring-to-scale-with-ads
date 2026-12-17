"""app/store.py on real Postgres and S3 containers. Opt-in: skipped unless STORE_LIVE=1 and the STORE_TEST_* variables
point at THROWAWAY services (the tests drop every table in that database):

  STORE_LIVE=1 STORE_TEST_DATABASE_URL=... STORE_TEST_S3_ENDPOINT=... STORE_TEST_S3_ACCESS_KEY=... \\
  STORE_TEST_S3_SECRET_KEY=... STORE_TEST_PG_CONTAINER=<docker name> pytest -q tests/test_store_live.py
"""

import json
import os
import shutil
import subprocess
import sys
import time
import uuid

import pytest

from app import auth, config, store
from tests.test_store_offline import JPG, cli, put, session, tree

pytestmark = pytest.mark.skipif(os.environ.get("STORE_LIVE") != "1", reason="needs throwaway containers (STORE_LIVE=1)")


def wait(what, ok, timeout=15):
    t = time.monotonic()
    while not ok():
        assert time.monotonic() - t < timeout, f"timed out: {what}"
        time.sleep(0.1)
    return time.monotonic() - t


@pytest.fixture
def env(monkeypatch):
    for k in ("DATABASE_URL", "S3_ENDPOINT", "S3_ACCESS_KEY", "S3_SECRET_KEY"):
        monkeypatch.setenv(k, os.environ[f"STORE_TEST_{k}"])
    monkeypatch.setenv("S3_BUCKET", f"t-{uuid.uuid4().hex[:12]}")
    import psycopg
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as c:
        c.execute("drop schema public cascade; create schema public")
    yield
    store.stop()


@pytest.fixture
def loaded(env, tmp_path):
    src = tmp_path / "src"
    put(src, "active.txt", "")
    session(src, "s1")
    session(src, "s2", b"\xff\xd8other" * 9)
    put(src, "s1/runs/v1/llm/m--x/score_p6.json", '{"verdict": "SCALE", "score": 81, "prompt_id": "P6"}')
    put(src, "s1/odd.json", '{"a": "\\u0000"}')
    put(src, "_bulk/b1/job.json", '{"job_id": "b1", "status": "done", "settings": {"session_ids": ["s1"]}}')
    put(src, "_collections/c1/collection.json", '{"id": "c1", "children": "not a list"}')
    put(src, "_trash/deletions.jsonl", '{"at": "t0", "action": "delete", "by": null}\n')
    assert cli(None, "import", "--uploads", src, "--users", tmp_path / "users.json") == 0
    return src


def rows(sql):
    with store.backend().pool.connection() as c:
        return c.execute(sql).fetchall()


def test_import_verify_views_and_corruption(loaded, tmp_path, capsys):
    args = ("--uploads", loaded, "--users", tmp_path / "users.json")
    assert cli(None, "import", *args) == 3
    assert cli(None, "verify", *args) == 0
    capsys.readouterr()
    assert cli(None, "status", "--json") == 0
    assert json.loads(capsys.readouterr().out)["imported"] is True
    store._backend = None
    assert rows("select session_id, name, run_status from sessions order by 1")[0] == ("s1", "Campaña", "completed")
    assert rows("select video_id, prompt_id, llm, verdict, score from session_scores") == [("v1", "P6", "m--x", "SCALE", "81")]
    assert rows("select job_id, sessions from bulk_jobs") == [("b1", 1)]
    assert rows("select id, children from collections") == [("c1", None)]
    assert rows("select count(*) from decisions") == [(4,)] and rows("select action from deletions") == [("delete",)]
    assert rows("select data from documents where path = 's1/odd.json'") == [(None,)]
    be = store.backend()
    sha = next(v[0] for v in be.manifest().values() if v[3])
    import io
    be.put_object(sha, io.BytesIO(b"damaged"))
    assert cli(None, "verify", *args) == 1
    store._backend = None
    store.backend().delete_object(sha)
    with pytest.raises(RuntimeError, match="missing"):
        store.backend().get_object(sha, None)
    assert cli(None, "verify", *args) == 1


def test_sync_outage_wipe_and_restore(loaded, tmp_path, monkeypatch):
    root = tmp_path / "work"
    monkeypatch.setattr(config, "UPLOADS", root)
    assert cli(None, "restore", "--uploads", root) == 0
    assert tree(root) == tree(loaded)
    store._backend = None
    store.start()
    be, s = store.backend(), store._sync
    wait("first scan sent", lambda: s.watching and s.synced_ns and not s.pending and s.scanned is None, 30)
    took = {}

    def same():
        import hashlib
        return {p: v[0] for p, v in be.manifest().items()} == {p: hashlib.sha256(b).hexdigest() for p, b in tree(root).items()}
    (root / "s1/session.json").write_text('{"id": "s1", "name": "edited"}')
    took["modify"] = wait("modify", same)
    put(root, "s3/runs/v1/frames/kf.jpg", JPG)
    put(root, "s3/runs/v1/clip.mp4", b"\x00new" * 99)
    took["new folder"] = wait("new folder", same)
    (root / "s1/videos.csv").unlink()
    took["delete"] = wait("delete", same)
    (root / "_trash/e1/sessions").mkdir(parents=True)
    os.rename(root / "s2", root / "_trash/e1/sessions/s2")
    took["rename"] = wait("rename", same)
    shutil.rmtree(root / "_trash/e1")
    took["purge"] = wait("purge", lambda: same() and not s.orphans)
    import hashlib
    assert not be.has_object(hashlib.sha256(b"\xff\xd8other" * 9).hexdigest(), 63)
    print("sync seconds:", {k: round(v, 1) for k, v in took.items()})
    assert max(took.values()) < 10

    pg = os.environ.get("STORE_TEST_PG_CONTAINER")
    if pg:                                                   # a real outage: logins answer 503, changes wait
        assert store.health()[0] == 200
        subprocess.run(["docker", "stop", pg], check=True, capture_output=True)
        try:
            put(root, "s1/during-outage.txt", "kept")
            wait("outage seen", lambda: s.last_error and s.pending, 60)
            assert store.health()[0] == 503
            with pytest.raises(auth.HTTPException) as e:
                auth.load_users()
            assert e.value.status_code == 503
        finally:
            subprocess.run(["docker", "start", pg], check=True, capture_output=True)
        wait("caught up after the outage", lambda: not s.pending and s.last_error is None and same(), 60)
        assert store.health()[0] == 200 and len(auth.load_users()) == len(auth._DEFAULT_SEED_USERS)

    before, stored = tree(root), be.manifest()
    shutil.rmtree(root)                                      # wiped while the app runs, then restarted
    wait("wipe noticed", lambda: s.is_blocked, 30)
    assert be.manifest() == stored
    store.stop()
    assert cli(None, "restore", "--uploads", root) == 0
    assert tree(root) == before


def test_killed_restore_resumes(loaded, tmp_path):
    root = tmp_path / "work"
    code = ("import sys, os\nfrom app import store\nfrom scripts import storage\nreal = store.Backend.get_object\n"
            "def die(self, sha, out):\n    real(self, sha, out)\n    os._exit(9)\nstore.Backend.get_object = die\n"
            f"storage.main(['restore', '--uploads', {str(root)!r}])")
    assert subprocess.run([sys.executable, "-c", code], capture_output=True).returncode == 9
    assert store.read_marker(root)["state"] == "restoring"
    store._backend = None
    stored = store.backend().manifest()
    with pytest.raises(RuntimeError):
        store.Sync(root, store.backend())
    assert store.backend().manifest() == stored
    store.stop()
    assert cli(None, "restore", "--uploads", root) == 0
    assert tree(root) == tree(loaded) and not list(root.rglob("*.tmp"))
