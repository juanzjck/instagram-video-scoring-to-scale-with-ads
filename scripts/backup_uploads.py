#!/usr/bin/env python3
"""Encrypted, verified backup of uploads/ (CHORE-001). macOS only. Never changes uploads/.

  scripts/backup_uploads.py "<folder on the external drive>" [--secrets ~/.partgram-local/secrets.env]
  scripts/backup_uploads.py --verify "<image>"

Creates one AES-256 APFS disk image. Files with the same SHA-256 are APFS clones inside it, so the full tree is kept
while each content is stored once. The password is generated into the secrets file (mode 600, outside the repo) and
reaches hdiutil on stdin only.

The image is built on the Mac and copied to the drive front to back. Never build it on the drive: an image written in place
on exFAT read back correctly from memory, then turned into zeros once the drive was remounted (BUG-006). For the same reason
the drive is unmounted and mounted again before the check, so every byte comes from the drive: close files on it first.
--verify does the same.
"""
import argparse
import ctypes
import hashlib
import json
import os
import plistlib
import secrets
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UPLOADS = ROOT / "uploads"
MANIFEST = "SHA256-MANIFEST.json"
KEY = "ARCHIVE_PASSWORD"
_libc = ctypes.CDLL(None, use_errno=True)


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def tree(root):
    """(files, links, dirs) as sorted relative paths; .DS_Store and the volume's own dot folders are skipped."""
    files, links, dirs = [], [], []
    for d, ds, fs in os.walk(root):
        rel = os.path.relpath(d, root)
        if rel == ".":
            ds[:] = [x for x in ds if not x.startswith(".")]
        for x in list(ds):
            p = os.path.normpath(os.path.join(rel, x))
            (links if os.path.islink(os.path.join(d, x)) else dirs).append(p)
        for x in fs:
            if x == ".DS_Store":
                continue
            p = os.path.normpath(os.path.join(rel, x))
            (links if os.path.islink(os.path.join(d, x)) else files).append(p)
    return sorted(files), sorted(links), sorted(dirs)


def hash_tree(root, files):
    with ThreadPoolExecutor(8) as ex:
        return dict(zip(files, ex.map(lambda r: sha(os.path.join(root, r)), files, chunksize=64)))


def password(path, create):
    vals = dict(l.split("=", 1) for l in path.read_text().splitlines() if "=" in l) if path.exists() else {}
    if not vals.get(KEY):
        if not create:
            sys.exit(f"{KEY} is not in {path}")
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        os.fchmod(fd, 0o600)
        vals[KEY] = secrets.token_urlsafe(24)
        with os.fdopen(fd, "w") as f:
            f.write(f"{KEY}={vals[KEY]}\n")
    return vals[KEY]


def hdiutil(*args, pw=None):
    r = subprocess.run(["hdiutil", *map(str, args)], input=None if pw is None else pw.encode() + b"\0", capture_output=True)
    if r.returncode:
        raise RuntimeError(f"hdiutil {args[0]}: {r.stderr.decode().strip()}")
    return r.stdout


def attach(image, pw, *extra):
    out = plistlib.loads(hdiutil("attach", image, "-stdinpass", "-nobrowse", "-owners", "on", "-plist", *extra, pw=pw))
    return Path(next(e["mount-point"] for e in out["system-entities"] if e.get("mount-point")))


def verify(image, pw):
    try:
        hdiutil("attach", image, "-stdinpass", "-nobrowse", "-readonly", "-plist", pw="wrong-" + secrets.token_hex(4))
    except RuntimeError:
        print("wrong password: refused")
    else:
        sys.exit("the image opened with a wrong password")
    mnt = attach(image, pw, "-readonly")
    try:
        want = json.loads((mnt / MANIFEST).read_text())
        files, links, dirs = tree(mnt / "uploads")
        got = hash_tree(mnt / "uploads", files)
        bad = sorted(set(got.items()) ^ set(want["files"].items()))
        ok = not bad and links == sorted(want["links"]) and dirs == want["dirs"]
        print(f"archive: {len(got)} files, {len(want['files'])} in manifest, {len(bad)} differences")
        return ok, want
    finally:
        hdiutil("detach", mnt)


