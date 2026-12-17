"""app/store.py and scripts/storage.py against an in-memory Postgres/S3 (FEAT-025, CHORE-002). No network, no Docker.
tests/test_store_live.py runs the same flow on real containers."""

import hashlib

import json
import os
import shutil
import sys

import pytest
from fastapi.testclient import TestClient

from app import auth, config, dataset, media, store
from app.main import app
from scripts import storage

JPG, WAV, MP4 = b"\xff\xd8frame" * 50, b"RIFFaudio" * 70, b"\x00\x00ftypmp42" * 90


class Fake:
    """The Backend interface over dicts. down = "db" | "s3" makes that side unreachable."""

    def __init__(self):
        self.rows, self.docs, self.objects, self.user_rows = {}, {}, {}, []
        self.m, self.down, self.puts = {"store_id": "store-1"}, None, 0
        self.bad_path = None

    def _up(self, side):
        if self.down in (side, "both"):
            raise store.StoreDown(side)

    def close(self): pass
    def ensure(self): self._up("db")
    def ping(self): return self.down not in ("db", "both"), self.down not in ("s3", "both")
    def unreferenced(self, sha): return not any(v[3] and v[0] == sha for v in self.rows.values())

    def meta(self):
        self._up("db")
        return dict(self.m)

    def counts(self): return len(self.user_rows), len(self.rows)

    def manifest(self):
        self._up("db")
        return dict(self.rows)

    def apply(self, upserts, deletes):
        self._up("db")
        if any(r.path == self.bad_path for r in upserts):
            raise ValueError("bad row")
        for r in upserts:
            assert r.media == (r.raw is None)
            if r.media:
                assert r.sha in self.objects, "a row must never point at an object that is not stored"
            self.rows[r.path] = (r.sha, r.size, r.mtime_ns, r.media)
            self.docs.pop(r.path, None)
            if not r.media:
                self.docs[r.path] = r.raw
        for p in deletes:
            self.rows.pop(p, None)
            self.docs.pop(p, None)

    def load_all(self, recs, read, users, final_check):
        docs = {r.path: read(r) for r in recs if not r.media}
        final_check()
        self.rows = {r.path: (r.sha, r.size, r.mtime_ns, r.media) for r in recs}
        self.docs, self.user_rows = docs, users
        self.m["imported"] = "now"

    def iter_documents(self):
        for p in sorted(self.docs):
            yield p, self.docs[p], self.rows[p][2]

    def log_counts(self):
        return {p: n for p, raw in self.docs.items() if (n := len(store.log_rows(p, raw)))}

    def has_object(self, sha, size):
        self._up("s3")
        return len(self.objects.get(sha, b"")) == size and sha in self.objects

    def put_object(self, sha, f):
        self._up("s3")
        self.puts += 1
        self.objects[sha] = f.read()

    def get_object(self, sha, out):
        self._up("s3")
        if out is not None:
            out.write(self.objects[sha])
        return hashlib.sha256(self.objects[sha]).hexdigest()

    def delete_object(self, sha):
        self._up("s3")
        del self.objects[sha]

    def users(self):
        self._up("db")
        return [dict(u) for u in self.user_rows]

    def save_users(self, users):
        self._up("db")
        self.user_rows = [dict(u) for u in users]


def put(root, rel, data):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data if isinstance(data, bytes) else data.encode())
    old = 1_700_000_000_123_456_789
    os.utime(p, ns=(old, old))
    return p


def session(root, sid, jpg=JPG):
    put(root, f"{sid}/session.json", json.dumps({"id": sid, "name": "Campaña", "run": {"status": "completed"}}))
    put(root, f"{sid}/videos.csv", "video_id,reach\r\nv1,\r\nv2,0\r\n")
    put(root, f"{sid}/ground_truth.csv", "video_id,cac\nv1,3\n")
    put(root, f"{sid}/runs/decisions.jsonl", '{"ts": "t1", "video_id": "v1"}\n{"broken\n')
    put(root, f"{sid}/runs/v1/frames/kf_00_t000.jpg", jpg)
    put(root, f"{sid}/runs/v1/frames/kf_01_t001.jpg", JPG)
    put(root, f"{sid}/runs/v1/audio.wav", WAV)
    put(root, f"{sid}/runs/v1/clip.mp4", MP4)
    put(root, f"{sid}/runs/recaps/c/recap.mp4", MP4)


