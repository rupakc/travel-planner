#!/usr/bin/env bash
# Known vulnerabilities in the locked Python packages. In CI, and daily
# (prod-scan.yml) because the lock only changes through pull requests.
# Needs pip-audit (backend/requirements-dev.txt). To fix a finding, run
# lock-python.sh --upgrade; see there for a release younger than a week.
set -euo pipefail
cd "$(dirname "$0")/../.."

# Accepted advisories, to revisit on each release:
# PYSEC-2023-62: starlette, fixed in later starlette, not relevant to us (no ReDoS path)
# CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9): Pillow ImageMath DIV_I/MOD_I SIGFPE on
#  INT32_MIN / -1 from a crafted mode-"I" TIFF. No fix published yet (13.0.0 is latest).
#  Not reachable here: Pillow is used only for GIF->PNG conversion (link import) and
#  share cards, never ImageMath divide/modulo on untrusted mode-"I" images.
#  Drop this ignore once a fixed Pillow ships.
for lock in backend/requirements.txt requirements-docs.txt; do
  pip-audit -r "$lock" --require-hashes --disable-pip --timeout 60 \
    --ignore-vuln PYSEC-2023-62 \
    --ignore-vuln CVE-2026-137940
done
