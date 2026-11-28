"""Self-checks for the real-uploads/ guard in tests/conftest.py (TEST-001). Nothing here touches the real uploads/:
the audit hook is called with paths only, and a raised PermissionError means the write never happened."""

import os

import pytest

from app import config, collection, jobs, trash, prompt_versions as pv
from tests import conftest


def test_default_uploads_is_temp_and_derived_paths_follow(isolate_uploads):
    assert config.UPLOADS == isolate_uploads and not conftest._in_real_uploads(config.UPLOADS)
    for p in (trash.root(), collection.root(), jobs.bulk_root(), pv._lib_path()):
        assert not conftest._in_real_uploads(p)
    assert trash.root().parent == collection.root().parent == jobs.bulk_root().parent == isolate_uploads


@pytest.mark.parametrize("event,args", [
    ("open", (str(conftest.REAL_UPLOADS / "x.json"), "w", os.O_WRONLY | os.O_CREAT)),
    ("os.mkdir", (str(conftest.REAL_UPLOADS / "20990101-000000-000000"), 0o777, -1)),
    ("os.rename", (str(conftest.REAL_UPLOADS / "a"), "/tmp/elsewhere", -1, -1)),
    ("shutil.rmtree", (str(conftest.REAL_UPLOADS / "a"), None)),
])
def test_guard_blocks_writes_into_real_uploads(event, args):
    with pytest.raises(PermissionError, match="real uploads"):
        conftest._audit(event, args)
    conftest._guard["hits"].clear()                          # the hit was deliberate; don't fail this test's teardown


def test_guard_ignores_reads_and_other_folders(tmp_path):
    conftest._audit("open", (str(conftest.REAL_UPLOADS / "x.json"), "r", os.O_RDONLY))
    conftest._audit("os.mkdir", (str(tmp_path / "uploads" / "s1"), 0o777, -1))
    conftest._audit("open", (str(config.ROOT / "uploads_other" / "x"), "w", os.O_WRONLY))   # prefix, not inside
    assert not conftest._guard["hits"]
