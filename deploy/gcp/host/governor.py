#!/usr/bin/env python3
"""Voyager egress governor: keeps the VM inside the free 200 GiB/month of
Standard-tier egress, on the box, without waiting for billing data.

Layers (design §2.2 + §13 item 9):
  always    per destination IP: ≈ 4 Mbit/s (hashlimit) and ≈ 3 GiB/day
            (ipset byte counter, 24 h element timeout), plus a tc shaper at
            50 Mbit/s on the NIC;
  each day  a share of what is left of the free 200 GiB (day_allowance): when
            it is used up, 80/443 close until 00:00 America/Los_Angeles. The
            shares never add up to more than 200 GiB, so heavy traffic costs
            the rest of one day, not the rest of the month, and no money;
  5 GiB     in one day: email, long before that day's share is used;
  150 GiB   email warning, shaper down to 20 Mbit/s;
  200 GiB   close 80/443 until the billing month resets or an operator
            reopens (``reopen``). Only traffic that closing doesn't stop
            (image pulls, backups) or ``seed`` gets there.

VOYAGER-GUARD also keeps the containers away from private addresses (other
machines on the VPC), except the crawler API that app.env names.

Rules live in Docker's DOCKER-USER chain (which the governor owns) and are
replaced in one iptables-restore transaction, validated first, so a bad rule
can never leave the box without rules: published ports are DNAT'd and go
through FORWARD, so an INPUT rule would never see them. Docker rewrites its
own chains when it starts, so ``apply`` runs after every docker start
(voyager-governor-rules.service) and on every tick.

The month-to-date counter adds per-minute deltas of the NIC's tx_bytes (a
superset of billable egress: Google API and same-region traffic are free
but counted, so it errs towards closing early). It is reboot-safe: a new
boot id or a counter that went backwards counts the new raw value as the
delta. State is persisted atomically every tick.

Every tick also guards net.ipv4.ip_forward, which Docker needs for its
published ports and the containers' own traffic: when something reset it to
0 (incident 2026-11-06: a full sysctl reload re-applied the GCE image's
60-gce-network-security.conf), the tick sets it back to 1, logs loudly and
emails, so an outage lasts at most a minute. The guard runs first, with
its own state file (ip_forward.json next to state.json), so a corrupt
egress state never disables it. ``apply`` also keeps FORWARD's policy at
DROP (Docker sets that only when it enables forwarding itself).

Usage: governor.py tick | apply | status | reopen [--extra-gib N]
                   | seed --gib N | close | mail --subject S --body B
Config: /etc/voyager/governor.env (KEY=VALUE, optional).

The pure functions (month_key, apply_tick, decide, render_restore, ...) are
unit-tested in deploy/gcp/tests/test_governor.py.
"""

from __future__ import annotations

import argparse
import calendar
import hashlib
import ipaddress
import json
import logging
import os
import re
import smtplib
import subprocess  # nosec B404 — fixed argv lists, no shell
import sys
import tempfile
import time
import urllib.request
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

GiB = 1024**3
BILLING_TZ = ZoneInfo("America/Los_Angeles")
CHAIN_EGRESS = "VOYAGER-EGRESS"
CHAIN_CLOSE = "VOYAGER-CLOSE"
CHAIN_GUARD = "VOYAGER-GUARD"
METADATA_IP = "169.254.169.254"
# Other machines on the VPC, and whatever else is not the public internet
PRIVATE_NETS = (
    "10.0.0.0/8",
    "100.64.0.0/10",
    "169.254.0.0/16",
    "172.16.0.0/12",
    "192.168.0.0/16",
)
CONFIG_FILE = Path("/etc/voyager/governor.env")
APP_ENV = Path("/opt/voyager/app.env")
IP_FORWARD = Path("/proc/sys/net/ipv4/ip_forward")
IP_FORWARD_ALERT_EVERY = 24 * 3600  # seconds between ip_forward emails
METADATA = "http://metadata.google.internal/computeMetadata/v1"

log = logging.getLogger("voyager-governor")


class StateError(RuntimeError):
    pass


def read_env(path: Path) -> dict[str, str]:
    env = {}
    if path.is_file():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip("\"'")
    return env


