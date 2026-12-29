"""Egress governor: pure counter, month and threshold logic (no root, no
network, no iptables). Run: python3 -m pytest deploy/gcp/tests -q"""

import importlib.util
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[1] / "host" / "governor.py"
_spec = importlib.util.spec_from_file_location("governor", _PATH)
gov = importlib.util.module_from_spec(_spec)
sys.modules["governor"] = gov
_spec.loader.exec_module(gov)

GiB = 1024**3
CFG = gov.Config()


def ts(y, mo, d, h=0, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=UTC).timestamp()


# ── Month boundary: Google's billing month, US Pacific ──────────────────────


def test_month_key_follows_los_angeles_not_utc():
    # 2026-12-01 07:59 UTC is still 23:59 on Nov 30 in Los Angeles (PST, -8)
    assert gov.month_key(ts(2026, 12, 1, 7, 59)) == "2026-11"
    assert gov.month_key(ts(2026, 12, 1, 8, 0)) == "2026-12"


def test_month_key_handles_daylight_saving():
    # 2026-07-01 06:59 UTC = 23:59 PDT (-7) on Jun 30
    assert gov.month_key(ts(2026, 7, 1, 6, 59)) == "2026-06"
    assert gov.month_key(ts(2026, 7, 1, 7, 0)) == "2026-07"


# ── Counter deltas: reboot-safe ──────────────────────────────────────────────


def fresh(now=None):
    return gov.new_state(gov.month_key(now or ts(2026, 11, 10)), raw=0, boot_id="b1")


def test_first_tick_after_install_counts_nothing_before_it():
    s = gov.new_state("2026-11", raw=5 * GiB, boot_id="b1")
    s = gov.apply_tick(s, raw=5 * GiB + 100, boot_id="b1", now=ts(2026, 11, 10))
    assert s["total"] == 100


def test_normal_delta_accumulates():
    s = fresh()
    for raw in (1000, 5000, 9000):
        s = gov.apply_tick(s, raw=raw, boot_id="b1", now=ts(2026, 11, 10))
    assert s["total"] == 9000
    assert s["last_raw"] == 9000


def test_reboot_counter_reset_counts_the_new_value():
    s = fresh()
    s = gov.apply_tick(s, raw=10_000, boot_id="b1", now=ts(2026, 11, 10))
    # After a reboot the NIC counter restarts from 0; 300 bytes sent since
    s = gov.apply_tick(s, raw=300, boot_id="b2", now=ts(2026, 11, 10))
    assert s["total"] == 10_300
    assert s["boot_id"] == "b2"


def test_counter_going_backwards_on_same_boot_is_treated_as_a_reset():
    s = fresh()
    s = gov.apply_tick(s, raw=10_000, boot_id="b1", now=ts(2026, 11, 10))
    s = gov.apply_tick(s, raw=50, boot_id="b1", now=ts(2026, 11, 10))
    assert s["total"] == 10_050


def test_new_boot_with_a_higher_counter_still_counts_only_the_new_boot():
    s = fresh()
    s = gov.apply_tick(s, raw=100, boot_id="b1", now=ts(2026, 11, 10))
    s = gov.apply_tick(s, raw=5000, boot_id="b2", now=ts(2026, 11, 10))
    assert s["total"] == 5100


def test_month_rollover_resets_total_and_flags():
    s = fresh(ts(2026, 11, 30))
    s = gov.apply_tick(s, raw=199 * GiB, boot_id="b1", now=ts(2026, 11, 30))
    s.update(warned=True, closed=True, close_at=250 * GiB)
    s = gov.apply_tick(s, raw=199 * GiB + 500, boot_id="b1", now=ts(2026, 12, 1, 9))
    assert s["month"] == "2026-12"
    assert s["total"] == 500  # only bytes after the boundary tick
    assert (s["warned"], s["closed"], s["close_at"]) == (False, False, None)


# ── Thresholds ─────────────────────────────────────────────────────────────


def with_total(gib, **kw):
    s = fresh()
    s["total"] = int(gib * GiB)
    s.update(kw)
    return s


def test_below_warning_is_open_at_the_base_rate():
    d = gov.decide(with_total(10), CFG)
    assert d.tier == "open" and d.rate_mbit == 50
    assert not d.notify


