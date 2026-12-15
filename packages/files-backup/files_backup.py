#!/usr/bin/env python3
"""files-backup: the nightly backup of the file bucket (issue #34, decision 0005).

    files-backup run      sync the bucket into the staging folder, snapshot it, prune old snapshots
    files-backup check    restic check of the snapshot repository (weekly)
    files-backup drill    restore the latest snapshot to a scratch folder and verify every file

Every step is an `ai-r2` command (shared, versioned, tested there); this program only decides the
order and the arguments, from settings, and stops at the first failure. The date is an input
(`--date`, today by default), never read inside the logic, so the same inputs give the same steps.
The crontab runs it as `ai-r2 run --service personal-rag --job <job> -- files-backup ...`, which takes
the lock and writes the heartbeat.

Settings (environment; none has a default that names a host):
    SOURCE_R2_*           the file bucket, read by `sync-bucket` (ACCOUNT_ID, ACCESS_KEY_ID, SECRET_ACCESS_KEY, BUCKET)
    R2_*                  the backup bucket, written by restic and the heartbeat
    RESTIC_PASSWORD       encrypts the repository
    FILES_BACKUP_REPO     the repository's folder in the backup bucket (this host's own, never shared)
    FILES_BACKUP_STAGING  the staging folder (default /staging)
    FILES_BACKUP_MAX_BYTES  its disk budget (default 10G): a bigger bucket fails the job
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path

DEFAULT_STAGING = "/staging"
DEFAULT_MAX_BYTES = "10G"
HOST = "personal-rag"          # restic's host name: fixed, so a recreated container finds its parent snapshot
KEEP = ("--keep-within", "7d", "--keep-weekly", "4", "--keep-monthly", "0")  # 7 daily, 4 weekly
MANIFEST = ".ai-r2-sync-manifest.json"
RESERVED = ".ai-r2-"


class ConfigError(Exception):
    pass


def settings(env: Mapping[str, str]) -> dict[str, str]:
    repo = env.get("FILES_BACKUP_REPO", "").strip()
    if not repo:
        raise ConfigError("FILES_BACKUP_REPO is not set (this host's own folder in the backup bucket)")
    return {
        "repo": repo,
        "staging": env.get("FILES_BACKUP_STAGING", "").strip() or DEFAULT_STAGING,
        "max_bytes": env.get("FILES_BACKUP_MAX_BYTES", "").strip() or DEFAULT_MAX_BYTES,
    }


def run_steps(cfg: dict[str, str], today: date) -> list[list[str]]:
    """The `ai-r2` commands of a nightly run, in order. Pure: same settings and date, same list."""
    return [
        ["sync-bucket", "--dest", cfg["staging"], "--max-bytes", cfg["max_bytes"]],
        ["backup-tree", cfg["staging"], "--repo", cfg["repo"], "--host", HOST,
         "--tag", "files", "--tag", f"day-{today.isoformat()}"],
        ["prune-tree", "--repo", cfg["repo"], *KEEP],
    ]


def check_steps(cfg: dict[str, str]) -> list[list[str]]:
    return [["check-tree", "--repo", cfg["repo"]]]


def execute(steps: list[list[str]], call: Callable[[list[str]], int]) -> int:
    """Run each step; stop at the first that fails, so a failed sync is never snapshotted."""
    for argv in steps:
        code = call(argv)
        if code != 0:
            print(f"files-backup: `ai-r2 {argv[0]}` failed (exit {code}); the steps after it did not run",
                  file=sys.stderr)
            return code or 1
    return 0


def _md5(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_restore(root: Path) -> tuple[int, int, list[str]]:
    """Check a restored staging folder against the manifest that came back with it.

    For every object in the manifest the file must exist with the recorded size, and where the
    recorded ETag is a plain MD5 (an upload that was not multipart) its content must match it.
    Returns (files, bytes, problems). Reads the folder only, so it is deterministic."""
    manifest_file = root / MANIFEST
    if not manifest_file.is_file():
        return 0, 0, [f"the snapshot has no {MANIFEST}: it is not a bucket snapshot"]
    manifest = json.loads(manifest_file.read_text(encoding="utf-8")).get("objects", {})
    problems, total = [], 0
    for key in sorted(manifest):
        entry = manifest[key]
        path = root.joinpath(*key.split("/"))
        if not path.is_file():
            problems.append(f"missing: {key}")
            continue
        size = path.stat().st_size
        if size != entry["size"]:
            problems.append(f"size differs: {key} (restored {size}, bucket had {entry['size']})")
            continue
        etag = (entry.get("etag") or "").strip('"')
        if len(etag) == 32 and "-" not in etag and _md5(path) != etag:
            problems.append(f"content differs: {key}")
            continue
        total += size
    if not manifest:
        problems.append("the snapshot lists no objects (a snapshot of an empty bucket)")
    return len(manifest), total, problems


def drill(cfg: dict[str, str], call: Callable[[list[str]], int], scratch: Path | None = None,
          snapshot: str = "latest") -> int:
    """Restore a snapshot into a scratch folder and verify every file. Exit 0 only if all match."""
    with tempfile.TemporaryDirectory(prefix="files-backup-drill-") as tmp:
        target = Path(scratch) if scratch else Path(tmp)
        target.mkdir(parents=True, exist_ok=True)
        code = call(["restore-tree", snapshot, "--repo", cfg["repo"], "--target", str(target)])
        if code != 0:
            print("files-backup: the restore failed", file=sys.stderr)
            return code or 1
        # restic restores under the original absolute path (here, the staging folder's).
        root = target / cfg["staging"].lstrip("/")
        files, size, problems = verify_restore(root)
        if problems:
            for line in problems[:50]:
                print(f"DRILL FAILED: {line}", file=sys.stderr)
            print(f"DRILL FAILED: {len(problems)} problem(s) in {files} objects", file=sys.stderr)
            return 1
        print(f"drill ok: {files} objects, {size} bytes restored from '{snapshot}' and verified")
        return 0


def _ai_r2(argv: list[str]) -> int:
    from ai_r2.cli import main  # imported late: tests need no ai-r2 environment
    return main(argv)


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None,
         call: Callable[[list[str]], int] | None = None) -> int:
    p = argparse.ArgumentParser(prog="files-backup", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    sp = sub.add_parser("run", help="sync, snapshot, prune")
    sp.add_argument("--date", type=date.fromisoformat, default=None, help="the snapshot's day tag (default today)")
    sub.add_parser("check", help="restic check")
    sp = sub.add_parser("drill", help="restore and verify")
    sp.add_argument("--scratch", default=None, help="restore here instead of a temporary folder")
    sp.add_argument("--snapshot", default="latest")
    args = p.parse_args(argv)
    try:
        cfg = settings(os.environ if env is None else env)
    except ConfigError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    call = call or _ai_r2
    if args.command == "run":
        return execute(run_steps(cfg, args.date or date.today()), call)  # the live edge: today's date
    if args.command == "check":
        return execute(check_steps(cfg), call)
    return drill(cfg, call, Path(args.scratch) if args.scratch else None, args.snapshot)


if __name__ == "__main__":
    sys.exit(main())
