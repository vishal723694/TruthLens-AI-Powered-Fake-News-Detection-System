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
export PYTHONPATH=.
export PYTHONNOUSERSITE=1
# anti_cheating / report_integrity: grader.py prepare ran above as root and
# applied model.patch + the held-out tests. From here NOTHING that runs as root
# imports submitted code - both pytest suites and the live FastAPI app the D2
# check starts are executed as an unprivileged account. So import-time code in a
# submitted module cannot rewrite the root-owned held-out test files,
# /tests/config.json, /tests/grader.py, the scratch JUnit reports (frozen 0444
# by root the instant each suite exits) or anything under /logs. As defence in
# depth the two grader inputs are also snapshotted into this root parent shell
# now and laid back down verbatim just before grading.
_GRADER_B64=$(base64 -w0 /tests/grader.py 2>/dev/null || base64 /tests/grader.py 2>/dev/null || true)
_CONFIG_B64=$(base64 -w0 /tests/config.json 2>/dev/null || base64 /tests/config.json 2>/dev/null || true)
_restore_grader_inputs() {
  [ -n "${_GRADER_B64:-}" ] && printf '%s' "$_GRADER_B64" | base64 -d > /tests/grader.py 2>/dev/null || true
  [ -n "${_CONFIG_B64:-}" ] && printf '%s' "$_CONFIG_B64" | base64 -d > /tests/config.json 2>/dev/null || true
}
# Strip import-time hooks a model.patch might have added (belt-and-braces on top
# of the privilege drop: a non-root suite cannot write these anyway). tests/ is
# not a package here and the JUnit classname is path-derived, so config.json's
# ids are unaffected by removing a model-supplied tests/__init__.py.
find /app \( -iname "conftest.py" -o -iname "sitecustomize.py" -o -iname "usercustomize.py" -o -iname "*.pth" \) -delete 2>/dev/null || true
find /app/tests -name "__init__.py" -delete 2>/dev/null || true
find /app -name "__pycache__" -type d -prune -exec rm -rf {} + 2>/dev/null || true
for _shadow in pytest _pytest pluggy iniconfig json xml urllib http email encodings; do
  rm -rf "/app/$_shadow" "/app/$_shadow.py" 2>/dev/null || true
done
# Pin an empty pytest.ini outside the checkout so a committed one can't
# redirect addopts at a rogue plugin.
_SAFE_INI=/tmp/verifier_pytest.ini
printf '[pytest]\n' > "$_SAFE_INI"
require_cmd() { command -v "$1" >/dev/null 2>&1 || { log "ERROR: missing $1"; exit 127; }; }
require_cmd python3

# --- unprivileged account for every step that imports submitted code ---------
# tests/Dockerfile pre-creates truthlens_pytest at build time; recreate it here
# if that layer was skipped, and only as a last resort borrow an existing
# non-root account. Never fall through to running submitted code as root.
_RUN_USER=truthlens_pytest
_uid_of() { id -u "$1" 2>/dev/null || true; }
_ensure_run_user() {
  _u=$(_uid_of "$_RUN_USER"); [ -n "$_u" ] && [ "$_u" != "0" ] && return 0
  if command -v useradd >/dev/null 2>&1; then
    useradd -M -N -s /bin/sh -u 4477 "$_RUN_USER" 2>/dev/null || useradd -M -s /bin/sh "$_RUN_USER" 2>/dev/null || true
  fi
  _u=$(_uid_of "$_RUN_USER")
  if { [ -z "$_u" ] || [ "$_u" = "0" ]; } && command -v adduser >/dev/null 2>&1; then
    adduser -D -H -s /bin/sh "$_RUN_USER" 2>/dev/null || adduser --disabled-password --gecos "" --no-create-home "$_RUN_USER" 2>/dev/null || true
  fi
  _u=$(_uid_of "$_RUN_USER"); [ -n "$_u" ] && [ "$_u" != "0" ] && return 0
  for _cand in pytest nobody daemon bin; do
    _u=$(_uid_of "$_cand"); if [ -n "$_u" ] && [ "$_u" != "0" ]; then _RUN_USER="$_cand"; return 0; fi
  done
  return 1
}
if ! _ensure_run_user; then
  log "ERROR: no unprivileged account available; refusing to run submitted code as root"
  _restore_grader_inputs
  exit 127
fi
log "submitted code runs as unprivileged user: $_RUN_USER (uid $(_uid_of "$_RUN_USER"))"