def test_warning_at_150_gib_emails_once_and_slows_down():
    d = gov.decide(with_total(150), CFG)
    assert d.tier == "warn" and d.rate_mbit == 20
    assert d.notify == "warn"
    d2 = gov.decide(with_total(160, warned=True), CFG)
    assert d2.tier == "warn" and d2.notify is None


def test_close_at_200_gib():
    d = gov.decide(with_total(200, warned=True), CFG)
    assert d.tier == "closed" and d.notify == "close"
    assert gov.decide(with_total(201, warned=True, closed=True), CFG).notify is None


def test_close_also_warns_if_the_warning_was_skipped():
    d = gov.decide(with_total(205), CFG)
    assert d.tier == "closed" and d.notify == "close"


def test_reopen_raises_the_close_point_for_this_month_only():
    s = with_total(200, warned=True, closed=True)
    s = gov.reopen(s, extra_bytes=20 * GiB)
    assert s["close_at"] == 220 * GiB and s["closed"] is False
    assert gov.decide(s, CFG).tier == "warn"
    s["total"] = 220 * GiB
    assert gov.decide(s, CFG).tier == "closed"


def test_seed_never_lowers_the_total():
    s = with_total(40)
    assert gov.seed(s, 30 * GiB)["total"] == 40 * GiB
    assert gov.seed(s, 150 * GiB)["total"] == 150 * GiB


def test_single_ip_needs_over_60_days_to_reach_the_close():
    """§13.9: one IP at its 3 GiB/day quota cannot close the site in a month."""
    assert CFG.close_bytes / CFG.per_ip_daily_bytes > 60


# ── Daily share ────────────────────────────────────────────────────────────


def on_day(total, today, day="2026-11-10", **kw):
    s = fresh()
    s.update(day=day, total=int(total * GiB), day_total=int(today * GiB), **kw)
    return s


def test_a_day_may_use_a_tenth_of_what_is_left():
    assert gov.day_allowance(on_day(0, 0), CFG) == 20 * GiB
    # What was already used today doesn't shrink today's share
    assert gov.day_allowance(on_day(110, 10), CFG) == 10 * GiB


def test_the_last_days_share_the_rest_evenly():
    assert gov.day_allowance(on_day(100, 0, day="2026-11-26"), CFG) == 20 * GiB
    assert gov.day_allowance(on_day(100, 0, day="2026-11-30"), CFG) == 100 * GiB


def test_heavy_traffic_closes_only_until_midnight():
    s = on_day(20, 20)
    d = gov.decide(s, CFG)
    assert d.tier == "closed" and d.notify == "close_day"
    s = gov.record(s, d)
    assert gov.decide(s, CFG).notify is None  # one email
    # 23:59 in Los Angeles is still the same day; 00:00 opens the site again
    raw = s["last_raw"]
    s = gov.apply_tick(s, raw=raw, boot_id="b1", now=ts(2026, 11, 11, 7, 59))
    assert gov.decide(s, CFG).tier == "closed"
    s = gov.apply_tick(s, raw=raw, boot_id="b1", now=ts(2026, 11, 11, 8, 0))
    assert gov.decide(s, CFG).tier == "open"


@pytest.mark.parametrize("month, days", [(2, 28), (11, 30), (12, 31)])
def test_a_month_of_attacks_never_closes_the_month_or_costs_money(month, days):
    s = gov.new_state("x", raw=0, boot_id="b1")
    raw = 0
    for day in range(1, days + 1):
        noon = ts(2026, month, day, 20)
        s = gov.apply_tick(s, raw=raw, boot_id="b1", now=noon)
        share = gov.day_allowance(s, CFG)
        assert share > 2 * GiB, day  # every day the site is open for a while
        assert gov.decide(s, CFG).tier != "closed", day
        raw += share
        s = gov.apply_tick(s, raw=raw, boot_id="b1", now=noon)
        assert gov.decide(s, CFG).tier == "closed", day
    assert s["total"] <= CFG.close_bytes


def test_unusual_traffic_emails_once_a_day_long_before_the_share_is_used():
    s = on_day(5, 5)
    d = gov.decide(s, CFG)
    assert (d.tier, d.rate_mbit, d.notify) == ("open", 50, "unusual")
    assert CFG.day_alert_bytes <= gov.day_allowance(s, CFG) / 4
    s = gov.record(s, d)
    assert gov.decide(s, CFG).notify is None
    s = gov.apply_tick(s, raw=6 * GiB, boot_id="b1", now=ts(2026, 11, 11, 9))
    assert gov.decide(s, CFG).notify == "unusual"


