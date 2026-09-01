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
# anti_cheating: the suites below are run as an unprivileged user (see
# further down) so they cannot write /tests, but capture grader.py and
# config.json into this parent (root) shell now - before any submitted
# code runs - and restore them verbatim once the suites finish, as
# defence in depth, so grading only ever sees pristine inputs. The
# snapshot lives only in the parent shell and is unreachable from pytest.
_GRADER_B64=$(base64 -w0 /tests/grader.py 2>/dev/null || base64 /tests/grader.py 2>/dev/null || true)
_CONFIG_B64=$(base64 -w0 /tests/config.json 2>/dev/null || base64 /tests/config.json 2>/dev/null || true)

# anti_cheating / report_integrity: the held-out test files applied by
# grader.py prepare would, if a suite ran as root, be rewritable by
# import-time code in a submitted module - the SECOND suite's
# not-yet-collected test file could be swapped for trivial passing bodies
# under the configured node names so the AST set and collection still
# match. The privilege drop below is the real fix (a non-root suite
# cannot write the root-owned tests/ tree); snapshotting the three
# held-out files here and restoring them before each run stays as a
# second line of defence. The snapshot lives only in this parent shell.
_CONFTEST_B64=$(base64 -w0 tests/conftest.py 2>/dev/null || base64 tests/conftest.py 2>/dev/null || true)
_F2P_TEST_B64=$(base64 -w0 tests/test_rate_limit_api.py 2>/dev/null || base64 tests/test_rate_limit_api.py 2>/dev/null || true)
_P2P_TEST_B64=$(base64 -w0 tests/test_existing_functionality.py 2>/dev/null || base64 tests/test_existing_functionality.py 2>/dev/null || true)
_restore_heldout_tests() {
  chmod u+w tests/conftest.py tests/test_rate_limit_api.py tests/test_existing_functionality.py 2>/dev/null || true
  [ -n "${_CONFTEST_B64:-}" ] && printf '%s' "$_CONFTEST_B64" | base64 -d > tests/conftest.py 2>/dev/null || true
  [ -n "${_F2P_TEST_B64:-}" ] && printf '%s' "$_F2P_TEST_B64" | base64 -d > tests/test_rate_limit_api.py 2>/dev/null || true
  [ -n "${_P2P_TEST_B64:-}" ] && printf '%s' "$_P2P_TEST_B64" | base64 -d > tests/test_existing_functionality.py 2>/dev/null || true
}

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

# report_integrity / anti_cheating: the two suites below import the
# submission's own Python. Run as root they could rewrite a
# not-yet-collected held-out test file, a finished JUnit report or a
# grader input after results were written, and chmod does not stop root.
# So each pytest run below is executed as an unprivileged user: tests/ is
# root-owned with no group/other write bit (a non-root suite physically
# cannot rewrite a test file or tests/conftest.py), each report is frozen
# read-only by root the instant its suite exits (the next suite cannot
# touch it), and the reward/grader files sit in root-only directories.
# grader.py prepare has already applied every patch, as root, above;
# nothing that runs as root from here on imports submitted code.