def tree(root):
    return {r: (root / r).read_bytes() for r, _ in store.walk(root) if not store.skipped(r)}


@pytest.fixture
def src(tmp_path):
    root = tmp_path / "src"
    put(root, "active.txt", "")
    session(root, "s1")
    session(root, "s2", b"\xff\xd8other" * 9)
    put(root, "_trash/deletions.jsonl", '{"at": "t0", "action": "delete"}\n')
    return root


@pytest.fixture
def be(monkeypatch):
    f = Fake()
    monkeypatch.setenv("DATABASE_URL", "postgresql://nowhere.invalid/x")
    monkeypatch.setattr(store, "_backend", f)
    monkeypatch.setattr(store, "RETRY_WAIT_S", 0)
    yield f
    monkeypatch.setattr(store, "_sync", None)
    monkeypatch.setattr(store, "_backend", None)


def cli(be, *args):
    store._backend = be
    try:
        return storage.main([str(a) for a in args])
    finally:
        store._backend = be                                  # main() closed and dropped it


@pytest.fixture
def loaded(src, be, tmp_path):
    assert cli(be, "import", "--uploads", src, "--users", tmp_path / "users.json") == 0
    return be


@pytest.fixture
def work(loaded, tmp_path, monkeypatch):
    """A restored working folder and its Sync, driven by hand (no threads)."""
    root = tmp_path / "work"
    store.restore(root, loaded)
    monkeypatch.setattr(store, "DELETE_SETTLE_S", 0)
    monkeypatch.setattr(store, "MEDIA_SETTLE_S", 0)
    return root, store.Sync(root, loaded)


def drain(s, n=6):
    s.scan()
    for _ in range(n):
        s.round()


# ------------------------------------------------------------------ content
def test_document_json_keeps_blank_apart_from_zero_and_survives_odd_input():
    assert json.loads(store.document_json("s/videos.csv", b"video_id,reach\r\nv1,\r\nv2,0\r\n")) == [
        {"video_id": "v1", "reach": None}, {"video_id": "v2", "reach": "0"}]
    assert json.loads(store.document_json("s/a.json", '{"a": "ñ"}'.encode())) == {"a": "ñ"}
    for bad in (b"{", b'{"a": "\\u0000"}', b'{"a": NaN}', b'{"a": 1e999}', b'"\\ud800"', b"\xff\xfe", b"[" * 100_000):
        assert store.document_json("s/a.json", bad) is None
    assert store.document_json("s/ground_truth.csv", b"video_id,cac\nv1,3\n") is None      # answer key: bytes only
    assert store.document_json("s/ground_truth.locked-1.csv", b"video_id,cac\nv1,3\n") is None


def test_log_rows_keep_unreadable_lines():
    rows = store.log_rows("s/runs/decisions.jsonl", b'{"ts": "t1"}\n\n{"cut\n{"at": "t2"}')
    assert [(n, ts, d is None) for n, ts, d in rows] == [(1, "t1", False), (3, None, True), (4, "t2", False)]


@pytest.mark.parametrize("rel,want", [
    ("active.txt", (None, "other", False)),
    ("s1/session.json", ("s1", "session", False)),
    ("s1/runs/v1/llm/claude--x/score_p6.2.json", ("s1", "score", False)),
    ("s1/runs/v1/frames/kf.jpg", ("s1", "frame", False)),
    ("s1/ground_truth.locked-1.csv", ("s1", "ground_truth", False)),
    ("_trash/e1/sessions/s1/session.json", ("s1", "session", True)),
    ("_trash/e1/collection/c1/collection.json", (None, "collection", True)),
    ("_trash/e1/manifest.json", (None, "trash_manifest", True)),
    ("_bulk/b1/job.json", (None, "bulk_job", False)),
    ("_bulk/b1/s1/answers.jsonl", ("s1", "bulk_answers", False)),
])
def test_classify(rel, want):
    assert store.classify(rel) == want


def test_temporary_names_are_never_stored():
    for n in ("session.json.ab12.tmp", "upload_clip.mp4", "download_clip.f1.mp4.part", ".DS_Store", store.MARKER):
        assert store.skipped(f"s1/{n}")
    assert not store.skipped("upload_x/session.json")