def test_the_monthly_warning_and_the_unusual_day_email_are_both_sent():
    s = on_day(152, 5)  # share: 5.3 GiB
    d = gov.decide(s, CFG)
    assert d.notify == "warn"
    s = gov.record(s, d)
    d = gov.decide(s, CFG)
    assert d.notify == "unusual" and d.tier == "warn"
    assert gov.decide(gov.record(s, d), CFG).notify is None


def test_a_state_file_from_before_the_daily_limit_keeps_its_month():
    old = {k: v for k, v in fresh().items() if not k.startswith("day")}
    old.update(total=30 * GiB)
    s = gov.apply_tick(old, raw=100, boot_id="b1", now=ts(2026, 11, 10, 20))
    assert (s["total"], s["day"], s["day_total"]) == (30 * GiB + 100, "2026-11-10", 100)
    assert gov.decide(s, CFG).tier == "open"
    # `status` and `apply` before the first tick
    assert gov.decide(old, CFG).tier == "open"
    assert json.loads(gov.status_json(old, CFG))["today_limit_gib"] is None


def test_reopen_after_a_daily_close_gives_more_for_today_only():
    s = gov.reopen(on_day(20, 20, closed=True), extra_bytes=5 * GiB)
    assert gov.decide(s, CFG).tier == "open"
    assert s["close_at"] == CFG.close_bytes  # the month's limit is not lowered
    s["day_total"] = 25 * GiB
    assert gov.decide(s, CFG).tier == "closed"
    s = gov.apply_tick(s, raw=0, boot_id="b1", now=ts(2026, 11, 11, 9))
    assert s["day_limit"] is None and gov.decide(s, CFG).tier == "open"


# ── Persistence ────────────────────────────────────────────────────────────


def test_state_round_trips_atomically(tmp_path):
    path = tmp_path / "state.json"
    s = with_total(12.5)
    gov.save_state(path, s)
    assert gov.load_state(path) == s
    assert [p.name for p in tmp_path.iterdir()] == ["state.json"]


def test_corrupt_state_is_not_silently_reset(tmp_path):
    path = tmp_path / "state.json"
    path.write_text("{not json")
    with pytest.raises(gov.StateError):
        gov.load_state(path)


def test_missing_state_returns_none(tmp_path):
    assert gov.load_state(tmp_path / "nope.json") is None


# ── Rules ──────────────────────────────────────────────────────────────────


def test_rules_live_in_docker_user_never_input():
    text = gov.render_restore(CFG, tier="open")
    assert text.startswith("*filter\n") and text.endswith("COMMIT\n")
    assert "-A DOCKER-USER -j VOYAGER-GUARD" in text
    assert "INPUT" not in text


def test_restore_declares_and_so_replaces_exactly_our_chains():
    text = gov.render_restore(CFG, tier="open")
    declared = [ln for ln in text.splitlines() if ln.startswith(":")]
    assert declared == [
        ":DOCKER-USER - [0:0]",
        ":VOYAGER-GUARD - [0:0]",
        ":VOYAGER-CLOSE - [0:0]",
        ":VOYAGER-EGRESS - [0:0]",
    ]


def test_every_rule_is_valid_iptables_shape():
    """iptables allows each of -s, -d, -i, -o once per rule (the bug that
    once broke VOYAGER-GUARD); real parsing runs in CI (iptables_harness)."""
    for tier in ("open", "warn", "closed"):
        for line in gov.rule_lines(CFG, tier):
            words = line.split()
            for opt in ("-s", "-d", "-i", "-o", "-j", "-p"):
                assert words.count(opt) <= 1, line


def test_open_tier_has_per_ip_rate_and_quota_but_no_close():
    flat = gov.render_restore(CFG, tier="open")
    assert "--hashlimit-mode dstip" in flat
    assert "--hashlimit-above 500kb/s" in flat  # ≈ 4 Mbit/s
    assert f"--bytes-gt {CFG.per_ip_daily_bytes}" in flat
    assert gov.close_rules(CFG, closed=False) == []


