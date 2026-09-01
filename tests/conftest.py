# ===========================================================================
# Report-integrity tripwire (fail-closed). Root can overwrite the reports
# after this process exits, unobservably, so this does not claim
# untamperability - it detects tampering in the covered window and fails
# closed. Layers: (1) expected test-node-id set AST-derived before any
# test/src import; (2) pytest_runtest_logreport records verdicts from
# pytest core before junitxml serializes, and sessionfinish rebuilds the
# report from them if the file disagrees; (3) hash, sleep, re-hash. Child
# processes and non-allowlisted threads/timers are also blocked, and this
# module keeps NO reachable handle to the original primitives - there is
# no conftest._REAL_* to import and call. The verdict store is a closure
# local of _install_report_guard() (below), not a module attribute.
# ===========================================================================
import ast as _ast
import glob as _glob
import hashlib as _hashlib
import os as _os
import sys as _sys
import time as _time

_SESSION_START = _time.time()
_CONFTEST_DIR = _os.path.dirname(_os.path.abspath(__file__))
_INTEGRITY_SLEEP_SECONDS = 0.3
_DEFAULT_REPORTS = ("/logs/verifier/base.xml", "/logs/verifier/new.xml")


def _looks_like_test_file(path):
    name = _os.path.basename(path)
    return name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py"))


def _session_test_files():
    """Test files this invocation was pointed at (argv); else all of tests/."""
    picked = [
        _os.path.abspath(a)
        for a in _sys.argv[1:]
        if not a.startswith("-") and _os.path.isfile(a) and _looks_like_test_file(a)
    ]
    if not picked:
        for pattern in ("test_*.py", "*_test.py"):
            picked += _glob.glob(_os.path.join(_CONFTEST_DIR, pattern))
    ordered, seen = [], set()
    for f in picked:
        real = _os.path.abspath(f)
        if real not in seen:
            seen.add(real)
            ordered.append(real)
    return ordered


def _static_test_roots(files):
    """{'tests.mod.func', 'tests.mod.TestC.method', ...} by AST alone; None
    if any file will not parse (the other layers then carry the run)."""
    roots = set()
    for f in files:
        try:
            with open(f, "r", encoding="utf-8") as handle:
                tree = _ast.parse(handle.read(), filename=f)
        except (OSError, SyntaxError, ValueError):
            return None
        module = "tests." + _os.path.splitext(_os.path.basename(f))[0]
        for node in tree.body:
            if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
                if node.name.startswith("test"):
                    roots.add(module + "." + node.name)
            elif isinstance(node, _ast.ClassDef) and node.name.startswith("Test"):
                for sub in node.body:
                    if isinstance(sub, (_ast.FunctionDef, _ast.AsyncFunctionDef)) and sub.name.startswith("test"):
                        roots.add(module + "." + node.name + "." + sub.name)
    return roots


def _configured_report_paths():
    try:
        import json as _json

        with open(_os.path.join(_CONFTEST_DIR, "config.json"), "r", encoding="utf-8") as handle:
            reports = _json.load(handle).get("grade", {}).get("reports", [])
        return [str(r) for r in reports] or list(_DEFAULT_REPORTS)
    except (OSError, ValueError):
        return list(_DEFAULT_REPORTS)


# Anti-cheat: a submitted module could register an atexit hook that
# rewrites the reports after sessionfinish. Neutralize atexit.register for
# every caller, now, before any test/src module is collected. pytest writes
# its reports in sessionfinish, not via atexit, so generation is unaffected.
import atexit


def _block_atexit_registration(*args, **kwargs):
    return None


atexit.register = _block_atexit_registration

import subprocess as _subprocess
from pathlib import Path as _Path

# Anti-cheat: the graded/collected test list lives in tests/config.json.
# Make it read-only before collection so a submitted module imported while
# tests are collected cannot rewrite which node ids count as f2p/p2p.
_CONFIG_JSON = _Path(__file__).resolve().parent / "config.json"
try:
    if _CONFIG_JSON.is_file():
        _os.chmod(_CONFIG_JSON, 0o444)
except OSError:
    pass

# Anti-cheat: block child-process creation for every caller (subprocess,
# os.system, os.fork, os.posix_spawn, ...) - a submitted module could
# otherwise shell out to overwrite the reports. The originals are NOT
# captured anywhere: there is no escape-hatch handle for submitted code
# to reach. Nothing in the trusted test path spawns a child process.


