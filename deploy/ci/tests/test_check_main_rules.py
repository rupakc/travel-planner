"""The daily check of the rules on main, and that it asks for every CI job."""

import io
import json
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_main_rules as c

ROOT = Path(__file__).resolve().parents[3]


def rules(checks=("lint", "test"), app=c.GITHUB_ACTIONS_APP, without=()):
    required = [{"context": name, "integration_id": app} for name in checks]
    out = [{"type": kind} for kind in c.REQUIRED_RULES]
    out.append(
        {
            "type": "required_status_checks",
            "parameters": {"required_status_checks": required},
        }
    )
    return [rule for rule in out if rule["type"] not in without]


def test_the_expected_rules_pass():
    assert c.problems(rules(), ["lint", "test"]) == []


@pytest.mark.parametrize("kind", [*c.REQUIRED_RULES])
def test_each_missing_rule_is_reported(kind):
    assert c.problems(rules(without=[kind]), ["lint"]) == [c.REQUIRED_RULES[kind]]


def test_missing_checks_and_checks_any_app_may_report_fail():
    assert len(c.problems(rules(checks=["lint"]), ["lint", "test"])) == 1
    assert len(c.problems(rules(app=None), ["lint", "test"])) == 2
    assert (
        len(c.problems(rules(without=["required_status_checks"]), ["lint", "test"]))
        == 2
    )


def test_exit_codes(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["x", "lint"])
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(rules())))
    assert c.main() == 0
    monkeypatch.setattr(sys, "stdin", io.StringIO("[]"))
    assert c.main() == 1
    assert "::error::" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["x"])
    assert c.main() == 2


def test_the_workflow_expects_every_ci_job():
    workflows = ROOT / ".github/workflows"
    ci = yaml.safe_load((workflows / "ci.yml").read_text())
    daily = yaml.safe_load((workflows / "main-rules.yml").read_text())
    entries = daily["jobs"]["check"]["strategy"]["matrix"]["include"]
    web = next(e for e in entries if e["repo"].endswith("/travel-planner"))
    assert set(web["checks"].split()) == set(ci["jobs"])