def test_closed_tier_drops_both_directions_of_web_traffic():
    rules = gov.close_rules(CFG, closed=True)
    assert any("--dports 80,443" in r and "DROP" in r for r in rules)
    assert any("--sports 80,443" in r and "DROP" in r for r in rules)


def test_tc_command_for_each_rate():
    assert gov.tc_command(CFG, 20) == [
        "tc", "qdisc", "replace", "dev", CFG.iface, "root", "tbf",
        "rate", "20mbit", "burst", "256kb", "latency", "400ms",
    ]  # fmt: skip


def private(cfg):
    return [r for r in gov.rule_lines(cfg, "open") if "ctstate" in r or "8443" in r]


def test_containers_cannot_open_connections_to_private_addresses():
    rules = private(CFG)
    assert len(rules) == len(gov.PRIVATE_NETS)
    for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"):
        assert (
            f"-A VOYAGER-GUARD -i br-voyager -o ens4 -d {net} -m conntrack"
            " ! --ctstate ESTABLISHED,RELATED -j DROP" in rules
        )


def test_the_app_may_reach_the_crawler_api_and_nothing_else_there():
    rules = private(gov.Config(crawler=("10.142.0.3", 8443)))
    assert rules[0] == (
        f"-A VOYAGER-GUARD -s {CFG.app_ip}/32 -d 10.142.0.3/32 -p tcp"
        " --dport 8443 -j RETURN"
    )
    assert sum("RETURN" in r for r in rules) == 1


@pytest.mark.parametrize(
    "lines, expected",
    [
        ("CRAWLER_ENABLED=true\nCRAWLER_API_URL=https://10.142.0.3:8443", True),
        ("CRAWLER_ENABLED=false\nCRAWLER_API_URL=https://10.142.0.3:8443", False),
        ("CRAWLER_ENABLED=true\n# CRAWLER_API_URL=https://10.142.0.3:8443", False),
        ("CRAWLER_ENABLED=true\nCRAWLER_API_URL=https://crawler.internal:8443", False),
        ("CRAWLER_ENABLED=true\nCRAWLER_API_URL=https://8.8.8.8:8443", False),
        ("CRAWLER_ENABLED=true\nCRAWLER_API_URL=https://10.142.0.3:x", False),
    ],
)
def test_the_crawler_address_comes_from_app_env(tmp_path, lines, expected):
    app_env = tmp_path / "app.env"
    app_env.write_text(lines + "\n")
    cfg = gov.Config.load(tmp_path / "governor.env", app_env)
    assert cfg.crawler == (("10.142.0.3", 8443) if expected else None)


# ── Top talkers ───────────────────────────────────────────────────────────


IPSET_SAVE = """\
create voyager_perip hash:ip family inet hashsize 1024 maxelem 65536 timeout 86400 counters
add voyager_perip 203.0.113.9 timeout 80000 packets 10 bytes 900
add voyager_perip 198.51.100.7 timeout 70000 packets 99 bytes 5000000
add voyager_perip 192.0.2.1 timeout 60000 packets 3 bytes 120
"""


def test_top_talkers_parses_ipset_save_sorted_by_bytes():
    assert gov.top_talkers(IPSET_SAVE, n=2) == [
        ("198.51.100.7", 5_000_000),
        ("203.0.113.9", 900),
    ]


def test_status_line_is_json():
    line = gov.status_json(with_total(1), CFG)
    body = json.loads(line)
    assert body["month"] == "2026-11" and body["tier"] == "open"
    assert body["total_gib"] == 1.0


# ── tick, with the host faked ────────────────────────────────────────────────