def verify_from_drive(image, pw):
    """verify() on a copy made from the drive: the archive holds each content once but the check reads every path, which
    would take the better part of an hour over USB. Both are hashed, so the copy is the same bytes."""
    with tempfile.TemporaryDirectory(prefix="partgram-verify-") as tmp:
        copy = Path(tmp) / image.name
        shutil.copyfile(image, copy)
        if sha(copy) != sha(image):
            sys.exit("VERIFY FAILED: two reads of the image differ")
        return verify(copy, pw)


def remount(folder):
    """Unmount and mount the drive `folder` is on, so what is read next comes from the drive and not from memory."""
    vol = folder.resolve()
    while not vol.is_mount():
        vol = vol.parent
    if vol == Path("/") or str(vol).startswith("/System/"):
        return print("the destination is on this Mac's own disk: not remounted", flush=True)
    info = plistlib.loads(subprocess.run(["diskutil", "info", "-plist", vol], check=True, capture_output=True).stdout)
    for step in ("unmount", "mount"):                        # no force: fails when something uses the drive
        r = subprocess.run(["diskutil", step, info["DeviceNode"]], capture_output=True, text=True)
        if r.returncode:
            sys.exit(f"could not {step} {vol}: {(r.stderr or r.stdout).strip()}. The backup is NOT verified.")
    print(f"remounted {vol}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dest", type=Path)
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--secrets", type=Path, default=Path.home() / ".partgram-local" / "secrets.env")
    a = ap.parse_args()
    pw = password(a.secrets, create=not a.verify)
    if a.verify:
        remount(a.dest.parent)
        ok, _ = verify_from_drive(a.dest, pw)
        sys.exit(0 if ok else "VERIFY FAILED")
    if not a.dest.is_dir():
        sys.exit(f"no such folder: {a.dest}")
    image = a.dest / f"partgram-uploads-{datetime.now():%Y%m%d-%H%M%S}.sparseimage"

    files, links, dirs = tree(UPLOADS)
    print(f"hashing {len(files)} files", flush=True)
    sums = hash_tree(UPLOADS, files)
    print(f"{len(set(sums.values()))} unique contents; creating {image.name}", flush=True)
    size = {sums[r]: (UPLOADS / r).stat().st_size for r in files}
    unique = sum(size.values())
    mb = int(unique * 1.1 / 2**20) + 4096                    # only a ceiling: the working image grows as needed
    with tempfile.TemporaryDirectory(prefix="partgram-backup-") as tmp:
        need = unique * 1.1 + 2**30                          # the image and its APFS metadata
        if shutil.disk_usage(tmp).free < need:
            sys.exit(f"needs {need / 1e9:.1f} GB free on this Mac while it works")
        work = Path(tmp) / image.name
        hdiutil("create", "-size", f"{mb}m", "-type", "SPARSE", "-fs", "APFS", "-volname", "PartGramUploads",
                "-encryption", "AES-256", "-stdinpass", work, pw=pw)
        mnt = attach(work, pw)
        try:
            out, first = mnt / "uploads", {}
            out.mkdir()
            for d in dirs:
                (out / d).mkdir(parents=True, exist_ok=True)
            for r in files:
                dst, seen = out / r, first.get(sums[r])
                if seen is None:
                    shutil.copyfile(UPLOADS / r, dst)
                    first[sums[r]] = dst
                elif _libc.clonefile(os.fsencode(seen), os.fsencode(dst), 0):
                    shutil.copyfile(UPLOADS / r, dst)
                shutil.copystat(UPLOADS / r, dst)
            for r in links:
                os.symlink(os.readlink(UPLOADS / r), out / r)
            (mnt / MANIFEST).write_text(json.dumps({"files": sums, "links": links, "dirs": dirs}))
        finally:
            hdiutil("detach", mnt)
        image_sha = sha(work)
        print(f"built {work.stat().st_size / 1e6:.0f} MB; copying to the drive", flush=True)
        with open(work, "rb") as src, open(image, "xb") as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
            dst.flush()
            os.fsync(dst.fileno())
    remount(a.dest)
    if sha(image) != image_sha:
        sys.exit("VERIFY FAILED: the image on the drive differs from the one that was built")
    print("image on the drive is identical after the remount; checking every file in it", flush=True)
    ok, _ = verify_from_drive(image, pw)
    same = tree(UPLOADS) == (files, links, dirs) and hash_tree(UPLOADS, files) == sums
    print("originals unchanged:", same)
    if not (ok and same):
        sys.exit("VERIFY FAILED")
    print(f"OK {image} ({image.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
