#!/bin/bash
# Verifier for click-dynamic-choice-from-context (Harbor, environment_mode = "shared").
#
# 1. copy the feature tests into the repo (overwriting any agent copy),
# 2. run the full test suite once with a junit report,
# 3. tests/grade.py turns junit + fail_to_pass.json + pass_to_pass.json into
#    /logs/verifier/reward.txt and a per-test /logs/verifier/grading.json.
#
# No `set -e`: a failing test run must still be graded. If grade.py itself
# cannot write a reward, Harbor reports a null reward (= infrastructure crash).
set -u
OUT=/logs/verifier
mkdir -p "$OUT"
cd /app || exit 1

cp -R /tests/feature_tests/. /app/
echo "test.sh: installed feature tests:"
(cd /tests/feature_tests && find . -type f -name '*.py' | sort)

export PYTEST_ADDOPTS="-o junit_family=xunit1"
rm -f "$OUT/junit.xml"
timeout 480 python -m pytest -p no:cacheprovider -q --junitxml="$OUT/junit.xml" tests > "$OUT/pytest.log" 2>&1
echo "test.sh: pytest exit code $?"
tail -n 15 "$OUT/pytest.log"

python /tests/grade.py \
  --junit "$OUT/junit.xml" \
  --f2p /tests/fail_to_pass.json \
  --p2p /tests/pass_to_pass.json \
  --reward "$OUT/reward.txt" \
  --report "$OUT/grading.json" \
  --repo-root /app