class FakeHost:
    def __init__(self, monkeypatch, raw):
        self.raw = raw
        self.cmds: list[list[str]] = []
        self.emails: list[str] = []
        monkeypatch.setattr(gov, "read_raw", lambda cfg: self.raw)
        monkeypatch.setattr(gov, "read_boot_id", lambda: "boot")
        monkeypatch.setattr(gov, "run", self.run)
        monkeypatch.setattr(
            gov, "send_email", lambda cfg, subj, body: self.emails.append(subj)
        )

        self.restores: list[str] = []  # committed rulesets
        self.reject = False  # iptables-restore rejects the ruleset
        self.forward_policy = "ACCEPT"  # what Docker leaves when forwarding was on
        self.policy_fails = False  # iptables -P is refused
        # /proc/sys/net/ipv4/ip_forward, healthy unless a test says otherwise
        import tempfile

        self.ip_forward = Path(tempfile.mkdtemp()) / "ip_forward"
        self.ip_forward.write_text("1\n")
        monkeypatch.setattr(gov, "IP_FORWARD", self.ip_forward)

    def run(self, cmd, check=True, input=None):
        import subprocess

        self.cmds.append(cmd)
        rc, out = 0, ""
        if cmd[0] == "iptables" and cmd[-2:] == ["-S", "FORWARD"]:
            out = f"-P FORWARD {self.forward_policy}\n-A FORWARD -j DOCKER-USER\n"
        elif cmd[0] == "iptables" and "-P" in cmd:
            if self.policy_fails:
                rc = 1
            else:
                self.forward_policy = cmd[-1]
        elif cmd[0] == "iptables-restore":
            if self.reject:
                rc = 2
            elif "--test" not in cmd:
                self.restores.append(input)
        elif "-C" in cmd:
            rc = 1  # checking a jump that isn't there fails, like iptables
        return subprocess.CompletedProcess(cmd, rc, stdout=out, stderr="bad rule")


def test_tick_closes_once_and_persists(monkeypatch, tmp_path, capsys):
    cfg = gov.Config(
        state_path=tmp_path / "s.json", warn_bytes=100, close_bytes=200, day_divisor=1
    )
    host = FakeHost(monkeypatch, raw=0)
    gov.cmd_tick(cfg)  # first tick: baseline only
    host.raw = 150
    gov.cmd_tick(cfg)
    host.raw = 260
    gov.cmd_tick(cfg)
    gov.cmd_tick(cfg)
    assert len(host.emails) == 2  # one warning, one close: never repeated
    assert "warning" in host.emails[0] and "CLOSED" in host.emails[1]
    state = gov.load_state(cfg.state_path)
    assert state["total"] == 260 and state["closed"] and state["warned"]
    assert any(
        "-A VOYAGER-CLOSE" in r and "--dports 80,443" in r for r in host.restores
    )
    tcs = [c for c in host.cmds if c[0] == "tc"]
    # 50 Mbit/s at start, 20 Mbit/s from the warning on; not re-applied each tick
    assert [c[c.index("rate") + 1] for c in tcs] == ["50mbit", "20mbit"]
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["tier"] == "closed"


# ── Review fixes ─────────────────────────────────────────────────────────────


def test_quota_check_does_not_count_bytes_a_second_time():
    rules = gov.rule_lines(CFG, tier="open")
    check = [r for r in rules if "--bytes-gt" in r]
    assert len(check) == 1 and "! --update-counters" in check[0]
    counting = [r for r in rules if "--match-set" in r and "--bytes-gt" not in r]
    assert len(counting) == 1  # exactly one rule updates the per-IP counters


def test_hashlimit_table_is_sized_explicitly():
    assert "--hashlimit-htable-max 65536" in gov.render_restore(CFG, tier="open")


def test_only_the_app_container_may_reach_the_metadata_server():
    meta = [r for r in gov.rule_lines(CFG, "open") if "169.254.169.254" in r]
    # The app's RETURN comes first; then everything else on the bridge drops
    assert meta == [
        f"-A VOYAGER-GUARD -s {CFG.app_ip}/32 -d 169.254.169.254/32 -j RETURN",
        f"-A VOYAGER-GUARD -i {CFG.bridge} -s {CFG.subnet} -d 169.254.169.254/32 -j DROP",
    ]
    assert any("VOYAGER-GUARD" in " ".join(s) for s in gov.jump_specs(CFG))


def test_unchanged_tier_does_not_rebuild_rules(monkeypatch, tmp_path):
    cfg = gov.Config(state_path=tmp_path / "s.json")
    host = FakeHost(monkeypatch, raw=0)
    # -C (check) succeeds: jumps are in place
    host_run = host.run

    def run(cmd, check=True, input=None):
        import subprocess

        if "-C" in cmd:
            host.cmds.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return host_run(cmd, check, input)

    monkeypatch.setattr(gov, "run", run)
    gov.cmd_tick(cfg)
    assert len(host.restores) == 1
    host.raw = 1000
    gov.cmd_tick(cfg)
    gov.cmd_tick(cfg)
    assert len(host.restores) == 1  # no rebuild (and no bucket reset) later
    cfg.crawler = ("10.142.0.3", 8443)  # app.env changed: applied within a minute
    gov.cmd_tick(cfg)
    gov.cmd_tick(cfg)
    assert len(host.restores) == 2