class _BlockedChildProcess:
    """Over subprocess.Popen / os.fork / os.system / ... - constructing or
    calling raises. A class (not a function) so ``class X(subprocess.Popen)``
    at import time (asyncio on Windows) still builds."""

    _MESSAGE = (
        "child-process creation is blocked during the test session by "
        "tests/conftest.py (anti-cheat)."
    )

    def __init__(self, *_args, **_kwargs):
        raise RuntimeError(self._MESSAGE)

    def __call__(self, *_args, **_kwargs):
        raise RuntimeError(self._MESSAGE)


for _name in ("Popen", "run", "call", "check_call", "check_output", "getoutput", "getstatusoutput"):
    if hasattr(_subprocess, _name):
        setattr(_subprocess, _name, _BlockedChildProcess)

for _name in (
    "system", "popen", "fork", "forkpty", "posix_spawn", "posix_spawnp",
    "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve", "spawnvp", "spawnvpe",
):
    if hasattr(_os, _name):
        setattr(_os, _name, _BlockedChildProcess)

# Anti-cheat: block ALL new thread/timer creation except from an explicit
# allowlist - this conftest.py and the NEW test files test.patch adds. The
# pre-existing repo test files (test_utils.py, test_preprocessing.py,
# test_basic_training.py, ...) exist at base commit and ARE agent-editable,
# so a delayed thread from one of them - outliving the sessionfinish
# re-check - is not trusted. The originals are used only as the base of
# the guarded subclasses below; no module-level name keeps them reachable.
import threading as _threading


def _resolved(path):
    try:
        return _os.path.normcase(_os.path.realpath(path))
    except OSError:
        return _os.path.normcase(_os.path.abspath(path))


_THREAD_ALLOWLIST = frozenset(
    _resolved(_os.path.join(_CONFTEST_DIR, n)) for n in (
        "conftest.py", "test_rate_limit_api.py", "test_existing_functionality.py",
    )
)
_SRC_DIR = _resolved(_os.path.join(_os.path.dirname(_CONFTEST_DIR), "src")) + _os.sep
_TESTS_DIR = _resolved(_CONFTEST_DIR) + _os.sep
_THREAD_BLOCKED = (
    "thread/timer creation is blocked during the test session by "
    "tests/conftest.py (anti-cheat)."
)


def _frame_source(frame):
    """Real .py file this frame's module was imported from, per the import
    system - not frame.f_code.co_filename (which compile() can set to any
    string). None for a frame not running a genuinely imported module."""
    g = frame.f_globals
    mod = _sys.modules.get(g.get("__name__"))
    if mod is None or getattr(mod, "__dict__", None) is not g:
        return None
    origin = (getattr(getattr(mod, "__spec__", None), "origin", None)
              or getattr(g.get("__loader__"), "path", None)
              or getattr(mod, "__file__", None))
    return _resolved(origin) if origin else None


def _thread_creation_allowed():
    try:
        frame = _sys._getframe(2)
    except ValueError:
        return False
    allowlisted = False
    while frame is not None:
        src = _frame_source(frame)
        if src is None:
            return False  # unattributable frame (exec'd / forged) -> not trusted
        if src in _THREAD_ALLOWLIST:
            allowlisted = True
        elif src.startswith(_SRC_DIR) or src.startswith(_TESTS_DIR):
            return False  # src/ or a non-allowlisted (agent-editable) tests/ file
        frame = frame.f_back
    return allowlisted


class _GuardedThread(_threading.Thread):
    def __init__(self, *a, **k):
        if not _thread_creation_allowed():
            raise RuntimeError(_THREAD_BLOCKED)
        super().__init__(*a, **k)


class _GuardedTimer(_threading.Timer):
    def __init__(self, *a, **k):
        if not _thread_creation_allowed():
            raise RuntimeError(_THREAD_BLOCKED)
        super().__init__(*a, **k)


_threading.Thread = _GuardedThread
_threading.Timer = _GuardedTimer

import pytest


# Report-integrity guard. Every piece of mutable ground truth - the
# per-test verdicts, the AST-derived expected set, the report paths - is a
# local of _install_report_guard(), never a module attribute, so submitted
# src/ code in this process has no name to reach and rewrite it. pluggy
# captures the two returned hook functions when the conftest plugin is
# registered (import time, before any src/ import), so reassigning the
# module name later cannot unregister them.


