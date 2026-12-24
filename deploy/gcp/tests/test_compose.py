"""What the VM's containers are allowed to do (deploy/gcp/compose.yaml).
deploy/ci/compose-smoke.sh starts the real images with these settings."""

from pathlib import Path

import pytest
import yaml

COMPOSE = Path(__file__).resolve().parents[1] / "compose.yaml"
SERVICES = yaml.safe_load(COMPOSE.read_text())["services"]


@pytest.mark.parametrize("name", sorted(SERVICES))
def test_containers_are_read_only_and_limited(name):
    service = SERVICES[name]
    assert service["read_only"] is True
    assert 0 < service["pids_limit"] <= 512
    assert service["mem_limit"]
    assert service["cap_drop"] == ["ALL"]
    assert "no-new-privileges:true" in service["security_opt"]
    assert not service.get("privileged") and "cap_add" not in service
    assert not any("docker.sock" in v for v in service["volumes"])


def test_only_caddy_publishes_ports():
    assert [n for n, s in SERVICES.items() if "ports" in s] == ["caddy"]
