"""The Python locks: exact versions with hashes, in step with their .in files."""

import re
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[3]
LOCKS = ["backend/requirements", "backend/requirements-dev", "requirements-docs"]


def wanted(name):
    lines = (ROOT / f"{name}.in").read_text().splitlines()
    return [Requirement(x) for x in (line.split("#")[0].strip() for line in lines) if x]


def locked(name):
    """{package: version}; fails on an entry without == or a hash."""
    text = (ROOT / f"{name}.txt").read_text().replace("\\\n", " ")
    out = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        entry = re.match(r"([A-Za-z0-9._-]+)==([^\s;]+)", line)
        assert entry, f"not an exact version: {line[:80]}"
        assert re.search(r"--hash=sha256:[0-9a-f]{64}", line), f"no hash: {line[:80]}"
        out[canonicalize_name(entry[1])] = entry[2]
    return out


@pytest.mark.parametrize("name", LOCKS)
def test_every_wanted_package_is_locked_at_an_allowed_version(name):
    lock = locked(name)
    for req in wanted(name):
        version = lock.get(canonicalize_name(req.name))
        assert version, f"{req.name} is missing: run deploy/ci/lock-python.sh"
        assert req.specifier.contains(version, prereleases=True), f"{req} vs {version}"


def test_tests_run_with_the_runtime_versions():
    runtime, dev = locked(LOCKS[0]), locked(LOCKS[1])
    assert {p: v for p, v in dev.items() if p in runtime and runtime[p] != v} == {}


def test_the_image_and_ci_install_only_the_lock():
    install = re.compile(r"pip install [^\n]*requirements[^\n]*")
    for path in ["backend/Dockerfile", *(ROOT / ".github/workflows").glob("*.yml")]:
        for command in install.findall((ROOT / path).read_text()):
            assert "--require-hashes" in command, f"{path}: {command}"
