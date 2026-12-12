"""Every container runs an init process (`init: true`).

Without one, PID 1 is the app itself (celery, crond...). A health check run
with `podman exec` leaves a dead child that the app never collects, and each
dead child keeps a kernel session keyring until the VM runs out of keys.
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]

# The file sets that actually run (docs/DEPLOYMENT.md, "Compose file layout").
STACKS = {
    "dev": ["docker-compose.yml", "docker-compose.override.yml"],
    "prod": ["docker-compose.yml", "docker-compose.prod.yml"],
}


def merged(files: list[str]) -> dict:
    """Services as compose merges them: a later file's key replaces an earlier one's."""
    out: dict[str, dict] = {}
    for name in files:
        for svc, conf in yaml.safe_load((ROOT / name).read_text())["services"].items():
            out.setdefault(svc, {}).update(conf)
    return out


def test_every_service_in_every_stack_runs_an_init_process():
    for stack, files in STACKS.items():
        services = merged(files)
        assert len(services) >= 5, (stack, list(services))
        missing = [n for n, c in services.items() if c.get("init") is not True]
        assert missing == [], f"{stack}: add `init: true` to {missing}"


def test_a_service_only_an_override_file_defines_still_sets_init():
    # An override-only service can't inherit it from the base file.
    base = set(merged(STACKS["dev"][:1]))
    for name in ("docker-compose.override.yml", "docker-compose.prod.yml"):
        conf = yaml.safe_load((ROOT / name).read_text())["services"]
        for svc, c in conf.items():
            if svc not in base:
                assert c.get("init") is True, f"{name}: {svc}"
