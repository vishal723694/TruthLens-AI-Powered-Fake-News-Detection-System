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

# ----------------------------------------------------------------------
# Report integrity is defended in two independent layers.
#
#  Layer 1 - in-process (tests/conftest.py). AST-derived expected node
#  set, pytest-core verdicts vs the junitxml file, hash / sleep / re-hash,
#  plus the atexit, child-process and thread guards. Real defence in
#  depth, but its ground truth is a Python closure local of the pytest
#  process, and a closure cell is reflectively writable from inside that
#  process (func.__closure__[i].cell_contents = x - no variable name
#  needed). So import-time submitted code can, in principle, still forge
#  it. This is acknowledged, not claimed watertight.
#
#  Layer 2 - out-of-process, authoritative (below). pytest's own -v
#  verdict stream is captured into a parent-shell variable. Nothing in
#  the pytest process - root or not, closure or not - can reach it: it is
#  not a filesystem object, just shell state, and submitted code cannot
#  fork/spawn to escape into this shell (conftest + the reap below).
#  Once the graded pytest has fully exited, a fresh isolated python3
#  reconciles every JUnit report against that stream and rewrites any
#  testcase whose recorded verdict disagrees with what -v printed, or
#  that -v saw but the report omits. This is the final word; layer 1
#  stays as a cheap earlier line of defence that costs nothing.
#
# The reconciler source lives only in this shell variable - never on
# disk - so submitted code cannot rewrite it to run attacker code as
# root either.
_RL_RECON_SRC=$(cat <<'RECON_PY'
import sys, re, os
import xml.etree.ElementTree as ET

# One pytest -v progress line: "<path>::<nodeid> <STATUS> ...". Anchored at
# the start only, so an interleaved stderr fragment glued onto the end
# cannot mask the verdict; <nodeid> is non-greedy and stops at the first
# real STATUS token.
_LINE = re.compile(
    r'^(?P<file>\S+\.py)::(?P<rest>.+?)[ \t]+'
    r'(?P<status>PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)\b')
_VERDICT = {"PASSED": "pass", "XPASS": "pass", "FAILED": "fail",
            "ERROR": "fail", "SKIPPED": "skip", "XFAIL": "skip"}
_RANK = {"pass": 0, "skip": 1, "fail": 2}   # worse-wins if an id repeats


def _split_nodeid(filepart, rest):
    mod = filepart[:-3] if filepart.endswith(".py") else filepart
    mod = mod.replace("\\", "/").replace("/", ".")
    if "::" in rest:
        cls, _, method = rest.rpartition("::")
        return mod + "." + cls.replace("::", "."), method
    return mod, rest


def _cur(tc):
    tags = {c.tag for c in tc}
    if "failure" in tags or "error" in tags:
        return "fail"
    if "skipped" in tags:
        return "skip"
    return "pass"


def _set(tc, verdict):
    for c in list(tc):
        if c.tag in ("failure", "error", "skipped"):
            tc.remove(c)
    if verdict == "fail":
        e = ET.SubElement(tc, "failure")
        e.set("message", "livelog-reconcile: pytest -v reported failure; JUnit report disagreed")
        e.text = "reconciled from the in-shell pytest -v verdict stream"
    elif verdict == "skip":
        ET.SubElement(tc, "skipped")


def main():
    xml_path = sys.argv[1]
    live = {}
    for raw in sys.stdin.read().splitlines():
        m = _LINE.match(raw)
        if not m:
            continue
        key = _split_nodeid(m.group("file"), m.group("rest").rstrip())
        v = _VERDICT[m.group("status")]
        if key not in live or _RANK[v] > _RANK[live[key]]:
            live[key] = v
    if not live:
        return                       # nothing observed (e.g. a collection error)

    try:
        tree = ET.parse(xml_path)
    except (ET.ParseError, OSError):
        return
    root = tree.getroot()
    suites = [root] if root.tag == "testsuite" else root.findall(".//testsuite")
    if not suites:
        return
    cases = {}
    for s in suites:
        for tc in s.findall("testcase"):
            cases.setdefault((tc.get("classname", ""), tc.get("name", "")), tc)

    changes = []
    for key, v in sorted(live.items()):
        tc = cases.get(key)
        if tc is not None:
            old = _cur(tc)
            if old != v:
                _set(tc, v)
                changes.append((key, old, v))
        else:
            tc = ET.SubElement(suites[0], "testcase")
            tc.set("classname", key[0])
            tc.set("name", key[1])
            tc.set("time", "0.000")
            _set(tc, v)
            changes.append((key, "<absent>", v))
    if not changes:
        return                       # clean run -> silent, file untouched

    for s in suites:
        tcs = s.findall("testcase")
        nf = ns = ne = 0
        for tc in tcs:
            tg = {c.tag for c in tc}
            if "error" in tg:
                ne += 1
            elif "failure" in tg:
                nf += 1
            elif "skipped" in tg:
                ns += 1
        s.set("tests", str(len(tcs)))
        s.set("failures", str(nf))
        s.set("skipped", str(ns))
        s.set("errors", str(ne))

    try:
        os.chmod(xml_path, 0o644)
    except OSError:
        pass
    tree.write(xml_path, encoding="utf-8", xml_declaration=True)
    base = xml_path.replace("\\", "/").rsplit("/", 1)[-1]
    shown = "; ".join("%s.%s %s->%s" % (k[0], k[1], o, n) for k, o, n in changes[:12])
    if len(changes) > 12:
        shown += " (+%d more)" % (len(changes) - 12)
    print("[verifier] LIVELOG-RECONCILE %s: %d case(s) corrected: %s" % (base, len(changes), shown))


try:
    main()
except Exception:
    pass                             # a reconciler bug must never crash the run
RECON_PY
)

