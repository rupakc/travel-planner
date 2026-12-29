"""deploy.sh end to end with fake docker/curl/systemctl (deploy_fakes.py): no
registry, no containers, no root. Linux only (flock, GNU coreutils), like the
VM; CI runs it in the backend test job and in host_checks.sh (Debian 13).

Covers the app (upgrade, health rollback, holds, downgrades, --rollback) and
the edge: SPA swap without a restart, Caddyfile hot reload, Caddy runtime
changes (drain + recreate + checks + rollback), migration from the old
images.env with the image-baked SPA, pruning, GHCR back-off, signature
failures and the cheap no-change run.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
DEPLOY = HERE.parent / "host" / "deploy.sh"
FAKES = HERE / "deploy_fakes.py"
APP = "ghcr.io/rupakc/travel-planner-app"
CADDY = "ghcr.io/rupakc/travel-planner-caddy"

pytestmark = pytest.mark.skipif(
    not sys.platform.startswith("linux") or shutil.which("flock") is None,
    reason="deploy.sh needs Linux (flock, GNU mv -T/stat -c), like the VM",
)

CADDYFILE = "{$SITE_HOST} {\n\tfile_server\n}\n"


def d(n: int) -> str:
    return f"sha256:{n:064d}"


class World:
    """The simulated VM + registry around one deploy.sh."""

    def __init__(self, root: Path):
        self.sim = root / "sim"
        self.opt = root / "opt"
        self.edge = root / "edge"
        self.state = root / "run"
        for p in (
            self.sim / "bin",
            self.sim / "images",
            self.sim / "registry",
            self.opt,
        ):
            p.mkdir(parents=True)
        (self.opt / "site.env").write_text("SITE_HOST=x.sslip.io\nACME_EMAIL=a@b.c\n")
        (self.opt / "compose.yaml").write_text("services: {} # v1\n")
        for name in ("docker", "curl", "systemctl"):
            dst = self.sim / "bin" / name
            shutil.copy(FAKES, dst)
            dst.chmod(0o755)
        shutil.copy(FAKES, self.opt / "governor.py")
        (self.opt / "governor.py").chmod(0o755)
        logger = self.sim / "bin" / "logger"
        logger.write_text("#!/bin/sh\nexit 0\n")
        logger.chmod(0o755)
        self.env = {
            **os.environ,
            "SIM": str(self.sim),
            "PATH": f"{self.sim / 'bin'}:{os.environ['PATH']}",
            "COMPOSE_DIR": str(self.opt),
            "EDGE_DIR": str(self.edge),
            "STATE_DIR": str(self.state),
            "LOCK": str(root / "lock"),
            "VOYAGER_DEPLOY_CONFIG": str(root / "none"),
            "HEALTH_TIMEOUT": "0",
            "CADDY_HEALTH_TIMEOUT": "0",
            "DRAIN_TIMEOUT": "30",
            "POLL": "0",
            "APP_STREAMS_URL": "http://172.30.0.10:8001/internal/streams",
        }
        self.output = ""

    # ── registry / images ──
    def app_image(self, n: int, build: int) -> str:
        img = self.sim / "images" / d(n).removeprefix("sha256:")
        img.mkdir()
        (img / "labels").write_text(f"io.voyager.build={build}\n")
        return f"{APP}@{d(n)}"

    def caddy_image(
        self,
        n: int,
        build: int,
        runtime: str | None = "r1",
        spa: str | None = None,
        caddyfile: str = CADDYFILE,
        extra: dict[str, str] | None = None,
    ) -> str:
        img = self.sim / "images" / d(n).removeprefix("sha256:")
        srv = img / "srv"
        (srv / "assets").mkdir(parents=True)
        tag = spa or f"v{n}"
        (srv / "index.html").write_text(
            f'<html><script type="module" src="/assets/index-{tag}.js"></script>'
            f'<link rel="stylesheet" href="/assets/index-{tag}.css"></html>\n'
        )
        (srv / "assets" / f"index-{tag}.js").write_text(f"js {tag}\n")
        (srv / "assets" / f"index-{tag}.css").write_text(f"css {tag}\n")
        (srv / "favicon.svg").write_text("<svg/>\n")
        for rel, content in (extra or {}).items():
            (srv / rel).write_text(content)
        (img / "Caddyfile").write_text(caddyfile)
        lbl = f"io.voyager.build={build}\n"
        if runtime:
            lbl += f"io.voyager.caddy-runtime={runtime}\n"
        (img / "labels").write_text(lbl)
        return f"{CADDY}@{d(n)}"

    def prod(self, app: str | None = None, caddy: str | None = None) -> None:
        if app:
            (self.sim / "registry" / "app").write_text(app.split("@")[1])
        if caddy:
            (self.sim / "registry" / "caddy").write_text(caddy.split("@")[1])

    def flag(self, name: str, value: str = "") -> None:
        with open(self.sim / name, "a") as f:
            f.write(value + "\n" if value else "")

    def unflag(self, name: str) -> None:
        (self.sim / name).unlink(missing_ok=True)

    # ── run + inspect ──
    def run(self, *args: str) -> int:
        (self.sim / "calls.log").write_text("")
        p = subprocess.run(
            ["bash", str(DEPLOY), *args],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        self.output = p.stderr
        return p.returncode

    @property
    def calls(self) -> list[str]:
        return (self.sim / "calls.log").read_text().splitlines()

    def count(self, prefix: str) -> int:
        return sum(1 for c in self.calls if c.startswith(prefix))

    def images(self) -> dict[str, str]:
        out = {}
        for ln in (self.opt / "images.env").read_text().splitlines():
            if "=" in ln and not ln.startswith("#"):
                k, _, v = ln.partition("=")
                out[k] = v
        return out

    def link(self, name: str) -> str:
        p = self.edge / name
        return os.readlink(p) if p.is_symlink() else ""

    def release_of(self, ref: str) -> str:
        return "releases/" + ref.split("@sha256:")[1]

    def served_index(self) -> str:
        return (self.edge / "current" / "srv" / "index.html").read_text()

    def caddy_config(self) -> str:
        return (self.sim / "running" / "caddy.config").read_text()

    def held(self) -> list[str]:
        p = self.opt / "failed-digests"
        return p.read_text().split() if p.exists() else []

    def mails(self) -> list[str]:
        p = self.sim / "mail.log"
        return p.read_text().split() if p.exists() else []

    def starts(self) -> int:
        p = self.sim / "systemctl.log"
        log = p.read_text().splitlines() if p.exists() else []
        assert "BLOCKING" not in log
        return log.count("start --no-block voyager.service")


@pytest.fixture
def w(tmp_path):
    return World(tmp_path)


@pytest.fixture
def live(w):
    """A VM after its first deploy: app 1 (build 1) + Caddy 100 (build 1)."""
    w.prod(w.app_image(1, 1), w.caddy_image(100, 1))
    assert w.run() == 0, w.output
    return w


# ── First deploy ────────────────────────────────────────────────────────


def test_first_deploy_on_a_fresh_vm(w):
    app, caddy = w.app_image(1, 1), w.caddy_image(100, 1)
    w.prod(app, caddy)
    assert w.run() == 0, w.output
    img = w.images()
    assert img["APP_IMAGE"] == app
    assert img["CADDY_IMAGE"] == caddy
    assert img["CADDY_CONTENT_IMAGE"] == caddy
    assert "PENDING_CADDY_IMAGE" not in img
    assert w.link("current") == w.release_of(caddy)
    assert "index-v100.js" in w.served_index()
    assert w.count("COSIGN") == 2
    # voyager.service queued (--no-block) so its ExecStop runs at shutdown
    assert w.starts() == 1


def test_release_files_are_plain_world_readable_and_described(live):
    rel = live.edge / live.release_of(f"{CADDY}@{d(100)}")
    assert (rel / "SOURCE").read_text().strip() == f"{CADDY}@{d(100)}"
    assert (rel / "BUILD").read_text().strip() == "1"
    for p in [rel, *rel.rglob("*")]:
        assert not p.is_symlink()
        mode = p.stat().st_mode & 0o7777
        assert mode == (0o755 if p.is_dir() else 0o644), (p, oct(mode))
    # relative links: valid inside the container's /edge mount too
    assert not os.path.isabs(live.link("current"))


def test_nothing_new_is_cheap(live):
    assert live.run() == 0, live.output  # converges once (stamp written)
    assert live.run() == 0, live.output
    docker = [c for c in live.calls if c.startswith("docker ")]
    # one `docker ps` and nothing else: no compose, no pull, no cosign
    assert docker == [c for c in docker if c.startswith("docker ps")], docker
    assert len(docker) == 1
    assert live.count("CURL head") == 2
    # the anonymous token is cached: two HEAD requests and nothing else
    assert live.count("CURL") == 2


def test_stopped_container_is_brought_back(live):
    live.run()
    live.flag("stopped", "caddy")
    assert live.run() == 0
    assert live.count("START caddy") == 1
    assert live.count("RECREATE") == 0


def test_changed_app_env_converges(live):
    live.run()
    (live.opt / "app.env").write_text("X=1\n")
    assert live.run() == 0
    assert live.count("docker compose") >= 1


# ── App ─────────────────────────────────────────────────────────────────


def test_app_upgrade_rollback_hold_and_downgrade(live):
    w = live
    w.prod(app=w.app_image(2, 2))
    assert w.run() == 0
    assert w.images()["APP_IMAGE"] == f"{APP}@{d(2)}"
    assert w.count("RECREATE app") == 1 and w.count("RECREATE caddy") == 0

    assert w.run("--rollback") == 0
    assert w.images()["APP_IMAGE"] == f"{APP}@{d(1)}"
    assert f"{APP}@{d(2)}" in w.held()
    assert w.run() == 0
    assert w.images()["APP_IMAGE"] == f"{APP}@{d(1)}", "held digest redeployed"
    assert w.count("COSIGN") == 0

    w.prod(app=w.app_image(3, 3))  # a newer digest ends the hold
    assert w.run() == 0
    assert w.images()["APP_IMAGE"] == f"{APP}@{d(3)}"

    bad = w.app_image(4, 4)
    w.flag("unhealthy", bad)
    w.prod(app=bad)
    assert w.run() == 1
    assert w.images()["APP_IMAGE"] == f"{APP}@{d(3)}"
    assert bad in w.held()
    assert "[voyager]_deploy_rolled_back" in w.mails()
    assert w.run() == 0 and w.count("COSIGN") == 0  # held: not retried

    w.prod(app=f"{APP}@{d(1)}")  # prod moved back to an older build
    assert w.run() == 0
    assert w.images()["APP_IMAGE"] == f"{APP}@{d(3)}"
    assert w.run() == 0 and w.count("COSIGN") == 0  # refusal remembered
    assert w.run("--allow-downgrade") == 0
    assert w.images()["APP_IMAGE"] == f"{APP}@{d(1)}"


def test_app_upgrade_drains_open_streams_first(live):
    w = live
    new = w.app_image(2, 2)
    w.prod(app=new)
    (w.sim / "streams").write_text("2")
    assert w.run() == 0, w.output
    calls = w.calls
    assert calls.index("STREAMS 0") < calls.index(f"RECREATE app {new}")
    assert w.count("STREAMS") == 3
    assert "drain: no open streams" in w.output


def test_app_drain_gives_up_after_the_timeout(live):
    w = live
    w.env["DRAIN_TIMEOUT"] = "0"
    w.prod(app=w.app_image(2, 2))
    (w.sim / "streams").write_text("50")
    assert w.run() == 0
    assert "still open after 0s; recreating app anyway" in w.output
    assert w.count("RECREATE app") == 1


def test_unhealthy_app_rolls_back_without_a_second_drain(live):
    w = live
    bad = w.app_image(2, 2)
    w.flag("unhealthy", bad)
    w.prod(app=bad)
    assert w.run() == 1
    assert w.count("STREAMS") == 1  # before the upgrade only, not the rollback
    assert w.count("RECREATE app") == 2


def test_refused_app_downgrade_does_not_drain(live):
    w = live
    w.prod(app=w.app_image(2, 2))
    assert w.run() == 0
    w.prod(app=f"{APP}@{d(1)}")
    assert w.run() == 0
    assert w.count("STREAMS") == 0 and w.count("RECREATE") == 0


def test_stopped_unit_is_started_again(live):
    (live.sim / "unit_active").unlink()
    assert live.run() == 0
    assert live.starts() == 2


# ── Edge: SPA swap, Caddyfile reload ─────────────────────────────────────


def test_content_only_update_swaps_the_spa_without_restart(live):
    w = live
    new = w.caddy_image(101, 2)
    w.prod(caddy=new)
    assert w.run() == 0, w.output
    assert w.count("RECREATE") == 0
    assert w.count("RELOAD") == 0 and w.count("ADAPT") == 0  # Caddyfile unchanged
    img = w.images()
    assert img["CADDY_IMAGE"] == f"{CADDY}@{d(100)}"  # runtime untouched
    assert img["CADDY_CONTENT_IMAGE"] == new
    assert img["PREV_CADDY_CONTENT_IMAGE"] == f"{CADDY}@{d(100)}"
    assert w.link("current") == w.release_of(new)
    assert w.link("prev1") == w.release_of(f"{CADDY}@{d(100)}")
    assert "index-v101.js" in w.served_index()
    assert w.count("GET /") >= 2  # index + an asset checked through Caddy
    # the live content image is kept (offline rebuild of a lost edge dir)...
    assert not any(c.startswith("RMI") for c in w.calls)
    assert w.run() == 0 and w.count("COSIGN") == 0
    # ...and dropped once it is replaced (never the runtime image)
    w.prod(caddy=w.caddy_image(102, 3))
    assert w.run() == 0
    assert f"RMI {new}" in w.calls
    assert f"RMI {CADDY}@{d(100)}" not in w.calls


def test_the_name_before_a_move_reaches_caddys_config(live):
    w = live
    site = w.opt / "site.env"
    w.prod(caddy=w.caddy_image(101, 2, caddyfile=CADDYFILE + "# a\n"))
    assert w.run() == 0, w.output
    assert not any("OLD_SITE_HOST" in c for c in w.calls)
    site.write_text(site.read_text() + "OLD_SITE_HOST=old.example\n")
    w.prod(caddy=w.caddy_image(102, 3, caddyfile=CADDYFILE + "# b\n"))
    assert w.run() == 0, w.output
    assert any(c.endswith(" OLD_SITE_HOST=old.example") for c in w.calls)


def test_changed_caddyfile_is_validated_and_hot_reloaded(live):
    w = live
    new = w.caddy_image(101, 2, caddyfile=CADDYFILE + "# header tweak\n")
    w.prod(caddy=new)
    assert w.run() == 0, w.output
    assert w.count("RECREATE") == 0
    # validated with the running runtime image, never inside Caddy's container
    assert f"ADAPT {CADDY}@{d(100)}" in w.calls
    assert w.count("RELOAD") == 1
    assert "# header tweak" in w.caddy_config()
    rel = w.edge / w.release_of(new)
    assert (rel / "caddy.json").exists()


def test_invalid_caddyfile_is_refused_before_anything_switches(live):
    w = live
    new = w.caddy_image(101, 2, caddyfile="INVALID {\n")
    w.prod(caddy=new)
    assert w.run() == 1
    assert w.link("current") == w.release_of(f"{CADDY}@{d(100)}")
    assert w.count("RELOAD") == 0
    assert new in w.held()
    assert "[voyager]_Caddy_deploy_refused" in w.mails()
    assert not (w.edge / w.release_of(new)).exists()  # pruned


def test_reload_failure_keeps_old_config_and_switches_back(live):
    w = live
    before = w.caddy_config()
    new = w.caddy_image(101, 2, caddyfile=CADDYFILE + "# new\n")
    w.prod(caddy=new)
    w.flag("reload_fail")
    assert w.run() == 1
    assert w.link("current") == w.release_of(f"{CADDY}@{d(100)}")
    assert w.link("prev1") == ""
    assert w.caddy_config() == before
    assert w.images()["CADDY_CONTENT_IMAGE"] == f"{CADDY}@{d(100)}"
    assert new in w.held()
    assert "[voyager]_Caddy_deploy_refused" in w.mails()
    w.unflag("reload_fail")
    assert w.run() == 0 and w.count("COSIGN") == 0  # held


def test_spa_served_wrongly_after_switch_is_switched_back_and_held(live):
    """Re-review N2: a wrong answer with the release in place is the
    content's fault; retrying would flip it live every 5 min forever."""
    w = live
    w.env["RETRY_SECONDS"] = "0"
    new = w.caddy_image(101, 2, caddyfile=CADDYFILE + "# changed\n")
    w.flag("serve_500")
    w.prod(caddy=new)
    reloads = 0
    for _ in range(3):
        w.run()
        reloads += w.count("RELOAD")
    assert w.link("current") == w.release_of(f"{CADDY}@{d(100)}")
    assert new in w.held()
    assert reloads == 2  # the new Caddyfile, then the old one back: once
    assert w.mails() == ["[voyager]_Caddy_deploy_refused"]