def crawler_address(app_env: dict[str, str]) -> tuple[str, int] | None:
    """The crawler API the app is set up to read (a private IPv4 address)."""
    if app_env.get("CRAWLER_ENABLED", "").lower() not in ("1", "true", "yes", "on"):
        return None
    with suppress(ValueError):
        url = urlsplit(app_env.get("CRAWLER_API_URL", ""))
        ip = ipaddress.IPv4Address(url.hostname or "")
        if any(ip in ipaddress.ip_network(net) for net in PRIVATE_NETS):
            return str(ip), url.port or (80 if url.scheme == "http" else 443)
    return None


@dataclass
class Config:
    warn_bytes: int = 150 * GiB
    close_bytes: int = 200 * GiB
    day_divisor: int = 10  # a day may use a tenth of what is left
    day_alert_bytes: int = 5 * GiB
    per_ip_daily_bytes: int = 3 * GiB
    per_ip_rate: str = "500kb/s"  # bytes: ≈ 4 Mbit/s
    per_ip_burst: str = "2mb"
    base_mbit: int = 50
    warn_mbit: int = 20
    iface: str = "ens4"
    bridge: str = "br-voyager"
    ports: str = "80,443"
    ipset: str = "voyager_perip"
    subnet: str = "172.30.0.0/24"  # compose network
    app_ip: str = "172.30.0.10"  # the only container allowed to reach metadata
    crawler: tuple[str, int] | None = None  # the one private address allowed
    state_path: Path = Path("/var/lib/voyager/governor/state.json")
    smtp: dict = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path = CONFIG_FILE, app_env: Path = APP_ENV) -> Config:
        env = read_env(path)
        cfg = cls(crawler=crawler_address(read_env(app_env)))
        if "GOVERNOR_WARN_GIB" in env:
            cfg.warn_bytes = int(float(env["GOVERNOR_WARN_GIB"]) * GiB)
        if "GOVERNOR_CLOSE_GIB" in env:
            cfg.close_bytes = int(float(env["GOVERNOR_CLOSE_GIB"]) * GiB)
        if "GOVERNOR_DAY_ALERT_GIB" in env:
            cfg.day_alert_bytes = int(float(env["GOVERNOR_DAY_ALERT_GIB"]) * GiB)
        if "GOVERNOR_IFACE" in env:
            cfg.iface = env["GOVERNOR_IFACE"]
        else:
            cfg.iface = default_iface() or cfg.iface
        if "GOVERNOR_STATE" in env:
            cfg.state_path = Path(env["GOVERNOR_STATE"])
        cfg.smtp = {k: v for k, v in env.items() if k.startswith(("SMTP_", "ALERT_"))}
        return cfg


# ── Pure logic ─────────────────────────────────────────────────────────────


def month_key(now: float) -> str:
    """Google's billing month: calendar month in US Pacific time."""
    return datetime.fromtimestamp(now, BILLING_TZ).strftime("%Y-%m")


def day_key(now: float) -> str:
    return datetime.fromtimestamp(now, BILLING_TZ).strftime("%Y-%m-%d")


def days_left(day: str) -> int:
    """Days left in the billing month, the given one included."""
    year, month, date = map(int, day.split("-"))
    return calendar.monthrange(year, month)[1] - date + 1


def new_state(month: str, raw: int, boot_id: str) -> dict:
    return {
        "month": month,
        "total": 0,
        "last_raw": raw,
        "boot_id": boot_id,
        "warned": False,
        "closed": False,
        "close_at": None,
        "day": None,
        "day_total": 0,
        "day_limit": None,  # set by ``reopen``; otherwise day_allowance
        "day_alerted": False,
        "applied_rate": None,
        "applied_tier": None,
        "updated": None,
    }


def apply_tick(state: dict, raw: int, boot_id: str, now: float) -> dict:
    s = dict(state)
    if boot_id != s.get("boot_id") or raw < s.get("last_raw", 0):
        delta = raw  # counter restarted (reboot, driver reset)
    else:
        delta = raw - s["last_raw"]
    month = month_key(now)
    if month != s["month"]:
        s.update(month=month, total=0, warned=False, closed=False, close_at=None)
    day = day_key(now)
    if day != s.get("day"):  # also a state file from before the daily limit
        s.update(day=day, day_total=0, day_limit=None, day_alerted=False, closed=False)
    s["total"] += delta
    s["day_total"] += delta
    s["last_raw"] = raw
    s["boot_id"] = boot_id
    s["updated"] = now
    return s


