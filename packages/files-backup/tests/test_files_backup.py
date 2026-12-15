import hashlib
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

import pytest

import files_backup as fb

ENV = {"FILES_BACKUP_REPO": "files-laptop"}


def cfg(**kw):
    return {**fb.settings(ENV), **kw}


class Calls:
    """Stands in for ai-r2: records each command, fails the ones named in `fail`."""

    def __init__(self, fail=()):
        self.argvs, self.fail = [], set(fail)

    def __call__(self, argv):
        self.argvs.append(argv)
        return 1 if argv[0] in self.fail else 0


def test_the_steps_are_sync_then_snapshot_then_prune_with_the_date_as_a_tag():
    assert fb.run_steps(cfg(), date(2026, 12, 12)) == [
        ["sync-bucket", "--dest", "/staging", "--max-bytes", "10G"],
        ["backup-tree", "/staging", "--repo", "files-laptop", "--host", "personal-rag",
         "--tag", "files", "--tag", "day-2026-12-12"],
        ["prune-tree", "--repo", "files-laptop", "--keep-within", "7d", "--keep-weekly", "4",
         "--keep-monthly", "0"],
    ]


def test_the_same_settings_and_date_give_the_same_steps():
    assert fb.run_steps(cfg(), date(2026, 12, 12)) == fb.run_steps(cfg(), date(2026, 12, 12))
    assert fb.run_steps(cfg(), date(2026, 12, 12)) != fb.run_steps(cfg(), date(2026, 12, 13))


def test_settings_come_from_the_environment_and_a_missing_repo_is_named():
    assert fb.settings({"FILES_BACKUP_REPO": "r", "FILES_BACKUP_STAGING": "/var/tmp/s",
                        "FILES_BACKUP_MAX_BYTES": "5G"}) == {"repo": "r", "staging": "/var/tmp/s", "max_bytes": "5G"}
    with pytest.raises(fb.ConfigError, match="FILES_BACKUP_REPO"):
        fb.settings({})
    with pytest.raises(fb.ConfigError):
        fb.settings({"FILES_BACKUP_REPO": "  "})


def test_a_failed_sync_is_never_snapshotted():
    calls = Calls(fail={"sync-bucket"})
    err = io.StringIO()
    with redirect_stderr(err):
        assert fb.execute(fb.run_steps(cfg(), date(2026, 12, 12)), calls) == 1
    assert [a[0] for a in calls.argvs] == ["sync-bucket"]
    assert "sync-bucket" in err.getvalue() and "did not run" in err.getvalue()


def test_a_failed_snapshot_is_never_pruned():
    calls = Calls(fail={"backup-tree"})
    with redirect_stderr(io.StringIO()):
        assert fb.execute(fb.run_steps(cfg(), date(2026, 12, 12)), calls) == 1
    assert [a[0] for a in calls.argvs] == ["sync-bucket", "backup-tree"]


def test_main_run_uses_the_given_date_and_returns_the_exit_code():
    calls = Calls()
    assert fb.main(["run", "--date", "2026-12-12"], env=ENV, call=calls) == 0
    assert calls.argvs[1][-1] == "day-2026-12-12"
    assert fb.main(["run", "--date", "2026-12-12"], env=ENV, call=Calls(fail={"prune-tree"})) == 1


def test_main_without_a_repo_setting_exits_2_and_runs_nothing():
    calls = Calls()
    with redirect_stderr(io.StringIO()) as err:
        assert fb.main(["run"], env={}, call=calls) == 2
    assert calls.argvs == [] and "FILES_BACKUP_REPO" in err.getvalue()


def test_check_runs_restic_check_on_the_repository():
    calls = Calls()
    assert fb.main(["check"], env=ENV, call=calls) == 0
    assert calls.argvs == [["check-tree", "--repo", "files-laptop"]]