def test_missing_jumps_trigger_a_rebuild(monkeypatch, tmp_path):
    cfg = gov.Config(state_path=tmp_path / "s.json")
    host = FakeHost(monkeypatch, raw=0)  # its -C fails like -D: "missing"
    gov.cmd_tick(cfg)
    gov.cmd_tick(cfg)
    assert len(host.restores) == 2


def test_counted_bytes_are_saved_even_if_rules_fail(monkeypatch, tmp_path):
    cfg = gov.Config(state_path=tmp_path / "s.json")
    host = FakeHost(monkeypatch, raw=0)
    gov.cmd_tick(cfg)
    host.raw = 5000

    def docker_down(*a, **k):
        raise RuntimeError("DOCKER-USER chain missing")

    monkeypatch.setattr(gov, "apply_rules", docker_down)
    with pytest.raises(RuntimeError):
        gov.cmd_tick(cfg)
    assert gov.load_state(cfg.state_path)["total"] == 5000


def test_a_rejected_ruleset_keeps_the_old_rules_and_alerts_once(monkeypatch, tmp_path):
    cfg = gov.Config(state_path=tmp_path / "s.json", warn_bytes=100, close_bytes=200)
    host = FakeHost(monkeypatch, raw=0)
    gov.cmd_tick(cfg)  # open tier committed
    assert len(host.restores) == 1
    host.reject = True
    host.raw = 300  # past the close threshold: a new ruleset is needed
    with pytest.raises(gov.RulesError):
        gov.cmd_tick(cfg)
    # Validation failed, so nothing was committed: the old rules stay in force
    assert len(host.restores) == 1
    commits = [c for c in host.cmds if c[0] == "iptables-restore"]
    assert all("--test" in c for c in commits[-1:])
    state = gov.load_state(cfg.state_path)
    assert state["total"] == 300 and state["rules_error"]
    assert state["applied_tier"] == "open"  # not pretending it closed
    # tc and the threshold emails still happened
    assert any(c[0] == "tc" and "20mbit" in c for c in host.cmds)
    assert any("FAILED to apply" in e for e in host.emails)
    assert any("CLOSED" in e for e in host.emails)
    with pytest.raises(gov.RulesError):
        gov.cmd_tick(cfg)
    assert sum("FAILED to apply" in e for e in host.emails) == 1  # once
    host.reject = False
    gov.cmd_tick(cfg)
    assert len(host.restores) == 2 and "-A VOYAGER-CLOSE" in host.restores[-1]
    assert any("applied again" in e for e in host.emails)
    assert gov.load_state(cfg.state_path)["rules_error"] is None


# ── ip_forward guard (incident 2026-11-06) ───────────────────────────────────


def test_tick_restores_ip_forward_and_emails_once(monkeypatch, tmp_path, caplog):
    cfg = gov.Config(state_path=tmp_path / "s.json")
    host = FakeHost(monkeypatch, raw=0)
    gov.cmd_tick(cfg)
    assert host.emails == []  # healthy: silent
    host.ip_forward.write_text("0\n")  # a full sysctl reload re-applied the image's 0
    gov.cmd_tick(cfg)
    assert host.ip_forward.read_text().strip() == "1"  # self-healed within a tick
    assert [e for e in host.emails if "ip_forward" in e] == [
        "[voyager] net.ipv4.ip_forward was reset to 0; restored to 1"
    ]
    assert any(
        r.levelname == "ERROR" and "ip_forward was 0" in r.getMessage()
        for r in caplog.records
    )
    gov.cmd_tick(cfg)  # stays 1: no more mail
    assert sum("ip_forward" in e for e in host.emails) == 1
    # Its bookkeeping lives in its own file, not in the egress state
    assert "error" in gov.load_state(gov.ip_forward_state_path(cfg))
    assert not any("ip_forward" in k for k in gov.load_state(cfg.state_path))