def test_symlink_in_the_spa_is_refused(live):
    w = live
    new = w.caddy_image(101, 2)
    os.symlink("/etc/passwd", w.sim / "images" / d(101)[7:] / "srv" / "assets" / "x.js")
    w.prod(caddy=new)
    assert w.run() == 1
    assert "non-regular file" in w.output
    assert w.link("current") == w.release_of(f"{CADDY}@{d(100)}")
    assert new in w.held()
    assert not any(p.is_symlink() for p in (w.edge / "releases").rglob("*"))


def test_index_loading_a_missing_asset_is_refused(live):
    w = live
    new = w.caddy_image(101, 2)
    (w.sim / "images" / d(101)[7:] / "srv" / "assets" / "index-v101.js").unlink()
    w.prod(caddy=new)
    assert w.run() == 1
    assert "missing /assets/index-v101.js" in w.output
    assert w.link("current") == w.release_of(f"{CADDY}@{d(100)}")


def test_prune_keeps_three_releases_and_older_assets_stay_servable(live):
    w = live
    for n in (101, 102, 103):
        w.prod(caddy=w.caddy_image(n, n - 99))
        assert w.run() == 0, w.output
    releases = sorted(p.name for p in (w.edge / "releases").iterdir())
    assert len(releases) == 3
    assert w.link("current") == w.release_of(f"{CADDY}@{d(103)}")
    assert w.link("prev1") == w.release_of(f"{CADDY}@{d(102)}")
    assert w.link("prev2") == w.release_of(f"{CADDY}@{d(101)}")
    # a browser holding release 101's or 102's index.html still gets its chunks
    for tag in ("v101", "v102", "v103"):
        found = [
            n
            for n in ("current", "prev1", "prev2")
            if (w.edge / n / "srv" / "assets" / f"index-{tag}.js").is_file()
        ]
        assert found, tag
    assert not (w.edge / w.release_of(f"{CADDY}@{d(100)}")).exists()