def snapshot(root: Path, objects: dict[str, bytes], etag=None):
    """Write a restored staging folder: the files and the manifest sync-bucket keeps beside them."""
    manifest = {}
    for key, data in objects.items():
        path = root.joinpath(*key.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        manifest[key] = {"etag": (etag or {}).get(key, hashlib.md5(data).hexdigest()), "size": len(data)}
    (root / fb.MANIFEST).write_text(json.dumps({"format": 1, "objects": manifest, "prefix": ""}))


def restoring(objects, staging="/staging", mutate=None, etag=None):
    """A fake `restore-tree` that puts a snapshot under the target, as restic does (original path)."""
    def call(argv):
        assert argv[0] == "restore-tree" and argv[1] == "latest" and "--repo" in argv
        root = Path(argv[argv.index("--target") + 1]) / staging.lstrip("/")
        root.mkdir(parents=True)
        snapshot(root, objects, etag)
        if mutate:
            mutate(root)
        return 0
    return call


GOOD = {"org/a.md": b"alpha", "org/sub/b.md": b"bravo bravo"}


def test_a_good_restore_passes_the_drill():
    out = io.StringIO()
    with redirect_stdout(out):
        assert fb.drill(cfg(), restoring(GOOD)) == 0
    assert "drill ok: 2 objects, 16 bytes" in out.getvalue()


def test_the_drill_follows_the_staging_setting():
    assert fb.drill(cfg(staging="/var/tmp/rag"), restoring(GOOD, staging="/var/tmp/rag")) == 0


@pytest.mark.parametrize("damage, message", [
    (lambda r: (r / "org/a.md").unlink(), "missing: org/a.md"),
    (lambda r: (r / "org/a.md").write_bytes(b"alpha!"), "size differs: org/a.md"),
    (lambda r: (r / "org/a.md").write_bytes(b"ALPHA"), "content differs: org/a.md"),
])
def test_a_damaged_restore_fails_the_drill_and_names_the_file(damage, message):
    err = io.StringIO()
    with redirect_stderr(err):
        assert fb.drill(cfg(), restoring(GOOD, mutate=damage)) == 1
    assert message in err.getvalue() and "DRILL FAILED" in err.getvalue()


def test_a_multipart_etag_is_checked_by_size_only():
    etag = {"org/a.md": "0123456789abcdef0123456789abcdef-3"}
    assert fb.drill(cfg(), restoring(GOOD, etag=etag)) == 0


def test_a_snapshot_with_no_manifest_fails_the_drill():
    def call(argv):
        root = Path(argv[argv.index("--target") + 1]) / "staging"
        root.mkdir(parents=True)
        (root / "x.md").write_text("x")
        return 0
    with redirect_stderr(io.StringIO()) as err:
        assert fb.drill(cfg(), call) == 1
    assert "not a bucket snapshot" in err.getvalue()


def test_a_failed_restore_fails_the_drill():
    with redirect_stderr(io.StringIO()):
        assert fb.drill(cfg(), lambda argv: 1) == 1


def test_an_empty_snapshot_manifest_is_a_failed_drill_not_a_pass():
    # a snapshot of an emptied bucket would "verify" zero files: that must not look like success
    with redirect_stderr(io.StringIO()) as err:
        assert fb.drill(cfg(), restoring({})) == 1
    assert "no objects" in err.getvalue()


CRONTAB = (Path(__file__).resolve().parents[1] / "crontab").read_text().splitlines()
JOBS = [line for line in CRONTAB if line.strip() and not line.startswith("#")]


def test_every_crontab_line_has_the_standard_shape():
    assert len(JOBS) == 2
    for line in JOBS:
        assert ". /root/project_env.sh && flock -n /tmp/" in line
        assert " timeout " in line
        assert "ai-r2 run --service personal-rag --job " in line
        assert "-- files-backup " in line
        assert line.endswith("> /proc/1/fd/1 2>&1")
        assert "||" not in line and "if " not in line and ";" not in line  # no logic in the crontab


def test_the_crontab_runs_the_two_commands_the_program_has():
    jobs = {line.split("--job ")[1].split()[0]: line.split("-- files-backup ")[1].split()[0] for line in JOBS}
    assert jobs == {"files-backup": "run", "files-check": "check"}