def day_allowance(state: dict, cfg: Config) -> int | None:
    """What the web server may send today: a tenth of what was left of the
    month this morning, or an even share once ten days or fewer are left.
    However much is used, every day of the month keeps a share."""
    if not state.get("day"):
        return None
    if state.get("day_limit") is not None:
        return state["day_limit"]
    close_at = state.get("close_at") or cfg.close_bytes
    left = max(0, close_at - (state["total"] - state["day_total"]))
    return left // min(cfg.day_divisor, days_left(state["day"]))


@dataclass
class Decision:
    tier: str  # open | warn | closed
    rate_mbit: int
    notify: str | None  # None | "unusual" | "warn" | "close_day" | "close"


def decide(state: dict, cfg: Config) -> Decision:
    total = state["total"]
    if total >= (state.get("close_at") or cfg.close_bytes):
        kind = "close"
    elif (limit := day_allowance(state, cfg)) is not None and (
        state["day_total"] >= limit
    ):
        kind = "close_day"
    else:
        kind = None
    if kind:
        return Decision("closed", cfg.warn_mbit, None if state["closed"] else kind)
    unusual = None
    if state.get("day_total", 0) >= cfg.day_alert_bytes and not state["day_alerted"]:
        unusual = "unusual"
    if total >= cfg.warn_bytes:
        notify = unusual if state["warned"] else "warn"
        return Decision("warn", cfg.warn_mbit, notify)
    return Decision("open", cfg.base_mbit, unusual)


def record(state: dict, d: Decision) -> dict:
    s = dict(state)
    if d.notify in ("warn", "close"):
        s["warned"] = True
    if d.notify == "unusual" or d.tier == "closed":
        s["day_alerted"] = True
    s["closed"] = d.tier == "closed"
    return s


def reopen(state: dict, extra_bytes: int, close_bytes: int = 200 * GiB) -> dict:
    """The operator lets ``extra_bytes`` more through today. Past the free
    200 GiB that costs ≈ $0.085/GiB."""
    s = dict(state)
    s["close_at"] = max(close_bytes, s["total"] + extra_bytes)
    s["day_limit"] = s.get("day_total", 0) + extra_bytes
    s["closed"] = False
    return s


def seed(state: dict, at_least: int) -> dict:
    """After a disk restore: take the larger of our total and Monitoring's
    month-to-date sent bytes (or a safe guess such as 150 GiB)."""
    s = dict(state)
    s["total"] = max(s["total"], at_least)
    return s


def _ipt(*args: str) -> list[str]:
    return ["iptables", "-w", "5", *args]


class RulesError(RuntimeError):
    """The new ruleset was rejected; the previous rules are still in force."""


def rule_lines(cfg: Config, tier: str) -> list[str]:
    """The governor's rules in iptables-restore syntax (filter table)."""
    ports = cfg.ports
    lines = [
        # Only the app may reach the metadata server (ADC for Gemini, Secret
        # Manager, GCS, FCM); a compromised Caddy gets no VM tokens.
        # (iptables allows one -s per rule: RETURN the app, then DROP the rest.)
        f"-A {CHAIN_GUARD} -s {cfg.app_ip}/32 -d {METADATA_IP}/32 -j RETURN",
        f"-A {CHAIN_GUARD} -i {cfg.bridge} -s {cfg.subnet} -d {METADATA_IP}/32 -j DROP",
        *private_rules(cfg),
        # Per destination IP (the client our web server is sending to):
        # remember it for 24 h (first packet starts the day), count its bytes
        # exactly once (the counting rule), drop above the daily quota (the
        # check never updates counters), and above ≈ 4 Mbit/s
        f"-A {CHAIN_EGRESS} -j SET --add-set {cfg.ipset} dst",
        f"-A {CHAIN_EGRESS} -m set --match-set {cfg.ipset} dst",
        (
            f"-A {CHAIN_EGRESS} -m set --match-set {cfg.ipset} dst ! --update-counters"
            f" --bytes-gt {cfg.per_ip_daily_bytes} -j DROP"
        ),
        (
            f"-A {CHAIN_EGRESS} -m hashlimit --hashlimit-mode dstip"
            f" --hashlimit-name voyager_rate --hashlimit-above {cfg.per_ip_rate}"
            f" --hashlimit-burst {cfg.per_ip_burst} --hashlimit-htable-expire 120000"
            f" --hashlimit-htable-max 65536 -j DROP"
        ),
        f"-A {CHAIN_EGRESS} -j RETURN",
    ]
    lines += close_rules(cfg, closed=tier == "closed")
    # DOCKER-USER is the governor's: Docker never puts its own rules there
    lines += [
        f"-A DOCKER-USER -j {CHAIN_GUARD}",
        f"-A DOCKER-USER -j {CHAIN_CLOSE}",
        # Egress: Caddy's replies leaving the bridge for the internet
        (
            f"-A DOCKER-USER -i {cfg.bridge} -o {cfg.iface} -p tcp -m multiport"
            f" --sports {ports} -j {CHAIN_EGRESS}"
        ),
        "-A DOCKER-USER -j RETURN",
    ]
    return lines