# ── Edge: Caddy runtime ──────────────────────────────────────────────────


def test_runtime_change_drains_recreates_and_checks(live):
    w = live
    new = w.caddy_image(101, 2, runtime="r2")
    w.prod(caddy=new)
    (w.sim / "streams").write_text("3")
    assert w.run() == 0, w.output
    calls = w.calls
    recreate = calls.index(f"RECREATE caddy {new}")
    drained = [i for i, c in enumerate(calls) if c == "STREAMS 0"]
    assert drained and drained[0] < recreate, "recreated before the streams ended"
    assert w.count("STREAMS") == 4
    assert f"ADAPT {new}" in calls  # validated with the NEW image's Caddy
    img = w.images()
    assert img["CADDY_IMAGE"] == new
    assert img["PREV_CADDY_IMAGE"] == f"{CADDY}@{d(100)}"
    assert img["CADDY_CONTENT_IMAGE"] == new
    assert w.count("RECREATE caddy") == 1
    assert any(c == "GET /" for c in calls[recreate:])  # served after recreate


def test_drain_gives_up_after_the_timeout(live):
    w = live
    w.env["DRAIN_TIMEOUT"] = "0"
    w.prod(caddy=w.caddy_image(101, 2, runtime="r2"))
    (w.sim / "streams").write_text("50")
    assert w.run() == 0
    assert "still open" in w.output
    assert w.count("RECREATE caddy") == 1