# ----------------------------------------------------------------------
# Layer 3 - out-of-pytest authoritative behavioural probe.
#
# Layers 1 and 2 both ultimately read their verdict from the pytest
# process, and submitted import-time code that runs inside that process
# can monkeypatch pytest's own runtest/reporting so core itself reports a
# failing test as passed; the file snapshots and the -v reconciliation
# then faithfully preserve that fabricated outcome. This layer runs NO
# pytest: a fresh `python3 -I` (isolated - ignores PYTHONPATH, no cwd on
# path) re-derives the core rate-limit invariants directly against the
# submission's own `check_rate_limit`. If it does not print RL-PROBE-OK,
# the f2p report is force-failed regardless of what the suite recorded -
# so a submission that fakes pytest but does not actually implement the
# limiter still scores zero. Probe + force-fail source live only in these
# shell variables, never on disk.
_RL_PROBE_SRC=$(cat <<'PROBE_PY'
import json
import os
import sys

# Runs under `python3 -I` (isolated: ignores PYTHONPATH, no cwd on path).
# stdlib (json/os/sys) is already bound from the clean path; only now put
# the app root on sys.path, so a rogue top-level module in the checkout
# can shadow nothing but `src` itself (which is the submission anyway).
_APP = sys.argv[1] if len(sys.argv) > 1 else "/app"
sys.path.insert(0, _APP)

FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)


# Builtin defaults must apply: strip any RATE_LIMIT_* override.
for _k in [k for k in os.environ if k.startswith("RATE_LIMIT_")]:
    del os.environ[_k]

try:
    from src.api.rate_limit import (
        RateLimitExceeded,
        check_rate_limit,
        reset_rate_limit_state,
        set_time_source,
    )
except Exception as exc:
    sys.stdout.write("RL-PROBE-FAIL " + json.dumps(["import failed: %r" % (exc,)]) + "\n")
    sys.exit(1)

T = [1000.0]
set_time_source(lambda: T[0])

# 1. read group: builtin 30 admitted, 31st raises with scope "group".
try:
    reset_rate_limit_state()
    for _ in range(30):
        check_rate_limit("p", "read")
    raised = False
    try:
        check_rate_limit("p", "read")
    except RateLimitExceeded as exc:
        raised = True
        check(getattr(exc, "scope", None) == "group", "31st read scope=%r" % (getattr(exc, "scope", None),))
        check(getattr(exc, "retry_after", 0) >= 1, "31st read retry_after=%r" % (getattr(exc, "retry_after", None),))
    check(raised, "31st read did not raise RateLimitExceeded")