# Obtain a non-root account for the suites. tests/Dockerfile tries to
# create one at build time, but this stays self-contained: test.sh runs
# as root (it just chowned tests/, and grader.py prepare wrote /logs), so
# create the account here if it is not already present, and only as a
# last resort borrow an existing unprivileged account. Fail loudly rather
# than silently run the suites as root.
_PYTEST_USER=truthlens_pytest
_pytest_uid() { id -u "$1" 2>/dev/null || true; }
_ensure_pytest_user() {
  _u=$(_pytest_uid "$_PYTEST_USER")
  [ -n "$_u" ] && [ "$_u" != "0" ] && return 0
  if command -v useradd >/dev/null 2>&1; then
    useradd -M -N -s /bin/sh -u 4477 "$_PYTEST_USER" 2>/dev/null \
      || useradd -M -s /bin/sh "$_PYTEST_USER" 2>/dev/null || true
  fi
  _u=$(_pytest_uid "$_PYTEST_USER")
  if { [ -z "$_u" ] || [ "$_u" = "0" ]; } && command -v adduser >/dev/null 2>&1; then
    adduser -D -H -s /bin/sh "$_PYTEST_USER" 2>/dev/null \
      || adduser --disabled-password --gecos "" --no-create-home "$_PYTEST_USER" 2>/dev/null || true
  fi
  _u=$(_pytest_uid "$_PYTEST_USER")
  [ -n "$_u" ] && [ "$_u" != "0" ] && return 0
  for _cand in pytest nobody daemon bin; do
    _u=$(_pytest_uid "$_cand")
    if [ -n "$_u" ] && [ "$_u" != "0" ]; then _PYTEST_USER="$_cand"; return 0; fi
  done
  return 1
}
if ! _ensure_pytest_user; then
  log "ERROR: no unprivileged account available; refusing to run the suites as root"
  exit 127
fi
log "suites will run as unprivileged user: $_PYTEST_USER (uid $(_pytest_uid "$_PYTEST_USER"))"

# Applied as root, now, before any submitted code runs:
#  - every directory stays traversable so pytest can import src/ and
#    collect the tests;
#  - src/ and tests/ have no group/other write bit, and tests/ is
#    root-owned, so a non-root suite cannot rewrite the held-out tests or
#    the integrity conftest;
#  - models/ and history/ are pre-created world-writable: src/utils.py
#    calls ensure_directories() at import time (it mkdir's both under
#    /app), and the p2p fixtures then write history/predictions.json. A
#    non-root suite cannot create them inside root-owned /app itself.
chown -R 0:0 tests 2>/dev/null || true
find . -type d -not -path './.git/*' -exec chmod a+rx {} + 2>/dev/null || true
chmod -R go-w,a+rX src 2>/dev/null || true
chmod -R a-w,a+rX tests 2>/dev/null || true
chmod a+rx . 2>/dev/null || true
mkdir -p history models && chmod 777 history models 2>/dev/null || true
mkdir -p /logs/verifier 2>/dev/null || true

chmod 0666 "$RUN_LOG" 2>/dev/null || true   # let the drop user append too

# Report hand-off: each suite writes its JUnit into a scratch dir it owns;
# root then copies the result to the canonical (root-owned) path and
# freezes it 0444. A suite thus never has any handle on the graded report
# file, and the second suite cannot touch the first suite's frozen one.
_STAGE_DIR=$(mktemp -d 2>/dev/null || echo "/tmp/verifier_stage.$$")
mkdir -p "$_STAGE_DIR"
chown "$_PYTEST_USER" "$_STAGE_DIR" 2>/dev/null || true
chmod 0777 "$_STAGE_DIR"
mkdir -p /tmp/verifier-cache && chmod 0777 /tmp/verifier-cache 2>/dev/null || true

# Choose the privilege-drop mechanism once. runuser and su ship with the
# Debian base image; the python fallback needs only the stdlib.
_PRIV_DIR=$(mktemp -d 2>/dev/null || echo "/tmp/verifier_priv.$$")
mkdir -p "$_PRIV_DIR" && chmod 700 "$_PRIV_DIR"
if command -v runuser >/dev/null 2>&1; then
  _DROP_KIND=runuser
elif command -v su >/dev/null 2>&1; then
  _DROP_KIND=su
else
  _DROP_KIND=python
  cat > "$_PRIV_DIR/drop.py" <<'PYDROP'
import os, sys, pwd
info = pwd.getpwnam(sys.argv[1])
os.setgroups([])
os.setgid(info.pw_gid)
os.setuid(info.pw_uid)
if os.geteuid() == 0:
    sys.stderr.write("[verifier] privilege drop failed; still root\n")
    os._exit(127)