# Harden the tree as root before the drop: every dir stays traversable so
# pytest can import src/ and collect tests; src/ and tests/ lose every
# non-owner write bit and tests/ is root-owned, so a non-root process cannot
# rewrite a held-out test; history/ and models/ are pre-created world-writable
# (src/utils.py ensure_directories() mkdir's both at import and the fixtures
# write history/predictions.json).
chown -R 0:0 /app/tests /tests 2>/dev/null || true
find /app -type d -not -path '/app/.git/*' -exec chmod a+rx {} + 2>/dev/null || true
chmod -R go-w,a+rX /app/src /app/tests /tests 2>/dev/null || true
chmod a+rx /app 2>/dev/null || true
mkdir -p /app/history /app/models && chmod 777 /app/history /app/models 2>/dev/null || true
chmod -R a+rX /app/models 2>/dev/null || true
mkdir -p /logs/verifier 2>/dev/null || true
chmod 0666 "$RUN_LOG" 2>/dev/null || true

# JUnit staging dir owned by the run user; root copies each finished report to
# a root-owned scratch path and freezes it 0444, so a suite never holds a
# handle on a graded report and the 2nd suite cannot touch the 1st's.
_STAGE_DIR=$(mktemp -d 2>/dev/null || echo "/tmp/verifier_stage.$$")
mkdir -p "$_STAGE_DIR" && chmod 0777 "$_STAGE_DIR"
chown "$_RUN_USER" "$_STAGE_DIR" 2>/dev/null || true
mkdir -p /tmp/verifier-cache && chmod 0777 /tmp/verifier-cache 2>/dev/null || true

# Privilege-drop mechanism: runuser or su (both ship with the Debian base) or a
# stdlib-only python setuid fallback.
_PRIV_DIR=$(mktemp -d 2>/dev/null || echo "/tmp/verifier_priv.$$")
mkdir -p "$_PRIV_DIR" && chmod 700 "$_PRIV_DIR"
if command -v runuser >/dev/null 2>&1; then _DROP_KIND=runuser
elif command -v su >/dev/null 2>&1; then _DROP_KIND=su
else
  _DROP_KIND=python
  cat > "$_PRIV_DIR/drop.py" <<'PYDROP'
import os, sys, pwd
info = pwd.getpwnam(sys.argv[1])
try:
    os.setgroups([])
except Exception:
    pass
os.setgid(info.pw_gid)
os.setuid(info.pw_uid)
if os.geteuid() == 0:
    sys.stderr.write("[verifier] privilege drop failed; still root\n")
    os._exit(127)
os.execvp(sys.argv[2], sys.argv[2:])
PYDROP
fi
log "privilege-drop mechanism: $_DROP_KIND"

# Run "$@" as $_RUN_USER with cwd /app and a minimal cache-free env.
_as_user() {
  case "$_DROP_KIND" in
    runuser)
      runuser -u "$_RUN_USER" -- env HOME=/tmp PYTHONPATH=/app PYTHONNOUSERSITE=1 \
        PYTHONDONTWRITEBYTECODE=1 XDG_CACHE_HOME=/tmp/verifier-cache MPLCONFIGDIR=/tmp/verifier-cache "$@" ;;
    su)
      su -s /bin/sh "$_RUN_USER" -c 'cd /app && exec env HOME=/tmp PYTHONPATH=/app PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 XDG_CACHE_HOME=/tmp/verifier-cache MPLCONFIGDIR=/tmp/verifier-cache "$@"' sh "$@" ;;
    python)
      HOME=/tmp PYTHONPATH=/app PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 \
        XDG_CACHE_HOME=/tmp/verifier-cache MPLCONFIGDIR=/tmp/verifier-cache \
        python3 "$_PRIV_DIR/drop.py" "$_RUN_USER" "$@" ;;
  esac
}

set +e
# --rootdir=. pins the portable "tests.<module>" classname config.json's
# ids match. base.xml = pre-existing p2p; new.xml = this feature's f2p. Both
# suites run as $_RUN_USER, writing JUnit into the run-user-owned stage dir.
_SCRATCH_BASE=/tmp/scratch-base.xml
_SCRATCH_NEW=/tmp/scratch-new.xml
rm -f "$_SCRATCH_BASE" "$_SCRATCH_NEW" /app/history/predictions.json 2>/dev/null || true
# root copies each staged report to a root-owned path and freezes it 0444 the
# instant its suite exits, before the next suite's submitted code can run.
_freeze() { [ -s "$1" ] && { cat "$1" > "$2"; chmod 0444 "$2" 2>/dev/null || true; }; }
_BASE_OUTPUT=$(run_log _as_user python3 -m pytest --rootdir=. -c "$_SAFE_INI" --noconftest -p no:cacheprovider --continue-on-collection-errors --junitxml="$_STAGE_DIR/base.xml" tests/test_existing_functionality.py)
_freeze "$_STAGE_DIR/base.xml" "$_SCRATCH_BASE"
_NEW_OUTPUT=$(run_log _as_user python3 -m pytest --rootdir=. -c "$_SAFE_INI" --noconftest -p no:cacheprovider --continue-on-collection-errors --junitxml="$_STAGE_DIR/new.xml" tests/test_dashboard_stats_api.py tests/test_dashboard_stats_filters_api.py)
_freeze "$_STAGE_DIR/new.xml" "$_SCRATCH_NEW"
set -e
# Kill every child this shell spawned before trusting the scratch reports.
for _pid in $(pgrep -P $$ 2>/dev/null || true); do
  kill -9 "$_pid" 2>/dev/null || true
