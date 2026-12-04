#!/bin/bash
# Reference solution for click-dynamic-choice-from-context: apply solution.patch to the repo at /app.
set -euo pipefail
cd /app
PATCH=/solution/solution.patch
if ! git apply --check --verbose "$PATCH"; then
  echo "solve.sh: solution.patch does not apply cleanly to $(git rev-parse HEAD)" >&2
  exit 1
fi
git apply --verbose "$PATCH"
git --no-pager diff --stat
echo "solve.sh: reference solution applied"
