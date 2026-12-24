#!/usr/bin/env bash
# Publish a built site as one new commit on a branch: publish-site.sh DIR REMOTE [BRANCH]
# DIR is only copied, nothing in it is run. The branch then holds exactly DIR
# plus .nojekyll; its history is kept, and an unchanged site pushes nothing.
set -euo pipefail

site="$1" remote="$2" branch="${3:-gh-pages}"
[ -s "$site/index.html" ] || { echo "::error::$site has no index.html: not publishing"; exit 1; }
touch "$site/.nojekyll"

# The repository lives outside DIR, so no file in DIR can act as its config
GIT_DIR="$(mktemp -d)" GIT_WORK_TREE="$(cd "$site" && pwd)"
export GIT_DIR GIT_WORK_TREE
trap 'rm -rf "$GIT_DIR"' EXIT
git init -q
git config core.hooksPath /dev/null
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"

parent=()
if [ -n "$(git ls-remote "$remote" "refs/heads/$branch")" ]; then
  git fetch -q --depth=1 "$remote" "refs/heads/$branch"
  parent=(-p "$(git rev-parse FETCH_HEAD)")
fi
git add -A -f
tree="$(git write-tree)"
if [ "${#parent[@]}" -gt 0 ] && [ "$tree" = "$(git rev-parse 'FETCH_HEAD^{tree}')" ]; then
  echo "The site is unchanged"
  exit 0
fi
commit="$(git commit-tree "$tree" "${parent[@]}" -m "Publish docs from ${GITHUB_SHA:-a local build}")"
git push -q "$remote" "$commit:refs/heads/$branch"
echo "Published $commit to $branch"