def test_runtime_recreate_failure_rolls_back_and_holds_the_runtime(live):
    w = live
    new = w.caddy_image(101, 2, runtime="r2")
    w.flag("broken", new)
    w.prod(caddy=new)
    assert w.run() == 1
    img = w.images()
    assert img["CADDY_IMAGE"] == f"{CADDY}@{d(100)}"
    assert img["CADDY_CONTENT_IMAGE"] == f"{CADDY}@{d(100)}"
    assert w.link("current") == w.release_of(f"{CADDY}@{d(100)}")
    assert (w.opt / "held-runtimes").read_text().split() == ["r2"]
    assert w.count("RECREATE caddy") == 2  # new, then back
    assert f"RMI {new}" in w.calls  # the failed runtime image is dropped
    assert "[voyager]_Caddy_deploy_rolled_back" in w.mails()
    # next run: the runtime is held, so the image ships only its SPA, on r1
    assert w.run() == 0, w.output
    assert w.count("RECREATE") == 0
    assert w.images()["CADDY_IMAGE"] == f"{CADDY}@{d(100)}"
    assert w.images()["CADDY_CONTENT_IMAGE"] == new
    assert "index-v101.js" in w.served_index()


def test_caddy_downgrade_refused_and_remembered(live):
    w = live
    w.prod(caddy=w.caddy_image(102, 5))
    assert w.run() == 0
    old = w.caddy_image(101, 3)
    w.prod(caddy=old)
    assert w.run() == 0
    assert w.images()["CADDY_CONTENT_IMAGE"] == f"{CADDY}@{d(102)}"
    assert "built before the live release" in w.output
    assert w.run() == 0 and w.count("COSIGN") == 0
    assert w.run("--allow-downgrade") == 0
    assert w.images()["CADDY_CONTENT_IMAGE"] == old


