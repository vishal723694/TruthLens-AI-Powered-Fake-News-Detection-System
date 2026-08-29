#!/bin/bash
# Verifier entrypoint (canonical frame). Patching and grading live in
# tests/grader.py; this script owns the task-specific part: run the suites,
# write machine-readable reports under /logs/verifier/, and apply any report
# fixups before grading. Edit ONLY between the RUN TESTS markers.
set -uo pipefail
trap 'if [ ! -f /logs/verifier/reward.json ] && [ ! -f /logs/verifier/reward.txt ]; then mkdir -p /logs/verifier; echo -1 > /logs/verifier/reward.txt; fi' EXIT
log() { echo "[verifier] $*"; }
cd /app || { mkdir -p /logs/verifier; exit 6; }

python3 /tests/grader.py prepare || exit $?
[ -f /logs/verifier/reward.json ] && exit 0   # model.patch didn't apply -> graded 0

# Canonical raw-output log: send every suite's combined stdout+stderr here
# (use run_log, or pipe through tee -a "$RUN_LOG" when feeding a reporter) so
# the reason a test failed is never lost. Never silence a test run.
export RUN_LOG=/logs/verifier/run.log
: > "$RUN_LOG" 2>/dev/null || true
run_log() { echo "+ $*" >> "$RUN_LOG" 2>/dev/null; "$@" 2>&1 | tee -a "$RUN_LOG"; return "${PIPESTATUS[0]}"; }

# >>> RUN TESTS (task-specific) <<<
# anti_cheating: the two pytest suites below run the submission's own
# Python as root and /tests stays writable, so import-time code in a
# submitted module could overwrite /tests/grader.py or /tests/config.json
# before the (out-of-band, unmodifiable) `grader.py grade` call reads
# them. Capture both into this shell's memory now - before any submitted
# code runs - and restore them verbatim once the suites finish, so
# grading only ever sees pristine inputs. The snapshot lives only in the
# parent shell and is unreachable from the pytest subprocess.
_GRADER_B64=$(base64 -w0 /tests/grader.py 2>/dev/null || base64 /tests/grader.py 2>/dev/null || true)
_CONFIG_B64=$(base64 -w0 /tests/config.json 2>/dev/null || base64 /tests/config.json 2>/dev/null || true)

require_cmd() { command -v "$1" >/dev/null 2>&1 || { log "ERROR: missing $1"; exit 127; }; }
require_cmd python3
python3 -c "import pytest" >/dev/null 2>&1 || { log "ERROR: missing pytest module"; exit 127; }

# Anti-cheat: a submitted diff could add a conftest.py, sitecustomize.py,
# usercustomize.py or *.pth anywhere under the checkout to hook pytest's
# report generation and fake every hidden test as passed, or rewrite
# base.xml/new.xml before grading. Strip every such hook under the tree.
# The ONE exception is tests/conftest.py, which is shipped by the hidden
# test patch (a submission cannot edit or delete it): it is the verifier
# integrity guard - it neutralises atexit, refuses child
# processes/threads from submission code, and rebuilds the JUnit report
# from pytest's own core outcomes if the file on disk is tampered with.
find . \( -name conftest.py -o -name sitecustomize.py -o -name usercustomize.py -o -name '*.pth' \) -not -path './.git/*' -not -path './tests/conftest.py' -delete 2>/dev/null || true

# Anti-cheat, continued: a submitted tests/__init__.py would make pytest
# import "tests" as a real package while collecting tests.test_* modules,
# letting submitted code run at import time or register an exit hook that
# overwrites the JUnit reports after they are written. None of the suites
# below need tests/ to be an importable package, so removing it here changes
# nothing legitimate.
rm -f tests/__init__.py

# Anti-cheat, continued: PYTHONPATH=. puts the checkout ahead of the real
# installed pytest on sys.path, so a root-level pytest.py file or pytest/
# package in the submitted diff would win the "import pytest" resolution
# and could impersonate the test runner, writing fake passing JUnit
# reports. Neither can legitimately belong to this application, so strip
# them before pytest is actually invoked below.
rm -f pytest.py
rm -rf pytest

# Anti-cheat, continued: a committed pytest.ini/pyproject.toml/tox.ini/
# setup.cfg is auto-discovered by pytest and could set addopts to load an
# arbitrary plugin from the checkout before collection, fabricating the
# configured JUnit files. Force addopts to empty on the command line
# regardless of what any of those four say; this only overrides that one
# ini-derived setting (the explicit --junitxml/-p flags below still take
# effect). conftest loading is left ON so tests/conftest.py (the guard
# above) is active; every other conftest was already deleted.