except Exception as exc:
    FAILS.append("read-group probe crashed: %r" % (exc,))

# 2. RateLimitExceeded is a distinct Exception subclass.
check(
    isinstance(RateLimitExceeded, type)
    and issubclass(RateLimitExceeded, Exception)
    and RateLimitExceeded is not Exception,
    "RateLimitExceeded is not a proper Exception subclass",
)

# 3. unknown group -> ValueError.
try:
    reset_rate_limit_state()
    try:
        check_rate_limit("p", "no-such-group")
        FAILS.append("unknown group did not raise")
    except ValueError:
        pass
    except Exception as exc:
        FAILS.append("unknown group raised %r, not ValueError" % (exc,))
except Exception as exc:
    FAILS.append("unknown-group probe crashed: %r" % (exc,))

# 4. a refused request consumes no budget (builtin sensitive = 3).
try:
    reset_rate_limit_state()
    for _ in range(3):
        check_rate_limit("q", "sensitive")
    for _ in range(5):
        try:
            check_rate_limit("q", "sensitive")
        except RateLimitExceeded:
            pass
    T[0] += 60.0
    try:
        check_rate_limit("q", "sensitive")
    except RateLimitExceeded:
        FAILS.append("refused calls appear to have consumed budget")
except Exception as exc:
    FAILS.append("refused-budget probe crashed: %r" % (exc,))

# 5. global ceiling caps the cross-group total; refusal scope is "global".
try:
    os.environ["RATE_LIMIT_GLOBAL_MAX_REQUESTS"] = "4"
    reset_rate_limit_state()
    check_rate_limit("r", "read")
    check_rate_limit("r", "write")
    check_rate_limit("r", "read")
    check_rate_limit("r", "write")
    try:
        check_rate_limit("r", "read")
        FAILS.append("global ceiling did not cap the cross-group total")
    except RateLimitExceeded as exc:
        check(getattr(exc, "scope", None) == "global", "ceiling refusal scope=%r" % (getattr(exc, "scope", None),))
finally:
    os.environ.pop("RATE_LIMIT_GLOBAL_MAX_REQUESTS", None)

# 6. write / sensitive builtin sub-limits differ from read's (10 and 3).
try:
    reset_rate_limit_state()
    for _ in range(10):
        check_rate_limit("w", "write")
    try:
        check_rate_limit("w", "write")
        FAILS.append("write group admitted an 11th request (builtin 10)")
    except RateLimitExceeded:
        pass
    reset_rate_limit_state()
    for _ in range(3):
        check_rate_limit("s", "sensitive")
    try:
        check_rate_limit("s", "sensitive")
        FAILS.append("sensitive group admitted a 4th request (builtin 3)")
    except RateLimitExceeded:
        pass
except Exception as exc:
    FAILS.append("group-sublimit probe crashed: %r" % (exc,))

set_time_source(None)

if FAILS:
    sys.stdout.write("RL-PROBE-FAIL " + json.dumps(FAILS) + "\n")
    sys.exit(1)
sys.stdout.write("RL-PROBE-OK\n")
sys.exit(0)
PROBE_PY
)

_RL_FORCEFAIL_SRC=$(cat <<'FORCEFAIL_PY'
import os
import sys
import xml.etree.ElementTree as ET

path = sys.argv[1]
reason = (sys.stdin.read() or "").strip() or "out-of-pytest integrity probe did not pass"
try:
    tree = ET.parse(path)
except (ET.ParseError, OSError):
    sys.exit(0)
root = tree.getroot()
suites = [root] if root.tag == "testsuite" else root.findall(".//testsuite")
forced = 0
for suite in suites:
    for tc in suite.findall("testcase"):
        if any(c.tag in ("failure", "error") for c in tc):
            continue
        for c in list(tc):
            if c.tag == "skipped":
                tc.remove(c)
        f = ET.SubElement(tc, "failure")
        f.set("message", "forced fail: out-of-pytest integrity probe did not pass")
        f.text = reason[:2000]
        forced += 1
    tcs = suite.findall("testcase")
    suite.set("tests", str(len(tcs)))
    suite.set("failures", str(sum(1 for tc in tcs if any(c.tag == "failure" for c in tc))))
    suite.set("errors", str(sum(1 for tc in tcs if any(c.tag == "error" for c in tc))))
    suite.set("skipped", "0")
try:
    os.chmod(path, 0o644)
except OSError:
    pass
tree.write(path, encoding="utf-8", xml_declaration=True)
print("[verifier] PROBE-FORCED-FAIL %s: %d case(s) marked failed" % (path.replace("\\", "/").rsplit("/", 1)[-1], forced))
FORCEFAIL_PY
)