def test_signature_failure_is_refused_and_not_retried_every_minute(live):
    w = live
    new = w.caddy_image(101, 2)
    w.flag("verify_fail", new)
    w.prod(caddy=new)
    assert w.run() == 1
    assert w.count("PULL") == 0
    assert w.images()["CADDY_CONTENT_IMAGE"] == f"{CADDY}@{d(100)}"
    assert "signature check FAILED" in w.output
    assert w.run() == 1
    assert w.count("COSIGN") == 0  # retried after 10 min, not every minute


# ── Converge ─────────────────────────────────────────────────────────────


def test_compose_change_for_caddy_drains_before_recreate(live):
    w = live
    (w.opt / "compose.yaml").write_text("services: {} # v2\n")
    (w.sim / "streams").write_text("1")
    assert w.run() == 0
    calls = w.calls
    assert calls.index("STREAMS 0") < calls.index(f"RECREATE caddy {CADDY}@{d(100)}")
    assert w.run() == 0 and w.count("RECREATE") == 0


def test_rate_limited_registry_backs_off(live):
    w = live
    (w.state / "token").unlink()
    w.flag("registry/429")
    assert w.run() == 1
    assert "backing off" in w.output
    assert (w.state / "backoff").exists()
    w.unflag("registry/429")
    assert w.run() == 0
    assert w.count("CURL") == 0  # still backing off: GHCR not asked
    (w.state / "backoff").write_text("0 1")  # back-off over
    assert w.run() == 0
    assert w.count("CURL head") == 2
    assert not (w.state / "backoff").exists()


# ── Rollbacks ────────────────────────────────────────────────────────────


def test_rollback_edge_swaps_back_and_holds(live):
    w = live
    new = w.caddy_image(101, 2, caddyfile=CADDYFILE + "# v2\n")
    w.prod(caddy=new)
    assert w.run() == 0
    assert w.run("--rollback-edge") == 0, w.output
    assert w.link("current") == w.release_of(f"{CADDY}@{d(100)}")
    # the release we left stays an asset fallback for browsers that loaded it
    assert w.link("prev1") == w.release_of(new)
    assert w.images()["CADDY_CONTENT_IMAGE"] == f"{CADDY}@{d(100)}"
    assert w.count("RELOAD") == 1 and "# v2" not in w.caddy_config()
    assert w.count("RECREATE") == 0
    assert new in w.held()
    assert w.run() == 0
    assert w.link("current") == w.release_of(f"{CADDY}@{d(100)}")


def test_rollback_caddy_runtime(live):
    w = live
    new = w.caddy_image(101, 2, runtime="r2")
    w.prod(caddy=new)
    assert w.run() == 0
    assert w.run("--rollback-caddy") == 0, w.output
    img = w.images()
    assert img["CADDY_IMAGE"] == f"{CADDY}@{d(100)}"
    assert img["PREV_CADDY_IMAGE"] == new
    assert (w.opt / "held-runtimes").read_text().split() == ["r2"]
    assert w.count("RECREATE caddy") == 1


def test_rollback_caddy_then_frontend_merge_ships_spa_without_recreate(live):
    """Reviewer I2: a frontend-only merge after --rollback-caddy must not
    recreate Caddy onto the runtime the operator rolled back from."""
    w = live
    bad = w.caddy_image(101, 2, runtime="r2")
    w.prod(caddy=bad)
    assert w.run() == 0
    assert w.run("--rollback-caddy") == 0, w.output
    nxt = w.caddy_image(102, 3, runtime="r2")  # same (held) runtime
    w.prod(caddy=nxt)
    assert w.run() == 0, w.output
    assert w.count("RECREATE") == 0
    assert w.images()["CADDY_IMAGE"] == f"{CADDY}@{d(100)}"
    assert w.images()["CADDY_CONTENT_IMAGE"] == nxt
    assert "index-v102.js" in w.served_index()
    # a new runtime id ends the hold
    w.prod(caddy=w.caddy_image(103, 4, runtime="r3"))
    assert w.run() == 0
    assert w.count("RECREATE caddy") == 1


def test_window_flag_is_a_harmless_alias(live):
    w = live
    new = w.caddy_image(101, 2)
    w.prod(caddy=new)
    assert w.run("--window") == 0
    assert w.images()["CADDY_CONTENT_IMAGE"] == new
    assert w.count("RECREATE") == 0


# ── Migration from the image-baked SPA (old images.env) ──────────────────


