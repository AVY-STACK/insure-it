#!/usr/bin/env bash
# Prints "owner/repo@<tag> -> <commit sha>" for every `uses:` in .github/workflows, so each tag can be replaced
# by its full commit SHA (keep the tag as a trailing comment). Needs network access to github.com.
set -euo pipefail
cd "$(dirname "$0")/../.."
grep -rhoE 'uses: [A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[A-Za-z0-9_.-]+' .github/workflows | sed 's/uses: //' | sort -u |
while IFS='@' read -r repo ref; do
  owner_repo=$(echo "$repo" | cut -d/ -f1,2)
  sha=$(git ls-remote "https://github.com/${owner_repo}.git" "refs/tags/${ref}" "refs/tags/${ref}^{}" | tail -n1 | cut -f1)
  echo "${repo}@${ref} -> ${sha:-NOT_FOUND}"
done