def private_rules(cfg: Config) -> list[str]:
    """The containers open connections to the internet, not to other machines
    on the VPC. Replies are untouched, and so is the containers' own network
    (it doesn't leave through ``iface``)."""
    out = f"-A {CHAIN_GUARD} -i {cfg.bridge} -o {cfg.iface}"
    allow = []
    if cfg.crawler:
        ip, port = cfg.crawler
        allow = [
            f"-A {CHAIN_GUARD} -s {cfg.app_ip}/32 -d {ip}/32 -p tcp"
            f" --dport {port} -j RETURN"
        ]
    return allow + [
        f"{out} -d {net} -m conntrack ! --ctstate ESTABLISHED,RELATED -j DROP"
        for net in PRIVATE_NETS
    ]


def rules_id(cfg: Config, tier: str) -> str:
    return hashlib.sha256(render_restore(cfg, tier).encode()).hexdigest()[:16]


def render_restore(cfg: Config, tier: str) -> str:
    """One iptables-restore transaction (``--noflush``: other chains and
    tables are untouched; the chains declared here are flushed and refilled
    in the same commit, so traffic never sees a half-built ruleset)."""
    chains = ["DOCKER-USER", CHAIN_GUARD, CHAIN_CLOSE, CHAIN_EGRESS]
    return (
        "*filter\n"
        + "".join(f":{c} - [0:0]\n" for c in chains)
        + "".join(line + "\n" for line in rule_lines(cfg, tier))
        + "COMMIT\n"
    )


def ipset_command(cfg: Config) -> list[str]:
    return ["ipset", "create", cfg.ipset, "hash:ip", "timeout", "86400",
            "counters", "-exist"]  # fmt: skip


def jump_specs(cfg: Config) -> list[list[str]]:
    return [
        ["-j", CHAIN_GUARD],
        ["-j", CHAIN_CLOSE],
        ["-i", cfg.bridge, "-o", cfg.iface, "-p", "tcp", "-m", "multiport",
         "--sports", cfg.ports, "-j", CHAIN_EGRESS],
    ]  # fmt: skip


def close_rules(cfg: Config, closed: bool) -> list[str]:
    if not closed:
        return []
    return [
        (
            f"-A {CHAIN_CLOSE} -i {cfg.iface} -o {cfg.bridge} -p tcp -m multiport"
            f" --dports {cfg.ports} -j DROP"
        ),
        (
            f"-A {CHAIN_CLOSE} -i {cfg.bridge} -o {cfg.iface} -p tcp -m multiport"
            f" --sports {cfg.ports} -j DROP"
        ),
    ]


def tc_command(cfg: Config, rate_mbit: int) -> list[str]:
    return ["tc", "qdisc", "replace", "dev", cfg.iface, "root", "tbf",
            "rate", f"{rate_mbit}mbit", "burst", "256kb", "latency", "400ms"]  # fmt: skip


_IPSET_ADD = re.compile(r"^add \S+ (\S+) .*\bbytes (\d+)")


def top_talkers(ipset_save: str, n: int = 10) -> list[tuple[str, int]]:
    rows = []
    for line in ipset_save.splitlines():
        m = _IPSET_ADD.match(line.strip())
        if m:
            rows.append((m.group(1), int(m.group(2))))
    return sorted(rows, key=lambda r: -r[1])[:n]