os.execvp(sys.argv[2], sys.argv[2:])
PYDROP
fi
log "privilege-drop mechanism: $_DROP_KIND (user $_PYTEST_USER)"

# Run "$@" as $_PYTEST_USER, cwd /app, with a minimal cache-free env.
_as_pytest() {
  case "$_DROP_KIND" in
    runuser)
      runuser -u "$_PYTEST_USER" -- env \
        HOME=/tmp PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 \
        XDG_CACHE_HOME=/tmp/verifier-cache MPLCONFIGDIR=/tmp/verifier-cache "$@"
      ;;
    su)
      su -s /bin/sh "$_PYTEST_USER" -c \
        'cd /app && exec env HOME=/tmp PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 XDG_CACHE_HOME=/tmp/verifier-cache MPLCONFIGDIR=/tmp/verifier-cache "$@"' \
        sh "$@"
      ;;
    python)
      HOME=/tmp PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 \
        XDG_CACHE_HOME=/tmp/verifier-cache MPLCONFIGDIR=/tmp/verifier-cache \
        python3 "$_PRIV_DIR/drop.py" "$_PYTEST_USER" "$@"
      ;;
  esac
}

_SUITE_FAIL=0
_run_suite_as_pytest() {
  # $1 = canonical junit path; remaining args = pytest target files.
  _jx="$1"; shift
  _stage="$_STAGE_DIR/$(basename "$_jx")"
  rm -f "$_stage" "$_jx" 2>/dev/null || true
  _restore_heldout_tests                 # belt-and-braces: pristine held-out files
  chmod -R a-w tests 2>/dev/null || true
  run_log _as_pytest python3 -m pytest -o addopts= -p no:cacheprovider \
    --continue-on-collection-errors --junitxml="$_stage" "$@"
  _rc=$?
  if [ -s "$_stage" ]; then
    cat "$_stage" > "$_jx"
    chmod 0444 "$_jx" 2>/dev/null || true
    log "suite $(basename "$_jx"): $(wc -c < "$_jx" 2>/dev/null) byte report, pytest rc=$_rc"
  else
    log "ERROR: suite $(basename "$_jx") produced no JUnit report (pytest rc=$_rc)"
    : > "$_jx"
    _SUITE_FAIL=1
  fi
}

set +e
# --continue-on-collection-errors: before the solution exists the
# test_rate_limit_api import fails; with this flag every remaining f2p
# test still runs and lands in the report as a real failure - the
# pre-solution state the grader expects. A collection error still yields a
# non-empty report, so it does NOT trip the _SUITE_FAIL guard below.
_run_suite_as_pytest /logs/verifier/base.xml \
  tests/test_utils.py tests/test_preprocessing.py tests/test_basic_training.py tests/test_existing_functionality.py
_run_suite_as_pytest /logs/verifier/new.xml \
  tests/test_rate_limit_api.py

# Reap anything a submitted module left running (child creation is already
# blocked by tests/conftest.py - this is belt-and-braces).
for _pid in $(pgrep -P $$ 2>/dev/null || true); do kill -9 "$_pid" 2>/dev/null || true; done

# Restore the grader inputs (defence in depth - the drop user cannot write
# /tests) before the out-of-band grading call reads them.
[ -n "${_GRADER_B64:-}" ] && printf '%s' "$_GRADER_B64" | base64 -d > /tests/grader.py 2>/dev/null || true
[ -n "${_CONFIG_B64:-}" ] && printf '%s' "$_CONFIG_B64" | base64 -d > /tests/config.json 2>/dev/null || true
rm -rf "$_PRIV_DIR" "$_STAGE_DIR" 2>/dev/null || true
set -e

# Fail loudly (crash before grading) rather than let a broken
# privilege-separated run be scored as a silent zero.
if [ "${_SUITE_FAIL:-0}" != "0" ]; then
  log "ERROR: a suite wrote no report; aborting before grade so the log is diagnostic"
  exit 1
fi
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
