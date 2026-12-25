"""publish-site.sh against a real local repository, and the docs workflow's job split."""

import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "deploy/ci/publish-site.sh"


def git(repo, *args):
    done = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def publish(site, remote):
    return subprocess.run(
        ["bash", str(SCRIPT), str(site), str(remote)],
        capture_output=True,
        text=True,
        check=False,
    )


def setup(tmp_path):
    remote, site = tmp_path / "remote.git", tmp_path / "site"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    (site / "Home").mkdir(parents=True)
    (site / "index.html").write_text("home")
    (site / "Home/index.html").write_text("docs")
    return remote, site


def test_publishes_exactly_the_site_and_keeps_history(tmp_path):
    remote, site = setup(tmp_path)
    assert publish(site, remote).returncode == 0
    files = git(remote, "ls-tree", "-r", "--name-only", "gh-pages").split()
    assert sorted(files) == [".nojekyll", "Home/index.html", "index.html"]

    (site / "Home/index.html").unlink()
    (site / "New.html").write_text("new")
    assert publish(site, remote).returncode == 0
    files = git(remote, "ls-tree", "-r", "--name-only", "gh-pages").split()
    assert sorted(files) == [".nojekyll", "New.html", "index.html"]
    assert git(remote, "rev-list", "--count", "gh-pages") == "2"


def test_an_unchanged_site_pushes_nothing(tmp_path):
    remote, site = setup(tmp_path)
    publish(site, remote)
    head = git(remote, "rev-parse", "gh-pages")
    again = publish(site, remote)
    assert again.returncode == 0 and "unchanged" in again.stdout
    assert git(remote, "rev-parse", "gh-pages") == head


def test_an_empty_build_is_refused(tmp_path):
    remote, site = setup(tmp_path)
    (site / "index.html").unlink()
    assert publish(site, remote).returncode == 1
    assert git(remote, "branch", "--list") == ""


def test_the_job_that_installs_packages_cannot_write():
    text = (ROOT / ".github/workflows/docs.yml").read_text()
    workflow = yaml.safe_load(text)
    assert workflow["permissions"] == {}
    writers = {
        name
        for name, job in workflow["jobs"].items()
        if "write" in job["permissions"].values()
    }
    assert writers == {"publish"}
    runs = [step.get("run", "") for step in workflow["jobs"]["publish"]["steps"]]
    assert [run.split()[:2] for run in runs if run] == [
        ["bash", "deploy/ci/publish-site.sh"]
    ]
    assert "--require-hashes" in text