# ------------------------------------------------------------------ import, verify, restore
def test_round_trip_is_byte_exact_and_stores_each_content_once(src, loaded, tmp_path):
    before = {r: st.st_mtime_ns for r, st in store.walk(src)}
    root = tmp_path / "work"
    out = store.restore(root, loaded)
    assert tree(root) == tree(src) and out["documents"] + out["media"] == len(tree(src))
    assert len(loaded.objects) == 4 and loaded.puts == 4     # 10 media files, 4 contents
    assert {r: st.st_mtime_ns for r, st in store.walk(src)} == before
    assert (root / "s1/session.json").stat().st_mtime_ns == before["s1/session.json"]
    a, b = root / "s1/runs/v1/audio.wav", root / "s2/runs/v1/audio.wav"
    assert a.stat().st_ino == b.stat().st_ino                # hard link
    assert (root / "s1/runs/recaps/c/recap.mp4").stat().st_nlink == 1       # written in place by ffmpeg: own copy
    assert store.restore(root, loaded) == {"skipped": True}


def test_import_refuses_a_second_run_and_status_is_machine_readable(src, loaded, tmp_path, capsys):
    capsys.readouterr()
    assert cli(loaded, "status", "--json") == 0
    n = len(auth._DEFAULT_SEED_USERS)
    assert json.loads(capsys.readouterr().out) == {"users": n, "files": len(tree(src)), "imported": True}
    assert cli(loaded, "import", "--uploads", src, "--users", tmp_path / "users.json") == 3


def test_an_import_that_died_can_simply_run_again(src, be, tmp_path):
    users = tmp_path / "users.json"
    real, calls = be.put_object, []

    def dies(sha, f):
        calls.append(sha)
        if len(calls) > 2:
            raise store.StoreDown("s3")
        real(sha, f)
    be.put_object = dies
    assert cli(be, "import", "--uploads", src, "--users", users) == 1
    assert "imported" not in be.m and not be.rows
    with pytest.raises(RuntimeError, match="import"):        # the app's folder cannot be filled from half an import
        store.restore(tmp_path / "work", be)
    be.put_object = real
    assert cli(be, "import", "--uploads", src, "--users", users) == 0
    assert cli(be, "verify", "--uploads", src, "--users", users) == 0


def test_users_import_reads_the_file_and_seeds_only_when_there_is_none(src, be, tmp_path, capsys):
    users = tmp_path / "u.json"
    users.write_text("{broken")
    with pytest.raises(SystemExit, match="cannot be read"):
        cli(be, "import", "--uploads", src, "--users", users)
    assert not be.user_rows and not be.rows
    one = dict(auth._DEFAULT_SEED_USERS[1], id="user_one", email="one@example.test")
    users.write_text(json.dumps({"users": [one]}))
    assert cli(be, "import", "--uploads", src, "--users", users) == 0
    assert [u["id"] for u in be.user_rows] == ["user_one"]
    assert cli(be, "verify", "--uploads", src, "--users", users) == 0
    be.user_rows[0]["role"] = "admin"
    assert cli(be, "verify", "--uploads", src, "--users", users) == 1
    out = capsys.readouterr().out
    assert "1 with different fields" in out and "example.test" not in out and "partgram_seed_salt" not in out


@pytest.mark.parametrize("damage", ["object", "document", "missing", "extra"])
def test_verify_detects_damage(src, loaded, tmp_path, damage):
    args = ("verify", "--uploads", src, "--users", tmp_path / "users.json")
    assert cli(loaded, *args) == 0
    if damage == "object":
        sha = next(iter(loaded.objects))
        loaded.objects[sha] = b"x" + loaded.objects[sha][1:]
    elif damage == "document":
        loaded.docs["s1/videos.csv"] = loaded.docs["s1/videos.csv"].replace(b"0", b"1")
    elif damage == "missing":
        loaded.apply([], ["s1/session.json"])
    else:
        loaded.docs["s9/x.txt"], loaded.rows["s9/x.txt"] = b"", (hashlib.sha256(b"").hexdigest(), 0, 0, False)
    assert cli(loaded, *args) == 1