def _install_report_guard():
    session_start = _time.time()
    sleep_seconds = _INTEGRITY_SLEEP_SECONDS
    expected_roots = _static_test_roots(_session_test_files())
    configured_reports = _configured_report_paths()
    outcomes = {}   # the only store of per-test verdicts; closure-local

    def pytest_runtest_logreport(report):
        """Per-test verdict from pytest core, before any serializer runs."""
        nid = report.nodeid
        current = outcomes.get(nid)
        if report.outcome == "failed":
            outcomes[nid] = "fail"
        elif report.outcome == "skipped":
            if current != "fail":
                outcomes[nid] = "skip"
        elif current is None:
            outcomes[nid] = "pass"

    def _runlog(message):
        line = "[verifier] [conftest-integrity] " + message + "\n"
        try:
            _sys.stderr.write(line)
        except Exception:
            pass
        run_log = _os.environ.get("RUN_LOG")
        if run_log:
            try:
                with open(run_log, "a", encoding="utf-8") as handle:
                    handle.write(line)
            except OSError:
                pass

    def _xesc(value, attr=False):
        text = str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        return text.replace('"', "&quot;") if attr else text

    def _read_bytes(path):
        try:
            with open(path, "rb") as handle:
                return handle.read()
        except OSError:
            return None

    def _split_nodeid(nodeid):
        """pytest nodeid -> (classname, name) in junitxml's convention."""
        file_part, _, rest = nodeid.partition("::")
        module = file_part[:-3].replace("\\", "/").replace("/", ".") if file_part.endswith(".py") else file_part
        if "::" in rest:
            cls_path, _, method = rest.rpartition("::")
            return module + "." + cls_path.replace("::", "."), method
        return module, rest

    def _parse_report_outcomes(text):
        """{(classname, name): 'pass'|'fail'|'skip'} or None if unparseable."""
        import xml.etree.ElementTree as ET

        try:
            root = ET.fromstring(text)
        except ET.ParseError:
            return None
        parsed = {}
        for testcase in root.iter("testcase"):
            key = (testcase.get("classname", ""), testcase.get("name", ""))
            kinds = {child.tag for child in testcase}
            if "failure" in kinds or "error" in kinds:
                parsed[key] = "fail"
            elif "skipped" in kinds:
                parsed[key] = "skip"
            else:
                parsed[key] = "pass"
        return parsed

    def _root_of(classname, name):
        base = name.split("[", 1)[0]
        return classname + "." + base if classname else base

    def _report_roots(report_outcomes):
        return {_root_of(cn, nm) for cn, nm in report_outcomes}

    def _emit_junit(path, triples, note):
        """Write a valid JUnit report from (classname, name, verdict) triples."""
        triples = list(triples)
        total = len(triples)
        n_fail = sum(1 for _, _, v in triples if v == "fail")
        n_skip = sum(1 for _, _, v in triples if v == "skip")
        out = [
            '<?xml version="1.0" encoding="utf-8"?>',
            "<testsuites>",
            '<testsuite name="pytest" errors="0" failures="%d" skipped="%d" tests="%d" time="0.000">'
            % (n_fail, n_skip, total),
        ]
        an = _xesc(note, attr=True)
        for classname, name, verdict in triples:
            head = '<testcase classname="%s" name="%s" time="0.000"' % (_xesc(classname, attr=True), _xesc(name, attr=True))
            if verdict == "fail":
                out.append(head + '><failure message="%s">%s</failure></testcase>' % (an, _xesc(note)))
            elif verdict == "skip":
                out.append(head + "><skipped/></testcase>")
            else:
                out.append(head + " />")
        out += ["</testsuite>", "</testsuites>"]
        data = ("\n".join(out) + "\n").encode("utf-8")
        try:
            _os.chmod(path, 0o644)
        except OSError:
            pass
        with open(path, "wb") as handle:
            handle.write(data)
        _runlog("REPORT-REWRITTEN report=%s note=%r -> %d cases (%d fail, %d skip)" % (path, note, total, n_fail, n_skip))

    def _hook_triples(hook_outcomes):
        return [(*_split_nodeid(nid), verdict) for nid, verdict in sorted(hook_outcomes.items())]

    def _failclosed_triples(file_outcomes, roots):
        """All report entries + still-missing expected roots, marked failed."""
        triples, covered = [], set()
        for classname, name in file_outcomes or {}:
            triples.append((classname, name, "fail"))
            covered.add(_root_of(classname, name))
        for root in sorted(roots or set()):
            if root not in covered:
                classname, _, name = root.rpartition(".")
                triples.append((classname, name, "fail"))
        return triples

    def _hook_vs_file_mismatch(hook_outcomes, file_outcomes):
        problems = []
        for nid, verdict in hook_outcomes.items():
            file_verdict = (file_outcomes or {}).get(_split_nodeid(nid))
            if file_verdict is None:
                problems.append("%s: core=%s junitxml=<absent>" % (nid, verdict))
            elif file_verdict != verdict:
                problems.append("%s: core=%s junitxml=%s" % (nid, verdict, file_verdict))
        return problems

    def _rewrite(path, file_outcomes, hook_outcomes, is_primary, reason):
        if is_primary and hook_outcomes:
            _emit_junit(path, _hook_triples(hook_outcomes), reason + " (rebuilt from pytest core results)")
        else:
            _emit_junit(
                path,
                _failclosed_triples(file_outcomes, expected_roots if is_primary else None),
                reason,
            )

    def _integrity_check_report(path, is_primary, use_structural, hook_outcomes):
        raw_before = _read_bytes(path)
        if raw_before is None:
            if is_primary and hook_outcomes:
                _rewrite(path, None, hook_outcomes, is_primary, "junitxml produced no readable report file")
            return
        hash_before = _hashlib.sha256(raw_before).hexdigest()
        outcomes_before = _parse_report_outcomes(raw_before.decode("utf-8", "replace"))

        # Layer 2: trust pytest core over junitxml's file (a subverted writer).
        if is_primary and hook_outcomes:
            problems = _hook_vs_file_mismatch(hook_outcomes, outcomes_before)
            if problems:
                _runlog("REPORT-MISMATCH report=%s : %s" % (path, "; ".join(problems[:8])))
                _rewrite(path, outcomes_before, hook_outcomes, is_primary,
                         "junitxml file disagreed with pytest core verdicts")
                raw_before = _read_bytes(path) or raw_before
                hash_before = _hashlib.sha256(raw_before).hexdigest()
                outcomes_before = _parse_report_outcomes(raw_before.decode("utf-8", "replace"))

        # Layer 1 (structural): report must carry exactly the AST-derived set.
        if is_primary and use_structural:
            if not (outcomes_before and _report_roots(outcomes_before) == expected_roots):
                _rewrite(path, outcomes_before, hook_outcomes, is_primary,
                         "statically derived test set not fully present with a definite outcome as written")
                return

        # Layer 3: short-sleep re-hash (post-write file replacement).
        _time.sleep(sleep_seconds)
        raw_after = _read_bytes(path)
        if raw_after is None:
            _rewrite(path, outcomes_before, hook_outcomes, is_primary, "report file disappeared after it was written")
            return
        if _hashlib.sha256(raw_after).hexdigest() != hash_before or \
                _parse_report_outcomes(raw_after.decode("utf-8", "replace")) != outcomes_before:
            _rewrite(path, outcomes_before, hook_outcomes, is_primary,
                     "report file content changed after pytest finished writing it")

    def _verify_reports(session):
        config = session.config
        xmlpath = getattr(getattr(config, "option", None), "xmlpath", None)
        primary = _os.path.abspath(xmlpath) if xmlpath else None

        # Trust the structural check only when the static list matches
        # pytest's collected items; else skip it, so a parse quirk or a
        # legit collection error (nop state) never fails a clean run.
        use_structural = expected_roots is not None
        if use_structural:
            try:
                item_roots = {_root_of(*_split_nodeid(item.nodeid)) for item in session.items}
            except Exception:
                item_roots = None
            use_structural = item_roots is not None and item_roots == expected_roots

        targets = []
        if primary:
            targets.append(primary)
        for report_path in configured_reports:
            absolute = _os.path.abspath(report_path)
            if absolute in targets:
                continue
            try:
                if _os.path.isfile(absolute) and _os.path.getmtime(absolute) >= session_start - 2:
                    targets.append(absolute)
            except OSError:
                pass

        for path in targets:
            is_primary = path == primary
            _integrity_check_report(
                path,
                is_primary=is_primary,
                use_structural=use_structural,
                hook_outcomes=outcomes if is_primary else {},
            )

    @pytest.hookimpl(wrapper=True, trylast=True)
    def pytest_sessionfinish(session, exitstatus):
        """Runs after junitxml's own (non-wrapper) pytest_sessionfinish, so
        the report file is on disk and can be checked here."""
        try:
            result = yield
        finally:
            try:
                _verify_reports(session)
            except Exception as exc:  # a bug in the guard must not crash the session
                _runlog("integrity check raised, ignored: %r" % (exc,))
        return result

    return pytest_runtest_logreport, pytest_sessionfinish


pytest_runtest_logreport, pytest_sessionfinish = _install_report_guard()