def test_corrupt_egress_state_never_disables_the_guard(monkeypatch, tmp_path):
    cfg = gov.Config(state_path=tmp_path / "s.json")
    host = FakeHost(monkeypatch, raw=0)
    cfg.state_path.write_text("{not json")
    host.ip_forward.write_text("0\n")
    with pytest.raises(gov.StateError):
        gov.cmd_tick(cfg)  # the egress part still fails loudly...
    assert host.ip_forward.read_text().strip() == "1"  # ...but the heal ran first
    assert any("restored to 1" in e for e in host.emails)


def test_corrupt_guard_state_starts_fresh(monkeypatch, tmp_path):
    cfg = gov.Config(state_path=tmp_path / "s.json")
    host = FakeHost(monkeypatch, raw=0)
    gov.ip_forward_state_path(cfg).write_text("{not json")
    host.ip_forward.write_text("0\n")
    gov.cmd_tick(cfg)
    assert host.ip_forward.read_text().strip() == "1"
    assert gov.load_state(gov.ip_forward_state_path(cfg))["error"] is None


def test_a_crashing_guard_never_stops_the_tick(monkeypatch, tmp_path):
    cfg = gov.Config(state_path=tmp_path / "s.json")
    FakeHost(monkeypatch, raw=0)

    def boom(cfg, guard, now, path=None):
        raise RuntimeError("bug")

    monkeypatch.setattr(gov, "ip_forward_guard", boom)
    gov.cmd_tick(cfg)
    assert gov.load_state(cfg.state_path)["applied_tier"] == "open"


def test_ip_forward_reset_again_soon_is_healed_without_another_email(tmp_path):
    path = tmp_path / "ip_forward"
    emails = []
    guard = {}
    for minute in range(3):  # something keeps resetting it
        path.write_text("0\n")
        guard = _guard(guard, path, emails, now=1000 + 60 * minute)
        assert path.read_text().strip() == "1"
    assert len(emails) == 1  # throttled
    path.write_text("0\n")
    _guard(guard, path, emails, now=1000 + gov.IP_FORWARD_ALERT_EVERY)
    assert len(emails) == 2  # a day later: mail again


def _unwritable(path):
    path.write_text("0\n")
    path.chmod(0o444)  # like a read-only /proc/sys
    try:
        path.write_text("0\n")
    except OSError:
        return
    pytest.skip("running as root: chmod does not stop the write")


def test_ip_forward_that_cannot_be_restored_alerts_once_then_recovers(tmp_path):
    path = tmp_path / "ip_forward"
    _unwritable(path)
    emails = []
    guard = _guard({}, path, emails, now=1000)
    assert guard["error"] and "could NOT be restored" in emails[0]
    guard = _guard(guard, path, emails, now=1060)
    assert len(emails) == 1  # repeats are throttled
    guard = _guard(guard, path, emails, now=1000 + gov.IP_FORWARD_ALERT_EVERY)
    assert len(emails) == 2  # still broken a day later: reminded
    path.chmod(0o644)
    path.write_text("1\n")  # an operator fixed it
    guard = _guard(guard, path, emails, now=1000 + gov.IP_FORWARD_ALERT_EVERY + 60)
    assert emails[-1] == "[voyager] net.ipv4.ip_forward is 1 again"
    assert guard["error"] is None


def test_restore_failure_alerts_even_right_after_a_restored_email(tmp_path):
    path = tmp_path / "ip_forward"
    emails = []
    path.write_text("0\n")
    guard = _guard({}, path, emails, now=1000)  # healed: "restored" email
    assert emails == ["[voyager] net.ipv4.ip_forward was reset to 0; restored to 1"]
    _unwritable(path)
    guard = _guard(guard, path, emails, now=1060)  # a minute later: can't heal
    assert emails[-1] == "[voyager] net.ipv4.ip_forward is 0 and could NOT be restored"
    path.chmod(0o644)
    path.write_text("1\n")
    guard = _guard(guard, path, emails, now=1120)
    _unwritable(path)
    _guard(guard, path, emails, now=1180)  # a new failure: a new first alert
    assert sum("could NOT" in e for e in emails) == 2


def test_unreadable_ip_forward_never_breaks_the_tick(tmp_path):
    guard = _guard({"error": None}, tmp_path / "missing", [], now=1)
    assert guard == {"error": None}