def status_json(state: dict, cfg: Config) -> str:
    d = decide(state, cfg)
    today = day_allowance(state, cfg)
    return json.dumps(
        {
            "month": state["month"],
            "tier": d.tier,
            "total_gib": round(state["total"] / GiB, 3),
            "warn_gib": cfg.warn_bytes / GiB,
            "close_gib": (state.get("close_at") or cfg.close_bytes) / GiB,
            "today_gib": round(state.get("day_total", 0) / GiB, 3),
            "today_limit_gib": None if today is None else round(today / GiB, 3),
            "rate_mbit": d.rate_mbit,
        }
    )


# ── Persistence ────────────────────────────────────────────────────────────


def load_state(path: Path) -> dict | None:
    try:
        text = path.read_text()
    except FileNotFoundError:
        return None
    try:
        return json.loads(text)
    except ValueError as exc:
        # Never reset silently: a lost counter could hide 200 GiB
        raise StateError(f"{path}: corrupt state ({exc}); fix or seed it") from exc


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".state-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(state, f, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    dfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


# ── Side effects (host only) ───────────────────────────────────────────────


def run(
    cmd: list[str], check: bool = True, input: str | None = None
) -> subprocess.CompletedProcess:
    return subprocess.run(  # nosec B603
        cmd, check=check, capture_output=True, text=True, input=input
    )


def default_iface() -> str | None:
    try:
        out = run(["ip", "-o", "route", "show", "default"], check=False).stdout
    except FileNotFoundError:
        return None
    m = re.search(r"\bdev (\S+)", out)
    return m.group(1) if m else None


def read_raw(cfg: Config) -> int:
    return int(Path(f"/sys/class/net/{cfg.iface}/statistics/tx_bytes").read_text())


def read_boot_id() -> str:
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def wait_for_docker_user(timeout: float = 60) -> None:
    deadline = time.time() + timeout
    while run(_ipt("-L", "DOCKER-USER", "-n"), check=False).returncode != 0:
        if time.time() > deadline:
            raise RuntimeError("DOCKER-USER chain missing: is docker running?")
        time.sleep(2)


def apply_rules(cfg: Config, tier: str) -> None:
    """Replace the governor's rules atomically. The ruleset is checked with
    ``iptables-restore --test`` and then committed in one transaction; on
    any error RulesError is raised and the previous rules stay in force.
    Then FORWARD's policy is made DROP (ensure_forward_drop)."""
    wait_for_docker_user()
    r = run(ipset_command(cfg), check=False)
    if r.returncode:
        raise RulesError(f"ipset create failed: {r.stderr.strip()}")
    text = render_restore(cfg, tier)
    for extra in (["--test"], []):
        r = run(["iptables-restore", "-w", "5", "--noflush", *extra], check=False,
                input=text)  # fmt: skip
        if r.returncode:
            step = "validation" if extra else "commit"
            raise RulesError(f"iptables-restore {step} failed: {r.stderr.strip()}")
    ensure_forward_drop()


def forward_policy_is_drop() -> bool:
    out = run(_ipt("-S", "FORWARD"), check=False).stdout
    return out.splitlines()[:1] == ["-P FORWARD DROP"]


def ensure_forward_drop() -> None:
    """FORWARD's policy must be DROP. Docker sets it only when *it* turns
    ip_forward on; with 99-voyager-docker.conf forwarding is already on at
    boot, so Docker leaves ACCEPT. Docker's own FORWARD rules accept its
    traffic. Only the built-in chain's policy is set; Docker's chains are
    never touched. Idempotent: no change when it is DROP already."""
    if forward_policy_is_drop():
        return
    r = run(_ipt("-P", "FORWARD", "DROP"), check=False)
    if r.returncode:
        raise RulesError(f"iptables -P FORWARD DROP failed: {r.stderr.strip()}")
    log.warning("FORWARD policy was not DROP: set it to DROP")


def rules_in_place(cfg: Config) -> bool:
    """Every jump into our chains is present in DOCKER-USER (Docker may have
    rebuilt its chains), and FORWARD's policy is DROP."""
    return forward_policy_is_drop() and all(
        run(_ipt("-C", "DOCKER-USER", *spec), check=False).returncode == 0
        for spec in jump_specs(cfg)
    )