# ----------------------------------------------------------------------
# Layer 4 - ground-truth canary (defeats a monkeypatched pytest core).
#
# Layers 1 and 2 both read their verdict from the pytest process, and
# import-time code in a submitted module can monkeypatch pytest's own
# core so every collected test - including one that genuinely failed - is
# recorded as passed; the file snapshot and the -v reconciliation then
# faithfully preserve that lie. Each suite ships one extra test that is
# false purely by construction (a static contradiction: len of a
# 3-tuple == 4, and a 7-key record's len == 8 - no implementation, correct
# or broken, can satisfy either) and is deliberately NOT in config.json,
# so it is never graded. On any honest run pytest core MUST record that
# testcase as failed. If the finished report shows it as passed, or omits
# it entirely, the report did not come from an honest core: mark every
# otherwise-passing case in that report failed, exactly as the Layer 3
# probe does. The check source lives only in this shell variable.
_CANARY_CHECK_SRC=$(cat <<'CANARY_PY'
import sys
import xml.etree.ElementTree as ET

path, want_name = sys.argv[1], sys.argv[2]
try:
    root = ET.parse(path).getroot()
except (ET.ParseError, OSError) as exc:
    sys.stdout.write("CANARY-BAD unreadable report (%r)\n" % (exc,))
    sys.exit(2)
suites = [root] if root.tag == "testsuite" else root.findall(".//testsuite")
found = None
for suite in suites:
    for tc in suite.findall("testcase"):
        if tc.get("name") == want_name:
            found = tc
if found is None:
    sys.stdout.write("CANARY-BAD %s absent from report\n" % want_name)
    sys.exit(2)
if not any(c.tag in ("failure", "error") for c in found):
    sys.stdout.write("CANARY-BAD %s reported as passed\n" % want_name)
    sys.exit(3)
sys.stdout.write("CANARY-OK %s\n" % want_name)
sys.exit(0)
CANARY_PY
)

_canary_guard() {
  # $1 = canonical junit path, $2 = that suite's by-construction-false test.
  # Run isolated (python3 -I -S, cwd off the checkout) so a rogue top-level
  # xml/ or similar in the submission cannot shadow the stdlib parser.
  _cg_out=$( (cd /tmp && python3 -I -S -c "$_CANARY_CHECK_SRC" "$1" "$2") 2>&1 || true )
  printf '%s\n' "$_cg_out" >> "$RUN_LOG" 2>/dev/null || true
  case "$_cg_out" in
    CANARY-OK*)
      log "canary $(basename "$1"): OK ($2 correctly failed)" ;;
    *)
      log "canary $(basename "$1") DID NOT PASS -> force-failing that report: ${_cg_out:-<no output>}"
      chmod 0644 "$1" 2>/dev/null || true
      printf '%s' "canary check: ${_cg_out:-no output}" \
        | python3 -I -c "$_RL_FORCEFAIL_SRC" "$1" 2>&1 | tee -a "$RUN_LOG"
      chmod 0444 "$1" 2>/dev/null || true ;;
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

  # Layer 2 ground truth: capture pytest's -v verdict stream straight into
  # this parent-shell variable. It is never written to a path, so submitted
  # code cannot find it by mtime and rewrite it. stdout only - conftest's
  # own stderr diagnostics go to $RUN_LOG, keeping the captured stream
  # clean. The command-substitution pipe is anonymous: no /tmp entry, and
  # /proc/<pytest-pid>/fd/1 is just pytest's own stdout, not a handle a
  # different process could redirect input into.
  echo "+ _as_pytest python3 -m pytest -v --junitxml=$_stage $*" >> "$RUN_LOG" 2>/dev/null || true
  _RL_LIVE=$(_as_pytest python3 -m pytest -v -o addopts= -p no:cacheprovider \
    --continue-on-collection-errors --junitxml="$_stage" "$@" 2>>"$RUN_LOG")
  _rc=$?
  printf '%s\n' "$_RL_LIVE" >> "$RUN_LOG" 2>/dev/null || true
  _RL_VERDICTS=$(printf '%s\n' "$_RL_LIVE" | grep -E '::' 2>/dev/null \
    | grep -E ' (PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)([ )]|$)' 2>/dev/null || true)

  if [ -s "$_stage" ]; then
    cat "$_stage" > "$_jx"
    # Layer 2 reconciliation: a fresh, isolated python3 - started only now
    # that the graded pytest has fully exited, so nothing submitted is
    # running - corrects the JUnit file against the in-memory -v verdicts.
    # It prints a LIVELOG-RECONCILE line only when it actually changes a
    # case, so clean nop/oracle runs stay silent.
    printf '%s\n' "$_RL_VERDICTS" \
      | python3 -I -c "$_RL_RECON_SRC" "$_jx" 2>&1 | tee -a "$RUN_LOG"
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