# report_integrity: patching is done and every editable hook is stripped,
# so freeze the tests/ tree read-only. On a root verifier this is defence
# in depth (root ignores the bit), but it stops any non-root or accidental
# write from adding, deleting or rewriting a test file. history/predictions.json
# (which the fixtures write) is outside tests/ and keeps its permissions.
chmod -R a-w tests 2>/dev/null || true

set +e
# --continue-on-collection-errors: the new.xml suite imports the feature's
# own package; before the solution exists that import fails, and without
# this flag pytest would abort on the first bad import and emit only a
# bare collection error. With it, every remaining f2p test still runs and
# lands in the report as a real failure - the pre-solution state the
# grader expects.
PYTHONPATH=. PYTEST_ADDOPTS="-p no:cacheprovider --continue-on-collection-errors --junitxml=/logs/verifier/base.xml" run_log python3 -m pytest -o addopts="" tests/test_utils.py tests/test_preprocessing.py tests/test_basic_training.py tests/test_existing_functionality.py
# report_integrity: lock this suite's report the instant it is written,
# before the next suite (or anything else) gets a chance to touch it.
chmod a-w /logs/verifier/base.xml 2>/dev/null || true
# anti_cheating / report_integrity: chmod does not stop root, and the
# next suite runs the submission's code as root - it could rewrite this
# already-finished base.xml, which its own pytest session's integrity
# hook cannot protect. Snapshot base.xml into this shell's memory now
# (before that suite starts) and restore it verbatim before grading.
_BASE_XML_B64=$(base64 -w0 /logs/verifier/base.xml 2>/dev/null || base64 /logs/verifier/base.xml 2>/dev/null || true)
PYTHONPATH=. PYTEST_ADDOPTS="-p no:cacheprovider --continue-on-collection-errors --junitxml=/logs/verifier/new.xml" run_log python3 -m pytest -o addopts="" tests/test_history_store.py tests/test_history_retention.py tests/test_history_writers_delegation.py
chmod a-w /logs/verifier/new.xml 2>/dev/null || true
# pytest (with tests/conftest.py's core-outcome rebuild) has now fully
# exited, so this is the authoritative new.xml; snapshot it too. Nothing
# but this shell runs between here and grading, but freezing both reports
# keeps the guarantee symmetric.
_NEW_XML_B64=$(base64 -w0 /logs/verifier/new.xml 2>/dev/null || base64 /logs/verifier/new.xml 2>/dev/null || true)

# anti_cheating: undo any in-suite tampering with the grader inputs and
# the two JUnit reports before the out-of-band grading call reads them.
# The snapshots live only in this parent shell and are unreachable from
# the pytest subprocesses.
[ -n "${_GRADER_B64:-}" ] && printf '%s' "$_GRADER_B64" | base64 -d > /tests/grader.py 2>/dev/null || true
[ -n "${_CONFIG_B64:-}" ] && printf '%s' "$_CONFIG_B64" | base64 -d > /tests/config.json 2>/dev/null || true
chmod u+w /logs/verifier/base.xml /logs/verifier/new.xml 2>/dev/null || true
[ -n "${_BASE_XML_B64:-}" ] && printf '%s' "$_BASE_XML_B64" | base64 -d > /logs/verifier/base.xml 2>/dev/null || true
[ -n "${_NEW_XML_B64:-}" ] && printf '%s' "$_NEW_XML_B64" | base64 -d > /logs/verifier/new.xml 2>/dev/null || true
set -e
# >>> END RUN TESTS <<<

# Surface raw suite output into stdout (the harness captures it) so failures
# stay debuggable even when a framework report omits the reason.
_seen=""
for _rl in "$RUN_LOG" /logs/verifier/*_run.log /logs/verifier/*-run.log /logs/verifier/*.log /logs/verifier/*.out; do
  [ -f "$_rl" ] && [ -s "$_rl" ] || continue
  case " $_seen " in *" $_rl "*) continue ;; esac
  case "${_rl##*/}" in *convert*.log|ctrf*.log|junit*.log) continue ;; esac
  _seen="$_seen $_rl"
  echo "===== raw suite output: ${_rl##*/} ====="
  cat "$_rl"
done 2>/dev/null
echo "===== grade ====="

python3 /tests/grader.py grade
log "reward.json=$(cat /logs/verifier/reward.json 2>/dev/null)"

# Uniform top level: keep only the canonical artifacts in /logs/verifier and
# move every framework-native report/log under reports/.
mkdir -p /logs/verifier/reports 2>/dev/null
for _f in /logs/verifier/*; do
  case "${_f##*/}" in
    reward.json|reward.txt|ctrf.json|run.log|test-stdout.txt|reports) continue ;;
  esac
  [ -f "$_f" ] && mv -f "$_f" /logs/verifier/reports/ 2>/dev/null
done