def apply_rate(cfg: Config, state: dict, rate: int) -> dict:
    if state.get("applied_rate") != rate:
        run(tc_command(cfg, rate))
        state = dict(state, applied_rate=rate)
    return state


def _metadata(path: str) -> str:
    req = urllib.request.Request(
        f"{METADATA}/{path}", headers={"Metadata-Flavor": "Google"}
    )
    with urllib.request.urlopen(req, timeout=5) as r:  # nosec B310 — fixed URL
        return r.read().decode()


def _secret(name: str) -> str:
    import base64

    token = json.loads(_metadata("instance/service-accounts/default/token"))
    project = _metadata("project/project-id")
    url = (
        f"https://secretmanager.googleapis.com/v1/projects/{project}/secrets/"
        f"{name}/versions/latest:access"
    )
    req = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {token['access_token']}"}
    )
    with urllib.request.urlopen(req, timeout=10) as r:  # nosec B310 — fixed host
        return base64.b64decode(json.load(r)["payload"]["data"]).decode().rstrip("\r\n")


def send_email(cfg: Config, subject: str, body: str) -> bool:
    """SMTP submission on 587 (port 25 is blocked on GCE). Best effort."""
    smtp = cfg.smtp
    if not smtp.get("SMTP_HOST") or not smtp.get("ALERT_TO"):
        log.warning("No SMTP_HOST/ALERT_TO in %s: email skipped", CONFIG_FILE)
        return False
    try:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = smtp.get("SMTP_FROM") or smtp.get("SMTP_USERNAME", "")
        msg["To"] = smtp["ALERT_TO"]
        msg.set_content(body)
        with smtplib.SMTP(smtp["SMTP_HOST"], int(smtp.get("SMTP_PORT", "587")),
                          timeout=20) as s:  # fmt: skip
            s.starttls()
            if smtp.get("SMTP_USERNAME"):
                password = _secret(smtp.get("SMTP_PASSWORD_SECRET", "smtp-password"))
                s.login(smtp["SMTP_USERNAME"], password)
            s.send_message(msg)
        return True
    except Exception as exc:  # noqa: BLE001
        log.error("Email failed: %s: %s", type(exc).__name__, exc)
        return False


def _talkers_text(cfg: Config) -> str:
    out = run(["ipset", "save", cfg.ipset], check=False).stdout
    rows = top_talkers(out)
    return (
        "\n".join(f"  {ip:<40} {b / GiB:8.3f} GiB (24 h)" for ip, b in rows)
        or "  (none)"
    )


def notify(cfg: Config, state: dict, kind: str) -> None:
    talkers = _talkers_text(cfg)
    gib = state["total"] / GiB
    today = state.get("day_total", 0) / GiB
    limit = (day_allowance(state, cfg) or 0) / GiB
    used = f"Used today: {today:.1f} of {limit:.1f} GiB; this month: {gib:.1f} GiB. "
    let_more = (
        "To open now and let more through today: "
        "sudo /opt/voyager/governor.py reopen --extra-gib 20 "
        f"(above {cfg.close_bytes / GiB:.0f} GiB a month it costs $0.085/GiB).\n"
    )
    if kind == "unusual":
        subject = f"[voyager] unusual traffic: {today:.1f} GiB today"
        body = used + (
            "The site stays open. If today's share runs out, ports 80/443 close "
            "until 00:00 America/Los_Angeles.\n"
        )
    elif kind == "warn":
        subject = f"[voyager] egress warning: {gib:.1f} GiB this month"
        body = used + (
            f"The month's warning level is {cfg.warn_bytes / GiB:.0f} GiB. The "
            f"shaper is now at {cfg.warn_mbit} Mbit/s.\n"
        )
    elif kind == "close_day":
        subject = f"[voyager] ports 80/443 CLOSED until midnight: {today:.1f} GiB today"
        body = used + (
            "Today's share is used up, so the site is closed until 00:00 "
            "America/Los_Angeles and then opens by itself. " + let_more
        )
    else:
        subject = f"[voyager] ports 80/443 CLOSED at {gib:.1f} GiB"
        body = used + (
            "The month's free traffic is used up, so the site is closed until "
            "00:00 America/Los_Angeles on the 1st. " + let_more
        )
    body += f"\nTop destination IPs:\n{talkers}\n"
    log.warning("%s\n%s", subject, body)
    send_email(cfg, subject, body)