def _old_vm(w: World, pending: str = "") -> str:
    """The VM before this change: Caddy runs an unlabelled image with its SPA
    baked in, no edge directory, images.env without the content keys."""
    old_caddy = w.caddy_image(90, 1, runtime=None, spa="old")
    app = w.app_image(1, 1)
    w.flag("present", old_caddy)
    w.flag("present", app)
    (w.opt / "images.env").write_text(
        f"APP_IMAGE={app}\nCADDY_IMAGE={old_caddy}\nPREV_APP_IMAGE=\n"
        f"PREV_CADDY_IMAGE=\nPENDING_CADDY_IMAGE={pending}\nUPDATED=x\n"
    )
    run = w.sim / "running"
    run.mkdir()
    (run / "app").write_text(app)
    (run / "caddy").write_text(old_caddy)
    (run / "caddy.hash").write_text("hash-of-the-old-compose.yaml")
    (run / "caddy.config").write_text("baked")
    (w.sim / "unit_active").touch()
    (w.opt / "compose.yaml").write_text("services: {} # new, with the edge mount\n")
    w.prod(app, old_caddy)
    return old_caddy


def test_migration_with_the_new_image_published_recreates_caddy_once(w):
    _old_vm(w)
    new = w.caddy_image(101, 2, runtime="r1")
    w.prod(caddy=new)
    (w.sim / "streams").write_text("2")
    assert w.run() == 0, w.output
    assert w.count("RECREATE caddy") == 1
    assert f"RECREATE caddy {new}" in w.calls
    img = w.images()
    assert img["CADDY_IMAGE"] == new and img["CADDY_CONTENT_IMAGE"] == new
    assert "PENDING_CADDY_IMAGE" not in img
    assert w.link("current") == w.release_of(new)
    assert "index-v101.js" in w.served_index()
    # the old image's SPA stays as an asset fallback
    assert (w.edge / "prev1" / "srv" / "assets" / "index-old.js").is_file()
    assert w.run() == 0 and w.count("RECREATE") == 0


def test_migration_before_the_new_image_keeps_serving_the_old_spa(w):
    old = _old_vm(w)
    assert w.run() == 0, w.output
    assert w.link("current") == w.release_of(old)
    assert "index-old.js" in w.served_index()
    assert w.images()["CADDY_CONTENT_IMAGE"] == old
    assert w.count("RECREATE caddy") == 1  # the new compose.yaml, drained
    assert w.run() == 0 and w.count("RECREATE") == 0


def test_lost_edge_directory_is_rebuilt_from_the_pinned_image(live):
    w = live
    shutil.rmtree(w.edge)
    assert w.run() == 0, w.output
    assert w.link("current") == w.release_of(f"{CADDY}@{d(100)}")
    assert w.count("RECREATE") == 0


# ── Failures: infrastructure retries, content holds (review C1/I1/I3) ──


def test_failing_app_pull_aborts_before_the_downgrade_check(live):
    """Probe C1: a failed pull used to leave the label unreadable, skip the
    downgrade check and pin an older digest."""
    w = live
    w.prod(app=w.app_image(3, 3))
    assert w.run() == 0
    old = w.app_image(2, 2)  # signed, but built by an older run
    w.flag("fail_pull")
    w.prod(app=old)
    assert w.run() == 1
    assert w.images()["APP_IMAGE"] == f"{APP}@{d(3)}"
    assert old not in w.held()
    assert w.count("RECREATE") == 0
    w.unflag("fail_pull")
    w.env["RETRY_SECONDS"] = "0"
    assert w.run() == 0
    assert w.images()["APP_IMAGE"] == f"{APP}@{d(3)}"  # refused once readable
    assert old in (w.opt / "refused-digests").read_text().split()


def test_transient_caddy_pull_failure_holds_nothing(live):
    """Probe I1: a GHCR blip must not hold a good, signed digest."""
    w = live
    new = w.caddy_image(101, 2)
    w.flag("fail_pull")
    w.prod(caddy=new)
    assert w.run() == 1
    assert new not in w.held()
    assert w.mails() == []
    w.unflag("fail_pull")
    assert w.run() == 1 and w.count("COSIGN") == 0  # waits RETRY_SECONDS
    w.env["RETRY_SECONDS"] = "0"
    assert w.run() == 0
    assert w.images()["CADDY_CONTENT_IMAGE"] == new


def test_unreadable_build_label_is_refused_not_pinned(live):
    w = live
    img = w.app_image(2, 2)
    (w.sim / "images" / d(2)[7:] / "labels").write_text("")  # no build label
    w.prod(app=img)
    assert w.run() == 1
    assert w.images()["APP_IMAGE"] == f"{APP}@{d(1)}"
    assert img in (w.opt / "refused-digests").read_text().split()


def test_app_compose_failure_rolls_back_without_holding(live):
    w = live
    new = w.app_image(2, 2)
    w.flag("fail_up", "app")
    w.prod(app=new)
    assert w.run() == 1
    assert w.images()["APP_IMAGE"] == f"{APP}@{d(1)}"
    assert new not in w.held()
    assert "[voyager]_app_deploy_failed_(docker)" in w.mails()
    w.unflag("fail_up")
    w.env["RETRY_SECONDS"] = "0"
    assert w.run() == 0
    assert w.images()["APP_IMAGE"] == new


def test_compose_up_that_keeps_the_old_container_is_not_trusted(live):
    """compose exits 0 but the old container still runs: health of the OLD
    image must not count for the new digest."""
    w = live
    new = w.app_image(2, 2)
    w.flag("noop_up", "app")
    w.prod(app=new)
    assert w.run() == 1
    assert w.images()["APP_IMAGE"] == f"{APP}@{d(1)}"
    assert "app deploy failed (image)" in w.output


