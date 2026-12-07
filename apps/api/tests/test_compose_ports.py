"""Published ports must name a bind address, so none listens on every interface."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PREFIX = "${BIND_ADDRESS:-127.0.0.1}:"


def published_ports(text: str) -> list[str]:
    ports, indent = [], None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped == "ports:":
            indent = len(line) - len(line.lstrip())
        elif indent is not None:
            if stripped.startswith("- ") and len(line) - len(line.lstrip()) > indent:
                ports.append(stripped[2:].strip("\"'"))
            elif stripped and not stripped.startswith("#"):
                indent = None
    return ports


def test_every_published_port_defaults_to_localhost():
    files = sorted(ROOT.glob("docker-compose*.yml"))
    found = [(f.name, p) for f in files for p in published_ports(f.read_text())]
    assert len(found) >= 4, found
    assert [x for x in found if not x[1].startswith(PREFIX)] == []


def test_ports_are_not_published_through_other_syntax():
    for f in ROOT.glob("docker-compose*.yml"):
        assert not re.search(r"ports:\s*\[|network_mode:\s*[\"']?host", f.read_text()), f.name