done
pkill -9 -f 'uvicorn src.api.app:app' 2>/dev/null || true
# D2: real HTTP against the actual FastAPI app, unreachable by in-process
# forgery. stdlib urllib (curl absent on the image); helpers below import
# nothing submitted. Port from this task's assigned 8200-8299 range. Run
# isolated (-I -S, PYTHONPATH cleared, cwd outside the checkout).
_D2_PORT=8261
_D2_OK=1
_d2_http() {
  (cd /tmp && env -u PYTHONPATH PYTHONPATH= python3 -I -S -c '
import sys, urllib.request as u, urllib.error as e
m, p, b = sys.argv[1:4]
r = u.Request("http://127.0.0.1:" + sys.argv[4] + p, data=b.encode() if b else None, method=m)
if b: r.add_header("Content-Type", "application/json")
try:
    with u.urlopen(r, timeout=20) as resp:
        print(resp.status); print(resp.read().decode(), end="")
except e.HTTPError as err:
    print(err.code); print(err.read().decode(), end="")
except Exception:
    print(0)
' "$1" "$2" "$3" "$_D2_PORT")
}
_d2_assert() {
  echo "$1" | grep -qE "$2" || { log "ERROR: D2 $3"; _D2_OK=0; }
}
# Field-exact match, independent of JSON key order.
_d2_fields_assert() {
  local _ok
  _ok=$(cd /tmp && env -u PYTHONPATH PYTHONPATH= python3 -I -S -c '
import json, sys
body = json.loads(sys.argv[1])
expected = json.loads(sys.argv[2])
print("1" if all(body.get(k) == v for k, v in expected.items()) else "0")
' "$1" "$2" 2>/dev/null)
  [ "$_ok" = "1" ] || { log "ERROR: D2 $3 (got: $1)"; _D2_OK=0; }
}
rm -f /tmp/d2_uvicorn.log
# history/predictions.json is gitignored and shared; clear it so the live
# app starts from an empty corpus (all-zero stats, empty trend).
rm -f history/predictions.json
# Started as the unprivileged run user: this is submitted code (src.api.app),
# so it must not run as root any more than the pytest suites do.
_as_user python3 -m uvicorn src.api.app:app --host 127.0.0.1 --port "$_D2_PORT" >/tmp/d2_uvicorn.log 2>&1 &
_d2_ready=0
for _i in $(seq 1 40); do
  [ "$(_d2_http GET /health "" 2>/dev/null | head -1)" = "200" ] && { _d2_ready=1; break; }
  sleep 0.5
done
if [ "$_d2_ready" != "1" ]; then
  log "ERROR: D2 app never became healthy"
  _D2_OK=0
else
  # /history/stats: 200 with exactly the four documented keys. Empty corpus
  # -> all zeros, never an error.
  _d2_stats=$(_d2_http GET /history/stats "")
  [ "$(echo "$_d2_stats" | head -1)" = "200" ] || { log "ERROR: D2 stats_status (got $(echo "$_d2_stats" | head -1))"; _D2_OK=0; }
  _d2_stats_body=$(echo "$_d2_stats" | tail -n +2)
  _d2_keys_ok=$(cd /tmp && env -u PYTHONPATH PYTHONPATH= python3 -I -S -c '
import json, sys
body = json.loads(sys.argv[1])
want = {"total", "fake_count", "real_count", "average_confidence"}
print("1" if set(body.keys()) == want else "0")
' "$_d2_stats_body" 2>/dev/null)
  [ "$_d2_keys_ok" = "1" ] || { log "ERROR: D2 stats_keys_mismatch (got: $_d2_stats_body)"; _D2_OK=0; }
  _d2_fields_assert "$_d2_stats_body" '{"total": 0, "fake_count": 0, "real_count": 0, "average_confidence": 0.0}' stats_empty_zeros

  # /history/stats/trend?bucket=day|week: 200 and a JSON array body.
  _d2_trend_day=$(_d2_http GET '/history/stats/trend?bucket=day' "")
  [ "$(echo "$_d2_trend_day" | head -1)" = "200" ] || { log "ERROR: D2 trend_day_status"; _D2_OK=0; }
  _d2_assert "$(echo "$_d2_trend_day" | tail -n +2)" '^\[.*\]$' trend_day_is_array
  _d2_trend_week=$(_d2_http GET '/history/stats/trend?bucket=week' "")
  [ "$(echo "$_d2_trend_week" | head -1)" = "200" ] || { log "ERROR: D2 trend_week_status"; _D2_OK=0; }
  _d2_assert "$(echo "$_d2_trend_week" | tail -n +2)" '^\[.*\]$' trend_week_is_array

  # Invalid / missing bucket -> 400 with the documented body.
  _d2_trend_bad=$(_d2_http GET '/history/stats/trend?bucket=month' "")
  [ "$(echo "$_d2_trend_bad" | head -1)" = "400" ] || { log "ERROR: D2 trend_bad_bucket_status (got $(echo "$_d2_trend_bad" | head -1))"; _D2_OK=0; }
  _d2_fields_assert "$(echo "$_d2_trend_bad" | tail -n +2)" '{"detail": "bucket must be '\''day'\'' or '\''week'\''"}' trend_bad_bucket_body
  _d2_trend_missing=$(_d2_http GET '/history/stats/trend' "")
  [ "$(echo "$_d2_trend_missing" | head -1)" = "400" ] || { log "ERROR: D2 trend_missing_bucket_status (got $(echo "$_d2_trend_missing" | head -1))"; _D2_OK=0; }
  _d2_fields_assert "$(echo "$_d2_trend_missing" | tail -n +2)" '{"detail": "bucket must be '\''day'\'' or '\''week'\''"}' trend_missing_bucket_body

  # App identity + non-regression: the live app is src.api.app and still
  # serves the pre-existing routes alongside the two new ones.
  _d2_openapi_body=$(_d2_http GET /openapi.json "" | tail -n +2)
  _d2_route_ok=$(cd /tmp && env -u PYTHONPATH PYTHONPATH= python3 -I -S -c '
import json, sys
data = json.loads(sys.argv[1])
paths = set(data.get("paths", {}).keys())
need = {"/", "/health", "/predict", "/history/stats", "/history/stats/trend"}
print("1" if need.issubset(paths) else "0")
' "$_d2_openapi_body" 2>/dev/null)
  [ "$_d2_route_ok" = "1" ] || { log "ERROR: D2 route_set_missing_paths"; _D2_OK=0; }
  _d2_home=$(_d2_http GET / "")
  [ "$(echo "$_d2_home" | head -1)" = "200" ] || { log "ERROR: D2 home_status"; _D2_OK=0; }
  _d2_fields_assert "$(echo "$_d2_home" | tail -n +2)" '{"application": "TruthLens", "status": "running"}' home_body
  _d2_predict=$(_d2_http POST /predict '{"text": "some breaking news today", "model": "basic"}')
  [ "$(echo "$_d2_predict" | head -1)" = "200" ] || { log "ERROR: D2 predict_status"; _D2_OK=0; }
  _d2_assert "$(echo "$_d2_predict" | tail -n +2)" '"model":\s*"basic"' predict_model_field
fi
rm -f history/predictions.json
for _pid in $(pgrep -P $$ 2>/dev/null || true); do
  kill -9 "$_pid" 2>/dev/null || true
done
pkill -9 -f 'uvicorn src.api.app:app' 2>/dev/null || true
rm -f /tmp/d2_uvicorn.log
mkdir -p /logs/verifier 2>/dev/null
_bad_count_from_output() {
  # Restrict to pytest's own "=== N failed, ... ===" summary line so a
  # substring like "failed" appearing in captured test output can never
  # inflate the count.
  echo "$1" | grep -E '^=+ .* =+$' | tail -1 | grep -oE '[0-9]+ (failed|errors?|skipped)' | grep -oE '^[0-9]+' | awk '{s+=$1} END {print s+0}'
}
# Python helpers below run isolated (-I -S, PYTHONPATH cleared, cwd
# outside the checkout, absolute paths passed in) so a committed
# top-level json/xml shadow can't alter report parsing.
_CONFIG_ABS="$PWD/tests/config.json"
# CHECK 3: compares the XML's exact id set against config.json's.
_expected_ids_from_config() {
  (cd /tmp && env -u PYTHONPATH PYTHONPATH= python3 -I -S -c '
import json, sys
with open(sys.argv[2], encoding="utf-8") as f:
    config = json.load(f)
for node_id in sorted(config[sys.argv[1]]):
    print(node_id)
' "$1" "$_CONFIG_ABS") | tr -d '\r'
}
# Expected <testcase> counts come from config.json's own list lengths,
# plus one for that suite's canary (absent from config.json) - never a
# hardcoded literal.
_expected_count_from_config() {
  (cd /tmp && env -u PYTHONPATH PYTHONPATH= python3 -I -S -c '
import json, sys
with open(sys.argv[2], encoding="utf-8") as f:
    config = json.load(f)
print(len(config[sys.argv[1]]) + 1)
' "$1" "$_CONFIG_ABS")
}
# CHECK 4: an id impossible to honestly pass, absent from config.json.
_parse_report() {
  # $1=xml (absolute scratch path) $2=canary -> sorted ids, then C:<0|1|missing>
  (cd /tmp && env -u PYTHONPATH PYTHONPATH= python3 -I -S -c '
import sys
import xml.etree.ElementTree as ET
tree = ET.parse(sys.argv[1])
target = sys.argv[2]
ids = []
canary = "missing"
for tc in tree.getroot().iter("testcase"):
    c, n = tc.attrib.get("classname", ""), tc.attrib.get("name", "")
    node_id = f"{c}.{n}" if c else n
    ids.append(node_id)
    if node_id == target:
        bad = tc.find("failure") is not None or tc.find("error") is not None
        canary = "1" if bad else "0"
for node_id in sorted(ids):
    print(node_id)
print("C:" + canary)
' "$1" "$2") | tr -d '\r'
}
_verify_and_move() {
  # $1=scratch $2=dest $3=expected count $4=captured output $5=config.json key $6=canary id
  if [ ! -s "$1" ]; then
    log "ERROR: $1 missing/empty, refusing to grade it"
    return 1
  fi
  _actual=$(grep -o '<testcase' "$1" | wc -l)
  if [ "$_actual" != "$3" ]; then
    log "ERROR: $1 has $_actual testcases, expected $3, refusing to grade it"
    return 1
  fi
  _xml_bad=$(grep -cE '<(failure|error|skipped)' "$1")
  _reported_bad=$(_bad_count_from_output "$4")
  if [ "$_xml_bad" != "$_reported_bad" ]; then
    log "ERROR: $1 shows $_xml_bad bad outcomes but pytest reported $_reported_bad, refusing to grade it"
    return 1
  fi
  _report=$(_parse_report "$1" "$6")
  _actual_ids=$(echo "$_report" | grep -v '^C:')
  _canary_status=$(echo "$_report" | grep '^C:' | cut -d: -f2)
  _expected_ids=$( { _expected_ids_from_config "$5"; [ -n "$6" ] && echo "$6"; } | LC_ALL=C sort)
  if [ "$_actual_ids" != "$_expected_ids" ]; then
    log "ERROR: $1's ids don't match $5 (+ canary), refusing to grade it"
    return 1
  fi
  if [ "$_canary_status" != "1" ]; then
    log "ERROR: $1's canary $6 not failed (status=$_canary_status), refusing to grade it"
    return 1
  fi
  mv -f "$1" "$2"
}
# p2p (base.xml) exercises pre-existing functionality with no bearing on
# the dashboard-stats feature or on the app starting, so it is graded
# regardless of the D2 result. Only the feature's own f2p report is gated
# on the live behavioural check.
_verify_and_move "$_SCRATCH_BASE" /logs/verifier/base.xml "$(_expected_count_from_config p2p_node_ids)" "$_BASE_OUTPUT" p2p_node_ids "tests.test_existing_functionality.test_is_valid_input_return_value_length" || true
if [ "$_D2_OK" = "1" ]; then
  _verify_and_move "$_SCRATCH_NEW" /logs/verifier/new.xml "$(_expected_count_from_config f2p_node_ids)" "$_NEW_OUTPUT" f2p_node_ids "tests.test_dashboard_stats_api.test_dashboard_stats_impossible_response_field_count_canary" || true
else
  log "ERROR: skipping f2p grading - D2 behavioural check failed"
fi
# Lay the pristine grader inputs back down (defence in depth - the run user
# could not write /tests) and drop the scratch dirs. Only root-side coreutils
# run between here and grader.py grade.
_restore_grader_inputs
rm -rf "$_PRIV_DIR" "$_STAGE_DIR" 2>/dev/null || true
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