def test_caddy_runtime_compose_failure_rolls_back_without_holding(live):
    w = live
    new = w.caddy_image(101, 2, runtime="r2")
    w.flag("noop_up", "caddy")
    w.prod(caddy=new)
    assert w.run() == 1
    img = w.images()
    assert img["CADDY_IMAGE"] == f"{CADDY}@{d(100)}"
    assert not (w.opt / "held-runtimes").exists()
    assert new not in w.held()


def test_docker_create_or_cp_failure_holds_nothing(live):
    w = live
    for fault in ("fail_create", "fail_cp"):
        new = w.caddy_image(101 if fault == "fail_create" else 102, 2)
        w.flag(fault)
        w.prod(caddy=new)
        assert w.run() == 1, fault
        assert new not in w.held(), fault
        assert w.link("current") == w.release_of(f"{CADDY}@{d(100)}")
        assert w.mails() == []
        w.unflag(fault)


def test_adapt_that_cannot_run_holds_nothing(live):
    w = live
    new = w.caddy_image(101, 2, caddyfile=CADDYFILE + "# x\n")
    w.flag("fail_adapt_infra")
    w.prod(caddy=new)
    assert w.run() == 1
    assert new not in w.held()
    assert w.link("current") == w.release_of(f"{CADDY}@{d(100)}")


def test_reload_with_caddy_down_holds_nothing(live):
    w = live
    w.flag("broken", f"{CADDY}@{d(100)}")
    new = w.caddy_image(101, 2, caddyfile=CADDYFILE + "# x\n")
    w.prod(caddy=new)
    assert w.run() == 1
    assert new not in w.held()
    assert w.link("current") == w.release_of(f"{CADDY}@{d(100)}")


def test_missing_release_build_falls_back_to_the_runtime_label(live):
    """Review M1: no current/BUILD → the running Caddy's label, never 'any'."""
    w = live
    (w.edge / "current" / "BUILD").write_text("")
    w.prod(caddy=w.caddy_image(101, 0))  # older than the runtime (build 1)
    assert w.run() == 0
    assert w.images()["CADDY_CONTENT_IMAGE"] == f"{CADDY}@{d(100)}"
    assert "built before the live release" in w.output


def test_broken_edge_does_not_block_app_deploys_and_mails_once(live):
    """Review I3."""
    w = live
    shutil.rmtree(w.edge)
    w.flag("fail_create")  # the edge can't be rebuilt
    w.prod(app=w.app_image(2, 2))
    assert w.run() == 0, w.output
    assert w.images()["APP_IMAGE"] == f"{APP}@{d(2)}"
    assert w.count("RECREATE caddy") == 0
    assert w.mails() == ["[voyager]_edge_release_missing"]
    assert w.run() == 0
    assert w.mails() == ["[voyager]_edge_release_missing"]  # not again within the hour
    assert w.run("--rollback") == 0  # app rollback still works
    assert w.images()["APP_IMAGE"] == f"{APP}@{d(1)}"


def test_old_app_images_are_removed_keeping_current_and_previous(live):
    w = live
    for n in (2, 3):
        w.prod(app=w.app_image(n, n))
        assert w.run() == 0
    assert f"RMI {APP}@{d(1)}" in w.calls
    img = w.images()
    assert (img["APP_IMAGE"], img["PREV_APP_IMAGE"]) == (
        f"{APP}@{d(3)}",
        f"{APP}@{d(2)}",
    )


def test_staging_directory_is_private(live):
    assert (live.edge / ".staging").stat().st_mode & 0o777 == 0o700


def test_rollback_edge_twice_toggles_back_and_releases_the_hold(live):
    w = live
    new = w.caddy_image(101, 2)
    w.prod(caddy=new)
    assert w.run() == 0
    assert w.run("--rollback-edge") == 0
    assert new in w.held()
    assert w.run("--rollback-edge") == 0, w.output
    assert w.link("current") == w.release_of(new)
    assert new not in w.held()
    assert f"{CADDY}@{d(100)}" in w.held()


def test_step_really_stops_a_function_at_its_first_failing_command(tmp_path):
    """Review C1: bash ignores `set -e` inside functions called from if/||/&&.
    deploy.sh runs every deploy step through `step`, in plain context, so an
    unchecked failing command ends the step there (and the caller goes on)."""
    src = DEPLOY.read_text()
    body = src[src.index("STEP_RC=0\n") : src.index("# ── images.env")]
    script = tmp_path / "s.sh"
    script.write_text(
        "set -euo pipefail\nload_images() { :; }\n"
        + body
        + "f() { echo before; false; echo AFTER-FAILURE; }\n"
        + "g() { if true; then f; fi; }\n"
        + 'step g; echo "rc=$STEP_RC"\n'
        + 'step true; echo "rc=$STEP_RC"\n'
    )
    out = subprocess.run(
        ["bash", str(script)], capture_output=True, text=True, check=True
    )
    assert out.stdout.split() == ["before", "rc=1", "rc=0"], out.stdout


# ── Re-review: HTTPS health, repeated failures, minors ──────────────────