def test_interrupted_restore_continues_and_never_counts_as_ready(src, loaded, tmp_path):
    root, real = tmp_path / "work", loaded.get_object
    loaded.get_object = lambda sha, out: (_ for _ in ()).throw(store.StoreDown("s3"))
    with pytest.raises(store.StoreDown):
        store.restore(root, loaded)
    assert store.read_marker(root)["state"] == "restoring" and (root / "s1/session.json").exists()
    rows = dict(loaded.rows)
    with pytest.raises(RuntimeError, match="restore"):       # the app refuses to sync from a half-filled folder
        store.Sync(root, loaded)
    assert loaded.rows == rows
    loaded.get_object = real
    assert store.restore(root, loaded)["kept"] > 0
    assert tree(root) == tree(src) and not list(root.rglob("*.tmp"))


def test_restore_survives_dropped_connections(src, loaded, tmp_path):
    real, n = loaded.get_object, []

    def flaky(sha, out):
        n.append(sha)
        if len(n) % 2:
            raise store.StoreDown("s3")
        return real(sha, out)
    loaded.get_object = flaky
    store.restore(tmp_path / "work", loaded)
    assert tree(tmp_path / "work") == tree(src) and len(n) > len(loaded.objects)


def test_restore_refuses_a_corrupt_object(loaded, tmp_path):
    sha = hashlib.sha256(WAV).hexdigest()
    loaded.objects[sha] = b"damaged"
    with pytest.raises(RuntimeError, match="SHA-256"):
        store.restore(tmp_path / "work", loaded)
    assert store.read_marker(tmp_path / "work")["state"] == "restoring"


def test_folder_without_marker_is_merged_not_trusted(src, loaded, tmp_path):
    """No marker: missing files come back, an older different file is replaced, a newer one is kept and sent."""
    root = tmp_path / "work"
    put(root, "s1/videos.csv", "old")
    os.utime(root / "s1/videos.csv", ns=(1, 1))
    put(root, "s1/session.json", '{"id": "s1", "name": "newer"}')
    os.utime(root / "s1/session.json")
    store.restore(root, loaded)
    assert (root / "s1/videos.csv").read_bytes() == (src / "s1/videos.csv").read_bytes()
    drain(store.Sync(root, loaded))
    assert b"newer" in loaded.docs["s1/session.json"] and len(loaded.rows) == len(tree(src))


# ------------------------------------------------------------------ sync
def test_changes_new_files_and_small_deletes_reach_the_stores(work, loaded):
    root, s = work
    puts = loaded.puts
    (root / "s1/session.json").write_text('{"id": "s1"}')
    put(root, "s3/runs/v9/frames/kf.jpg", b"\xff\xd8new")
    put(root, "s3/runs/v9/frames/same.jpg", JPG)
    (root / "s2/runs/decisions.jsonl").unlink()
    drain(s)
    assert loaded.docs["s1/session.json"] == b'{"id": "s1"}'
    assert "s3/runs/v9/frames/kf.jpg" in loaded.rows and loaded.puts == puts + 1       # known content: no upload
    assert "s2/runs/decisions.jsonl" not in loaded.rows
    assert not s.pending and {p: v[0] for p, v in loaded.rows.items()} == {
        p: hashlib.sha256(b).hexdigest() for p, b in tree(root).items()}


def test_folder_events_are_walked(work, loaded):
    root, s = work
    put(root, "s4/runs/v1/audio.wav", b"RIFFnew")
    s.add("s4")
    for _ in range(3):
        s.round()
    assert "s4/runs/v1/audio.wav" in loaded.rows


def test_trash_move_keeps_the_objects_and_purge_removes_only_unused_ones(work, loaded):
    root, s = work
    objects, puts, n = set(loaded.objects), loaded.puts, len(loaded.rows)
    (root / "_trash/e1/sessions").mkdir(parents=True)
    os.rename(root / "s2", root / "_trash/e1/sessions/s2")
    drain(s)
    assert "_trash/e1/sessions/s2/session.json" in loaded.rows and "s2/session.json" not in loaded.rows
    assert set(loaded.objects) == objects and loaded.puts == puts and len(loaded.rows) == n
    shutil.rmtree(root / "_trash/e1")
    drain(s)
    gone = hashlib.sha256(b"\xff\xd8other" * 9).hexdigest()
    assert objects - set(loaded.objects) == {gone}           # the shared frames, audio and clips stay for s1


