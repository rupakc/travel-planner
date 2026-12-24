#!/usr/bin/env python3
"""Fail when the rules on a repository's main branch are weaker than expected.

Usage: gh api repos/OWNER/REPO/rules/branches/main | python3 deploy/ci/check_main_rules.py CHECK [CHECK ...]

The input is the list of rules in force on main, from every active ruleset. Expected: no
deletion, no force-push, changes only through a pull request, and each CHECK required and
accepted from GitHub Actions only (another app or a token can't report it as passed). Who
may bypass a ruleset isn't part of the answer, so that has to be checked in the settings.
"""

from __future__ import annotations

import json
import sys

GITHUB_ACTIONS_APP = 15368
REQUIRED_RULES = {
    "deletion": "main can be deleted",
    "non_fast_forward": "main can be force-pushed",
    "pull_request": "main can be changed without a pull request",
}


def problems(rules: list[dict], checks: list[str]) -> list[str]:
    present = {rule["type"] for rule in rules}
    found = [text for kind, text in REQUIRED_RULES.items() if kind not in present]
    required = {
        check["context"]
        for rule in rules
        if rule["type"] == "required_status_checks"
        for check in rule["parameters"]["required_status_checks"]
        if check.get("integration_id") == GITHUB_ACTIONS_APP
    }
    found += [
        f"'{check}' is not a required GitHub Actions check"
        for check in checks
        if check not in required
    ]
    return found


def main() -> int:
    checks = sys.argv[1:]
    if not checks:
        print("::error::name at least one expected check")
        return 2
    found = problems(json.load(sys.stdin), checks)
    for text in found:
        print(f"::error::{text}")
    if not found:
        print(f"main is protected; required checks: {', '.join(checks)}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
