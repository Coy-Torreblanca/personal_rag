"""The post-deploy suite must never run, or fail, without its settings."""

import os
import subprocess
import sys
from pathlib import Path

API = Path(__file__).resolve().parents[1]


def run_pytest(*args: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if not k.startswith("SMOKE_")}
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *args],
        cwd=API, env=env, capture_output=True, text=True, timeout=60,
    )


def test_every_postdeploy_test_is_skipped_without_settings():
    result = run_pytest("postdeploy")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "skipped" in result.stdout and "passed" not in result.stdout


def test_ci_does_not_collect_the_postdeploy_suite():
    result = run_pytest("--collect-only", "-o", "addopts=", "-q")  # default test paths, as CI runs them
    assert "tests/test_main.py" in result.stdout, "collected nothing"
    assert "postdeploy/" not in result.stdout