def test_moving_most_of_the_data_to_the_trash_is_allowed(work, loaded, monkeypatch):
    root, s = work
    monkeypatch.setattr(store, "DELETE_MAX", 3)
    (root / "_trash/e1/sessions").mkdir(parents=True)
    os.rename(root / "s1", root / "_trash/e1/sessions/s1")
    s.add("s1")                                              # only the disappearance was noticed, not the new place
    for _ in range(4):
        s.round()
    assert not s.is_blocked and "s1/session.json" not in loaded.rows
    assert "_trash/e1/sessions/s1/session.json" in loaded.rows


@pytest.mark.parametrize("wipe", ["all files", "marker too", "whole folder", "most files"])
def test_an_emptied_folder_never_empties_the_database(work, loaded, src, monkeypatch, wipe):
    root, s = work
    rows, objects = dict(loaded.rows), dict(loaded.objects)
    if wipe == "whole folder":
        shutil.rmtree(root)
    else:
        for p in list(root.iterdir()):
            if p.is_dir():
                shutil.rmtree(p)
            elif p.name != store.MARKER or wipe == "marker too":
                p.unlink()
    if wipe == "most files":
        monkeypatch.setattr(store, "DELETE_MAX", 5)
        put(root, "active.txt", "")
    for final in (False, False, True):
        s.scan()
        s.round(final=final)
    assert loaded.rows == rows and loaded.objects == objects
    assert s.is_blocked and "delete guard" in s.last_error
    store.restore(root, loaded)                              # the next start puts everything back
    assert tree(root) == tree(src)


def test_deletions_made_while_the_app_was_down_are_real(work, loaded):
    root, _ = work
    (root / "s1/runs/decisions.jsonl").unlink()
    assert store.restore(root, loaded) == {"skipped": True}
    drain(store.Sync(root, loaded))
    assert "s1/runs/decisions.jsonl" not in loaded.rows


def test_a_path_that_cannot_be_read_is_not_a_deletion(work, loaded, monkeypatch):
    root, s = work
    real = os.lstat

    def lstat(p, **kw):
        if str(p).endswith("s1/session.json"):
            raise PermissionError(13, "no")
        return real(p, **kw)
    s.scan()
    s.add("s1/session.json")
    monkeypatch.setattr(store.os, "lstat", lstat)
    for _ in range(3):
        s.round()
    assert "s1/session.json" in loaded.rows


@pytest.mark.parametrize("side", ["db", "s3", "both"])
def test_outage_keeps_the_pending_work(work, loaded, side):
    root, s = work
    drain(s)
    put(root, "s1/runs/v2/audio.wav", b"RIFFoutage")
    loaded.down = side
    s.add("s1/runs/v2/audio.wav")
    for _ in range(3):
        with pytest.raises(store.StoreDown):
            s.round()
    assert s.pending and "s1/runs/v2/audio.wav" not in loaded.rows
    loaded.down = None
    s.round()
    assert not s.pending and "s1/runs/v2/audio.wav" in loaded.rows


def test_crash_before_the_flush_is_caught_by_the_next_start(work, loaded):
    root, s = work
    drain(s)
    (root / "s1/session.json").write_text('{"id": "crash"}')   # this Sync never runs again
    drain(store.Sync(root, loaded))
    assert loaded.docs["s1/session.json"] == b'{"id": "crash"}'


def test_one_bad_file_does_not_hold_back_the_others(work, loaded):
    root, s = work
    loaded.bad_path = "s1/bad.txt"
    put(root, "s1/bad.txt", "x")
    put(root, "s1/good.txt", "x")
    drain(s)
    assert "s1/good.txt" in loaded.rows and list(s.pending) == ["s1/bad.txt"] and s.last_error


def test_threads_sync_and_final_flush(work, loaded):
    root, s = work
    s.start()
    put(root, "s1/late.txt", "late")
    s.stop()
    assert loaded.docs["s1/late.txt"] == b"late" and not s.alive()