def _state_for_now(cfg: Config) -> dict:
    state = load_state(cfg.state_path)
    if state is None:
        state = new_state(month_key(time.time()), read_raw(cfg), read_boot_id())
    return state


def ip_forward_guard(
    cfg: Config, guard: dict, now: float, path: Path | None = None
) -> dict:
    """Keep net.ipv4.ip_forward at 1. Docker sets it only when dockerd
    starts; anything that reloads sysctl later (``sysctl --system``,
    systemd-sysctl) re-applies the GCE image's ip_forward=0, and every
    container loses its routing (no metadata server, no inbound DNAT).

    ``guard`` is the guard's own small state (not the egress state). On 0:
    write 1 and log an error.
      - restored: email, at most once per IP_FORWARD_ALERT_EVERY (a
        flapping value must not email every minute);
      - could NOT be restored: always email on the first failure (never held
        back by an earlier "restored" email), repeats at most once per
        IP_FORWARD_ALERT_EVERY, and one more email once it is 1 again."""
    path = path or IP_FORWARD
    try:
        value = path.read_text().strip()
    except OSError as exc:
        log.error("Cannot read %s: %s", path, exc)
        return guard
    if value == "1":
        if guard.get("error"):
            log.warning("net.ipv4.ip_forward is 1 again")
            send_email(cfg, "[voyager] net.ipv4.ip_forward is 1 again", "Recovered.\n")
        return dict(guard, error=None)
    try:
        path.write_text("1\n")
        healed = path.read_text().strip() == "1"
        error = None if healed else f"still {path.read_text().strip()} after writing 1"
    except OSError as exc:
        healed, error = False, f"{type(exc).__name__}: {exc}"
    check = "Check: cat /proc/sys/net/ipv4/ip_forward (must be 1); ls /etc/sysctl.d/\n"
    if healed:
        log.error(
            "net.ipv4.ip_forward was %s: set it back to 1. Containers had no "
            "routing (metadata server, Secret Manager, inbound 80/443) until now",
            value,
        )
        last = guard.get("restored_alerted_at")
        if last is None or now - last >= IP_FORWARD_ALERT_EVERY:
            send_email(
                cfg,
                "[voyager] net.ipv4.ip_forward was reset to 0; restored to 1",
                f"The governor found net.ipv4.ip_forward={value} and set it back "
                "to 1. Until then the containers had no routing: the app could "
                "not reach the metadata server or Secret Manager, and inbound "
                "80/443 (DNAT) was dead. Something reloaded sysctl (e.g. "
                "`sysctl --system`) and re-applied the GCE image's "
                "60-gce-network-security.conf; /etc/sysctl.d/"
                "99-voyager-docker.conf should override it.\n\n" + check,
            )
            guard = dict(guard, restored_alerted_at=now)
        return dict(guard, error=None)
    log.critical(
        "net.ipv4.ip_forward is %s and could not be set to 1: %s", value, error
    )
    last = guard.get("failed_alerted_at")
    first = not guard.get("error")
    if first or last is None or now - last >= IP_FORWARD_ALERT_EVERY:
        send_email(
            cfg,
            "[voyager] net.ipv4.ip_forward is 0 and could NOT be restored",
            f"net.ipv4.ip_forward={value} and writing 1 failed ({error}). Every "
            "container is cut off. Fix by hand: sudo sysctl -w "
            "net.ipv4.ip_forward=1\n\n" + check,
        )
        guard = dict(guard, failed_alerted_at=now)
    return dict(guard, error=error)


def ip_forward_state_path(cfg: Config) -> Path:
    return cfg.state_path.with_name("ip_forward.json")


def run_ip_forward_guard(cfg: Config, now: float) -> None:
    """The guard with its own state file, independent of the egress state: a
    corrupt or unreadable state.json must never disable it. Its own state is
    only alert bookkeeping, so a corrupt copy is replaced, not fatal."""
    path = ip_forward_state_path(cfg)
    try:
        guard = load_state(path) or {}
    except (StateError, OSError) as exc:
        log.error("ip_forward guard state unreadable, starting fresh: %s", exc)
        guard = {}
    guard = ip_forward_guard(cfg, guard, now)
    try:
        save_state(path, guard)
    except OSError as exc:
        log.error("Cannot save %s: %s", path, exc)


