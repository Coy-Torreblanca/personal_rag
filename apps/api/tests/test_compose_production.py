"""Production is reachable only through the tunnel, with the login check on."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


def services(name: str) -> dict:
    return yaml.safe_load((ROOT / name).read_text())["services"]


BASE = services("docker-compose.yml")
PROD = services("docker-compose.prod.yml")


def test_production_publishes_no_port():
    published = [n for s in (BASE, PROD) for n, v in s.items() if "ports" in v]
    assert published == []


def test_production_turns_the_login_check_on():
    env = PROD["api"]["environment"]
    assert env["API_AUTH"] == "access"
    for name in ("ACCESS_TEAM_DOMAIN", "ACCESS_AUD", "CORS_ALLOWED_ORIGINS"):
        assert env[name].startswith("${" + name + ":?"), name


def test_production_requires_the_owner_ids_the_mcp_server_saves_under():
    env = PROD["api"]["environment"]
    for name in ("MCP_ORGANIZATION_ID", "MCP_USER_ID"):
        assert env[name].startswith("${" + name + ":?"), name


def test_the_tunnel_network_is_isolated_from_the_others():
    compose = yaml.safe_load((ROOT / "docker-compose.prod.yml").read_text())
    assert compose["networks"]["edge"]["driver_opts"] == {"isolate": "strict"}


def test_the_tunnel_reaches_only_the_api_and_the_page():
    assert PROD["tunnel"]["networks"] == ["edge"]
    on_edge = {n for n, v in PROD.items() if "edge" in v.get("networks", [])}
    assert on_edge == {"tunnel", "api", "web"}
    # Compose adds an override's networks to the base file's, so naming the
    # base one again would list it twice.
    for name in ("api", "web"):
        assert BASE[name]["networks"] == ["30ai-network"], name
        assert PROD[name]["networks"] == ["edge"], name


def test_the_production_page_calls_its_own_origin():
    web = PROD["web"]
    assert web["build"]["args"]["NEXT_PUBLIC_API_URL"] == ""
    assert web["environment"]["NEXT_PUBLIC_API_URL"] == ""