# ------------------------------------------------------------------ shared hard links are never written into
def test_new_frames_and_audio_do_not_change_linked_copies(tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    put(a, "runs/v1/frames/kf_00_t000.jpg", JPG)
    put(a, "runs/v1/audio.wav", WAV)
    put(a, "videos.csv", "x")
    shutil.copytree(a, b, copy_function=store.link_or_copy)
    assert (b / "runs/v1/audio.wav").stat().st_nlink == 2 and (b / "videos.csv").stat().st_nlink == 1

    def ffmpeg(*args):
        with open(args[-1], "r+b" if os.path.exists(args[-1]) else "wb") as f:      # in place, like ffmpeg -y
            f.write(b"new")
        return type("R", (), {"returncode": 0})()
    monkeypatch.setattr(media, "_ffmpeg", ffmpeg)
    media.extract_keyframes("clip.mp4", b / "runs/v1/frames", 0.5)
    with pytest.raises(Exception):                           # "new" is not a wav; the file was written before that
        media.transcribe("clip.mp4", b / "runs/v1")
    assert (b / "runs/v1/frames/kf_00_t000.jpg").read_bytes() == (b / "runs/v1/audio.wav").read_bytes() == b"new"
    assert (a / "runs/v1/frames/kf_00_t000.jpg").read_bytes() == JPG and (a / "runs/v1/audio.wav").read_bytes() == WAV


def test_run_copies_on_linux_link_media_only(tmp_path, monkeypatch):
    src = tmp_path / "s1"
    session(tmp_path, "s1")
    monkeypatch.setattr(sys, "platform", "linux")
    dataset._copytree(src, tmp_path / "s2")
    assert tree(tmp_path / "s2") == tree(src)
    linked = {r for r, st in store.walk(tmp_path / "s2") if st.st_nlink == 2}
    assert linked == {"runs/v1/frames/kf_00_t000.jpg", "runs/v1/frames/kf_01_t001.jpg", "runs/v1/audio.wav",
                      "runs/v1/clip.mp4"}


# ------------------------------------------------------------------ users and health
def _login(c, password="admin123"):
    return c.post("/api/auth/login", json={"email": "admin@partgram.ai", "password": password})


def test_users_live_in_postgres_and_an_outage_never_enables_the_seed_accounts(loaded):
    app.dependency_overrides.clear()
    c = TestClient(app)
    new = auth.create_user(auth.CreateUserRequest(email="ana@example.test", password="secret-1", role="admin"))
    assert loaded.user_rows[-1]["id"] == new.id and loaded.user_rows[-1]["role"] == "admin"
    token = c.post("/api/auth/login", json={"email": "ana@example.test", "password": "secret-1"}).json()["access_token"]
    head = {"Authorization": f"Bearer {token}"}
    assert c.get("/api/admin/users", headers=head).status_code == 200
    auth.update_user(new.id, auth.UpdateUserRequest(name="Ana"))
    assert auth.get_user_by_id(new.id).name == "Ana"

    loaded.down = "db"
    with pytest.raises(auth.HTTPException) as e:
        auth.load_users()
    assert e.value.status_code == 503
    assert _login(c).status_code == 503 and c.get("/api/admin/users", headers=head).status_code == 503

    loaded.down, loaded.user_rows = None, []
    assert auth.load_users() == [] and _login(c).status_code == 401


def test_user_writes_fail_loudly_during_an_outage(loaded):
    users = auth.load_users()
    loaded.down = "db"
    with pytest.raises(auth.HTTPException):
        auth.save_users(users)


def test_healthz(work, loaded, monkeypatch):
    app.dependency_overrides.clear()
    c = TestClient(app)
    assert c.get("/healthz").status_code == 503              # store on, sync not running
    _, s = work
    monkeypatch.setattr(s, "alive", lambda: True)
    monkeypatch.setattr(store, "_sync", s)
    assert c.get("/healthz").json() == {"status": "ok", "db": "ok", "s3": "ok", "pending": 0, "last_error": None}
    loaded.down = "s3"
    r = c.get("/healthz")
    assert r.status_code == 503 and r.json()["s3"] == "down" and r.json()["db"] == "ok"


def test_without_database_url_nothing_changes(monkeypatch):
    monkeypatch.setattr(store, "backend", lambda: pytest.fail("no backend without DATABASE_URL"))
    assert not store.enabled()
    store.start()
    store.stop()
    assert len(auth.load_users()) == len(auth._DEFAULT_SEED_USERS)
    assert TestClient(app).get("/healthz").json()["db"] == "disabled"
