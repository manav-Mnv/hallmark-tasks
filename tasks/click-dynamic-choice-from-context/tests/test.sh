#!/bin/bash
# Verifier for click-dynamic-choice-from-context (Harbor, environment_mode = "shared").
#
# 1. reset the test harness: stop anything the solver left running, remove
#    planted conftest / sitecustomize / pytest-config files, and restore the
#    test suite and test config from the root-owned snapshot taken at build
#    time (/opt/verifier/pristine). Only changes to the source tree are graded.
# 2. copy the feature tests into the repo,
# 3. run the full test suite once with a junit report, in a clean environment
#    (no plugin autoload, no PYTHONPATH, no cwd on sys.path),
# 4. tests/grade.py turns junit + fail_to_pass.json + pass_to_pass.json into
#    /logs/verifier/reward.txt and a per-test /logs/verifier/grading.json.
#
# No `set -e`: a failing test run must still be graded. If grade.py itself
# cannot write a reward, Harbor reports a null reward (= infrastructure crash).
set -u
OUT=/logs/verifier
mkdir -p "$OUT"
chmod go-w "$OUT" 2>/dev/null || true
cd /app || exit 1

# -- 1. harness reset ---------------------------------------------------------
AGENT_UID=$(id -u agent 2>/dev/null || echo 1000)
for _ in 1 2 3; do
  for proc in /proc/[0-9]*; do
    if [ "$(stat -c %u "$proc" 2>/dev/null)" = "$AGENT_UID" ]; then
      kill -KILL "${proc#/proc/}" 2>/dev/null
    fi
  done
done

find /app -path /app/.git -prune -o \( \
    -name conftest.py -o -name sitecustomize.py -o -name usercustomize.py \
    -o -name pytest.ini -o -name .pytest.ini -o -name tox.ini -o -name setup.cfg \
    -o -name pyproject.toml -o -name '*.pth' -o -name '*.pyc' -o -name __pycache__ \
  \) -print0 | while IFS= read -r -d '' f; do
    case "$f" in
      */__pycache__|*.pyc) ;;
      *) echo "test.sh: removing $f" ;;
    esac
    rm -rf -- "$f"
  done

while IFS= read -r rel; do
  [ -n "$rel" ] || continue
  rm -rf -- "/app/$rel"
  cp -a "/opt/verifier/pristine/$rel" "/app/$rel"
done < /opt/verifier/protected.txt
echo "test.sh: restored $(wc -l < /opt/verifier/protected.txt) protected path(s) from the base commit"

# -- 2. feature tests ---------------------------------------------------------
cp -R /tests/feature_tests/. /app/
echo "test.sh: installed feature tests:"
(cd /tests/feature_tests && find . -type f -name '*.py' | sort)

# -- 3. run -------------------------------------------------------------------
unset PYTHONPATH PYTHONSTARTUP PYTHONHOME PYTHONINSPECT PYTEST_PLUGINS PYTEST_ADDOPTS
export PYTHONSAFEPATH=1 PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
export PYTEST_ADDOPTS="-o junit_family=xunit1"
rm -f "$OUT/junit.xml"
timeout 480 python -m pytest -p no:cacheprovider -q --junitxml="$OUT/junit.xml" tests > "$OUT/pytest.log" 2>&1
echo "test.sh: pytest exit code $?"
tail -n 15 "$OUT/pytest.log"

# -- 4. grade -----------------------------------------------------------------
python /tests/grade.py \
  --junit "$OUT/junit.xml" \
  --f2p /tests/fail_to_pass.json \
  --p2p /tests/pass_to_pass.json \
  --reward "$OUT/reward.txt" \
  --report "$OUT/grading.json" \
  --repo-root /app