def cmd_tick(cfg: Config) -> None:
    # First, before (and independent of) the egress state: without
    # forwarding the site is down, and nothing below may stop the heal
    try:
        run_ip_forward_guard(cfg, time.time())
    except Exception:
        log.exception("ip_forward guard failed")
    state = apply_tick(_state_for_now(cfg), read_raw(cfg), read_boot_id(), time.time())
    save_state(cfg.state_path, state)  # counted bytes survive any failure below
    d = decide(state, cfg)
    failure = None
    # Rebuild only when the rules differ (tier, crawler address, a new version
    # of this file) or Docker dropped our jumps: a flush
    # would reset every client's rate bucket (hashlimit) each minute
    rules = rules_id(cfg, d.tier)
    if state.get("applied_rules") != rules or not rules_in_place(cfg):
        try:
            apply_rules(cfg, d.tier)
            state = dict(state, applied_tier=d.tier, applied_rules=rules)
        except RulesError as exc:
            # Old rules stay in force (atomic restore); shaping and the
            # threshold emails below still run, then the unit fails loudly
            failure = str(exc)
            log.error("Governor rules not applied: %s", failure)
    state = rules_alert(cfg, state, failure)
    state = apply_rate(cfg, state, d.rate_mbit)
    if d.notify:
        notify(cfg, state, d.notify)
    state = record(state, d)
    save_state(cfg.state_path, state)
    print(status_json(state, cfg))
    if failure:
        raise RulesError(failure)


def rules_alert(cfg: Config, state: dict, failure: str | None) -> dict:
    """Email once when the rules start failing, and once when they recover."""
    before = state.get("rules_error")
    if failure and not before:
        send_email(
            cfg,
            "[voyager] egress governor rules FAILED to apply",
            f"The new ruleset was rejected; the previous rules are still in "
            f"force (tier {state.get('applied_tier')}).\n\n{failure}\n\n"
            "Check: journalctl -u voyager-governor; sudo iptables -S DOCKER-USER\n",
        )
    elif before and not failure:
        send_email(cfg, "[voyager] egress governor rules applied again", "Recovered.\n")
    return dict(state, rules_error=failure)


def cmd_apply(cfg: Config) -> None:
    state = _state_for_now(cfg)
    d = decide(state, cfg)
    try:
        apply_rules(cfg, d.tier)
    except RulesError as exc:
        save_state(cfg.state_path, rules_alert(cfg, state, str(exc)))
        raise
    rules = rules_id(cfg, d.tier)
    state = dict(state, applied_rate=None, applied_tier=d.tier, applied_rules=rules)
    state = apply_rate(cfg, state, d.rate_mbit)
    save_state(cfg.state_path, state)
    print(status_json(state, cfg))


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("tick")
    sub.add_parser("apply")
    sub.add_parser("status")
    sub.add_parser("close")
    r = sub.add_parser("reopen")
    r.add_argument("--extra-gib", type=float, default=20)
    s = sub.add_parser("seed")
    s.add_argument("--gib", type=float, required=True)
    m = sub.add_parser("mail", help="send an operator email (used by deploy.sh)")
    m.add_argument("--subject", required=True)
    m.add_argument("--body", required=True)
    args = p.parse_args(argv)
    cfg = Config.load()
    if args.cmd == "mail":
        return 0 if send_email(cfg, args.subject, args.body) else 1
    if args.cmd == "tick":
        cmd_tick(cfg)
    elif args.cmd == "apply":
        cmd_apply(cfg)
    elif args.cmd == "status":
        print(status_json(_state_for_now(cfg), cfg))
    elif args.cmd in ("reopen", "seed", "close"):
        state = _state_for_now(cfg)
        if args.cmd == "reopen":
            state = reopen(state, int(args.extra_gib * GiB), cfg.close_bytes)
        elif args.cmd == "seed":
            state = seed(state, int(args.gib * GiB))
        else:
            state = dict(state, close_at=state["total"])
        save_state(cfg.state_path, state)
        cmd_apply(cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