def test_runtime_serving_https_wrongly_is_rolled_back(live):
    """Re-review N1: the plain-HTTP redirect still answers, HTTPS serves 500."""
    w = live
    new = w.caddy_image(101, 2, runtime="r2")
    w.prod(caddy=new)
    w.flag("serve_500")
    assert w.run() == 1
    assert w.images()["CADDY_IMAGE"] == f"{CADDY}@{d(100)}"
    assert (w.opt / "held-runtimes").read_text().split() == ["r2"]
    assert f"RMI {CADDY}@{d(100)}" not in w.calls  # PREV never deleted


def test_runtime_without_https_answer_is_rolled_back_when_https_worked(live):
    w = live
    new = w.caddy_image(101, 2, runtime="r2")
    w.flag("no_tls", new)  # only the new runtime loses HTTPS
    w.prod(caddy=new)
    assert w.run() == 1
    assert w.images()["CADDY_IMAGE"] == f"{CADDY}@{d(100)}"


def test_runtime_without_https_answer_is_fine_when_there_was_none_before(live):
    """No certificate yet (both before and after): not the runtime's fault."""
    w = live
    old, new = f"{CADDY}@{d(100)}", w.caddy_image(101, 2, runtime="r2")
    w.flag("no_tls", old)
    w.flag("no_tls", new)
    w.prod(caddy=new)
    assert w.run() == 0, w.output
    assert w.images()["CADDY_IMAGE"] == new
    assert "no HTTPS answer" in w.output


def test_compose_failing_twice_for_a_runtime_holds_the_digest(live):
    w = live
    w.env["RETRY_SECONDS"] = "0"
    new = w.caddy_image(101, 2, runtime="r2")
    w.flag("noop_up", "caddy")
    w.prod(caddy=new)
    assert w.run() == 1
    assert new not in w.held()
    assert w.run() == 1
    assert new in w.held()
    assert w.run() == 0 and w.count("RECREATE") == 0  # no more flipping


def test_compose_failing_twice_for_the_app_holds_the_digest(live):
    w = live
    w.env["RETRY_SECONDS"] = "0"
    new = w.app_image(2, 2)
    w.flag("fail_up", "app")
    w.prod(app=new)
    assert w.run() == 1 and new not in w.held()
    assert w.run() == 1 and new in w.held()


def test_edge_still_deploys_while_the_app_waits_to_retry(live):
    w = live
    w.flag("fail_pull")
    w.prod(app=w.app_image(2, 2))
    assert w.run() == 1  # the app pull fails (and the edge waits this run)
    w.unflag("fail_pull")
    new = w.caddy_image(101, 2)
    w.prod(caddy=new)
    assert w.run() == 0, w.output  # app waits RETRY_SECONDS; edge goes on
    assert w.images()["CADDY_CONTENT_IMAGE"] == new
    assert w.images()["APP_IMAGE"] == f"{APP}@{d(1)}"


def test_refused_images_are_removed(live):
    w = live
    w.prod(app=w.app_image(3, 3), caddy=w.caddy_image(102, 3))
    assert w.run() == 0
    old_app, old_caddy = w.app_image(2, 2), w.caddy_image(101, 2)
    w.prod(app=old_app, caddy=old_caddy)
    assert w.run() == 0
    assert f"RMI {old_app}" in w.calls and f"RMI {old_caddy}" in w.calls
    nolabel = w.app_image(4, 4)
    (w.sim / "images" / d(4)[7:] / "labels").write_text("")
    w.prod(app=nolabel)
    w.run()
    assert f"RMI {nolabel}" in w.calls


def test_unknown_live_build_retries_instead_of_borrowing_another_label(live):
    """Re-review minor: no BUILD file and the content image's label not
    readable → retry, never the runtime image's label."""
    w = live
    w.prod(caddy=w.caddy_image(101, 2))
    assert w.run() == 0
    (w.edge / "current" / "BUILD").write_text("")
    (w.sim / "images" / d(101)[7:] / "labels").write_text(
        "io.voyager.caddy-runtime=r1\n"
    )
    new = w.caddy_image(102, 3)
    w.prod(caddy=new)
    assert w.run() == 1
    assert "cannot tell which build the live release is" in w.output
    assert w.images()["CADDY_CONTENT_IMAGE"] == f"{CADDY}@{d(101)}"
    assert new not in w.held()


def test_converge_after_docker_stop(live):
    w = live
    assert w.run() == 0
    w.flag("stopped", "caddy")
    w.run()
    assert any(c.startswith("compose up") for c in w.calls)


def test_one_dropped_baseline_probe_does_not_loosen_the_https_check(live):
    """Final review: the 'no HTTPS before the change' baseline is probed
    twice; one slow/dropped probe must not let a runtime without HTTPS pass."""
    w = live
    new = w.caddy_image(101, 2, runtime="r2")
    w.flag("no_tls", new)
    (w.sim / "tls_flaky").write_text("1")  # the first baseline probe drops
    w.prod(caddy=new)
    assert w.run() == 1
    assert w.images()["CADDY_IMAGE"] == f"{CADDY}@{d(100)}"
    assert (w.opt / "held-runtimes").read_text().split() == ["r2"]


def test_two_dropped_baseline_probes_mean_no_https_before(live):
    w = live
    new = w.caddy_image(101, 2, runtime="r2")
    w.flag("no_tls", new)
    (w.sim / "tls_flaky").write_text("2")  # HTTPS really gave no answer before
    w.prod(caddy=new)
    assert w.run() == 0, w.output
    assert w.images()["CADDY_IMAGE"] == new
