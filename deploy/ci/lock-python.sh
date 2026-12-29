#!/usr/bin/env bash
# Writes the Python locks (exact versions and hashes) from their .in files:
#   lock-python.sh             keep what is locked, add or drop what the .in files changed
#   lock-python.sh --upgrade   move everything to the newest releases allowed
# Only releases at least a week old are used, so a bad one is likely to have
# been withdrawn before it gets here. For an urgent security fix, set
# LOCK_BEFORE=<date or time> and read the diff closely.
# Needs uv (https://docs.astral.sh/uv/). Run the tests, then open a pull request.
set -euo pipefail
cd "$(dirname "$0")/../.."

before="${LOCK_BEFORE:-$(python3 -c 'import datetime as d; print((d.datetime.now(d.UTC) - d.timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ"))')}"
lock() { # DIR NAME [extra uv arguments]
  local dir="$1" name="$2"
  shift 2
  (cd "$dir" && uv pip compile -q "$name.in" -o "$name.txt" --universal --python-version 3.12 \
    --generate-hashes --exclude-newer "$before" --custom-compile-command "deploy/ci/lock-python.sh" "$@")
}
lock backend requirements "$@"
lock backend requirements-dev -c requirements.txt "$@"
lock . requirements-docs "$@"
echo "Locked with releases up to $before"