def _guard(guard, path, emails, now):
    orig = gov.send_email
    gov.send_email = lambda cfg, subj, body: emails.append(subj)
    try:
        return gov.ip_forward_guard(CFG, guard, now, path=path)
    finally:
        gov.send_email = orig


# ── FORWARD policy DROP ──────────────────────────────────────────────────────


def _policy_sets(host):
    return [c for c in host.cmds if c[0] == "iptables" and "-P" in c]


def test_apply_sets_forward_policy_drop_once(monkeypatch, tmp_path):
    cfg = gov.Config(state_path=tmp_path / "s.json")
    host = FakeHost(monkeypatch, raw=0)
    gov.apply_rules(cfg, "open")
    assert host.forward_policy == "DROP"
    assert _policy_sets(host) == [["iptables", "-w", "5", "-P", "FORWARD", "DROP"]]
    gov.apply_rules(cfg, "open")
    assert len(_policy_sets(host)) == 1  # idempotent: no change when already DROP
    # Only the built-in policy: no -A/-D/-F/-X on any chain, Docker's included
    assert not any(
        c[0] == "iptables" and set(c) & {"-A", "-D", "-F", "-X", "-I"}
        for c in host.cmds
    )


def test_forward_policy_back_to_accept_triggers_a_rebuild(monkeypatch, tmp_path):
    cfg = gov.Config(state_path=tmp_path / "s.json")
    host = FakeHost(monkeypatch, raw=0)
    host_run = host.run

    def run(cmd, check=True, input=None):  # jumps in place
        import subprocess

        if "-C" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return host_run(cmd, check, input)

    monkeypatch.setattr(gov, "run", run)
    gov.cmd_tick(cfg)
    gov.cmd_tick(cfg)
    assert len(host.restores) == 1 and host.forward_policy == "DROP"
    host.forward_policy = "ACCEPT"  # e.g. something reset it
    gov.cmd_tick(cfg)
    assert host.forward_policy == "DROP" and len(host.restores) == 2


def test_forward_policy_failure_is_a_rules_error(monkeypatch, tmp_path):
    cfg = gov.Config(state_path=tmp_path / "s.json")
    host = FakeHost(monkeypatch, raw=0)
    host.policy_fails = True
    with pytest.raises(gov.RulesError, match="FORWARD DROP"):
        gov.apply_rules(cfg, "open")


def test_first_boot_pins_ip_forward_and_never_reloads_all_of_sysctl():
    import re

    script = (HOST / "first-boot.sh").read_text()
    assert "sysctl.d/99-voyager-docker.conf" in script
    assert re.search(r"^net\.ipv4\.ip_forward=1$", script, re.MULTILINE)
    assert "--system" not in re.sub(r"#[^\n]*", "", script)
    main = script[script.index("\nmain() {") + 1 :]
    body = [
        ln.strip()
        for ln in main.splitlines()[1:]
        if ln.strip() and not ln.strip().startswith("#")
    ]
    assert body[0] == "configure_network"  # before anything applies sysctl


# ── Boot-time unit wiring (no deadlock with the startup script) ─────────────

HOST = Path(__file__).resolve().parents[1] / "host"


def test_first_boot_never_blocks_on_a_unit_start():
    """first-boot.sh runs inside google-startup-scripts.service: a blocking
    `systemctl start/restart` of our units (which multi-user.target and
    docker.service also pull in) must never wait on a job queued behind it.
    (docker and zramswap are restarted blocking on purpose: nothing orders
    them after the startup script.)"""
    import re

    script = (HOST / "first-boot.sh").read_text()
    calls = [
        c
        for c in re.findall(r"systemctl (?:start|restart)\b[^\n]*", script)
        if "voyager" in c or "apt-daily" in c
    ]
    assert len(calls) >= 3
    assert all("--no-block" in c for c in calls), calls


def test_no_unit_waits_for_the_startup_script():
    for unit in (HOST / "systemd").glob("voyager*"):
        for line in unit.read_text().splitlines():
            if line.startswith(("After=", "Requires=", "Wants=", "BindsTo=")):
                assert "google-startup-scripts" not in line, (unit.name, line)


def test_voyager_service_comes_back_with_docker():
    unit = (HOST / "systemd" / "voyager.service").read_text()
    assert "WantedBy=multi-user.target docker.service" in unit