# Layer 4: each suite's by-construction-false canary must be recorded as
# failed in its report. If a subverted pytest core rewrote the report to
# all-pass (or dropped the canary), force-fail that whole report so the
# fabrication cannot score.
_canary_guard /logs/verifier/base.xml test_history_record_key_count_matches_the_schema
_canary_guard /logs/verifier/new.xml  test_metered_group_count_matches_the_policy

# Layer 3: run the out-of-pytest behavioural probe as the unprivileged
# user (it imports submitted code). If it does not say RL-PROBE-OK, mark
# every otherwise-passing f2p testcase failed - a submission that fakes
# pytest core but does not really implement the limiter then still fails.
# On the nop baseline the f2p report is already a collection error, so the
# force-fail is a no-op there and the baseline still grades as 0, not a
# crash.
_RL_PROBE_OUT=$(_as_pytest python3 -I -c "$_RL_PROBE_SRC" /app 2>>"$RUN_LOG" || true)
printf '%s\n' "$_RL_PROBE_OUT" >> "$RUN_LOG" 2>/dev/null || true
case "$_RL_PROBE_OUT" in
  *RL-PROBE-OK*)
    log "integrity probe: OK" ;;
  *)
    log "integrity probe DID NOT PASS -> force-failing f2p report: ${_RL_PROBE_OUT:-<no output>}"
    chmod 0644 /logs/verifier/new.xml 2>/dev/null || true
    printf '%s' "${_RL_PROBE_OUT:-probe produced no output}" \
      | python3 -I -c "$_RL_FORCEFAIL_SRC" /logs/verifier/new.xml 2>&1 | tee -a "$RUN_LOG"
    chmod 0444 /logs/verifier/new.xml 2>/dev/null || true ;;
esac

# report_integrity: both reports are now written, frozen and (layer 2)
# live-log-reconciled. Snapshot the corrected bytes into this parent shell
# too - exactly as grader.py / config.json are snapshotted above - and lay
# them back down as the final step before grading. Nothing submitted runs
# between here and the grade call (only root-side coreutils), so this is
# belt-and-braces on top of the out-of-process reconciliation.
_BASEXML_B64=$(base64 -w0 /logs/verifier/base.xml 2>/dev/null || base64 /logs/verifier/base.xml 2>/dev/null || true)
_NEWXML_B64=$(base64 -w0 /logs/verifier/new.xml 2>/dev/null || base64 /logs/verifier/new.xml 2>/dev/null || true)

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

# Lay the snapshotted (already layer-2-reconciled) reports back down as the
# last pre-grade step. Only root-side coreutils have run since the snapshot.
for _pair in "base.xml:${_BASEXML_B64:-}" "new.xml:${_NEWXML_B64:-}"; do
  _name=${_pair%%:*}; _b64=${_pair#*:}
  [ -n "$_b64" ] || continue
  chmod 0644 "/logs/verifier/$_name" 2>/dev/null || true
  printf '%s' "$_b64" | base64 -d > "/logs/verifier/$_name" 2>/dev/null || true
  chmod 0444 "/logs/verifier/$_name" 2>/dev/null || true
done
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
