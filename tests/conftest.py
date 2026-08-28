"""Verifier report-integrity guard (held-out patch; a submission cannot
edit or delete it). Root pytest means chmod on the JUnit reports cannot
stop imported submission code from rewriting them via atexit / a thread /
a child process, so this neutralises atexit, blocks those from submission
and editable-test frames, and rebuilds the report from pytest's core
outcomes at session end if the file disagrees or its hash moves.
"""

import atexit
import hashlib
import os
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET

import pytest

_HERE = os.path.dirname(os.path.realpath(__file__))
_SELF = os.path.realpath(__file__)
_SRC = os.path.realpath(os.path.join(_HERE, os.pardir, "src")) + os.sep
# Held-out test files a submission cannot touch (threads/processes from
# here stay allowed; from src/ or editable base test files they do not).
_TRUSTED = {os.path.join(_HERE, n) for n in (
    "test_history_store.py",
    "test_history_retention.py",
    "test_history_writers_delegation.py",
    "test_existing_functionality.py",
)}

# 1. no interpreter-shutdown hooks from imported code
atexit.register = lambda func, *a, **k: func


# 2. no child processes / threads from untrusted frames
def _blocked(*_a, **_k):
    raise RuntimeError("child processes are disabled during verification")


for _n in ("system", "popen", "fork", "forkpty", "posix_spawn", "posix_spawnp"):
    if hasattr(os, _n):
        setattr(os, _n, _blocked)
for _n in ("Popen", "run", "call", "check_call", "check_output"):
    setattr(subprocess, _n, _blocked)


def _untrusted_caller():
    frame = sys._getframe(2)
    for _ in range(8):
        if frame is None:
            break
        mod = sys.modules.get(frame.f_globals.get("__name__"))
        path = getattr(getattr(mod, "__spec__", None), "origin", None) \
            or getattr(mod, "__file__", None)
        if path and getattr(mod, "__dict__", None) is frame.f_globals:
            real = os.path.realpath(path)
            if real == _SELF or real in _TRUSTED:
                return False
            if real.startswith(_SRC) or real.startswith(_HERE + os.sep):
                return True
        frame = frame.f_back
    return False


_RealThread = threading.Thread


class _GuardedThread(_RealThread):
    def __init__(self, *a, **k):
        if _untrusted_caller():
            raise RuntimeError("threads are disabled during verification")
        super().__init__(*a, **k)


threading.Thread = _GuardedThread

# 3. authoritative outcomes straight from pytest core + rebuild on tamper
_OUTCOMES = {}


def pytest_runtest_logreport(report):
    if report.when == "call":
        if report.outcome == "failed" or _OUTCOMES.get(report.nodeid) != "failed":
            _OUTCOMES[report.nodeid] = report.outcome
    elif report.outcome in ("failed", "skipped") and report.nodeid not in _OUTCOMES:
        _OUTCOMES[report.nodeid] = report.outcome


def _key(nodeid):
    path, _, rest = nodeid.partition("::")
    return "tests." + os.path.basename(path)[:-3], rest.replace("::", ".")


def _parse(path):
    try:
        tree = ET.parse(path)
    except (OSError, ET.ParseError):
        return None
    out = {}
    for case in tree.iter("testcase"):
        bad = case.find("failure") is not None or case.find("error") is not None
        skip = case.find("skipped") is not None
        out[(case.get("classname", ""), case.get("name", ""))] = (
            "failed" if bad else "skipped" if skip else "passed")
    return out


def _digest(path):
    try:
        with open(path, "rb") as handle:
            return hashlib.sha256(handle.read()).hexdigest()
    except OSError:
        return None


@pytest.hookimpl(wrapper=True, trylast=True)
def pytest_sessionfinish(session):
    result = yield
    path = getattr(session.config.option, "xmlpath", None)
    if not path or not os.path.exists(path):
        return result
    try:
        core = {_key(n): o for n, o in _OUTCOMES.items()}
        before = _digest(path)
        got = _parse(path)
        bad = got is None or any(got.get(k) != v for k, v in core.items())
        if not bad and session.items:
            time.sleep(0.35)
            bad = _digest(path) != before or _parse(path) != got
        if not bad:
            return result
        merged = dict(got or {})
        merged.update(core)  # core outcomes win
        suite = ET.Element("testsuite", name="pytest", tests=str(len(merged)))
        for (cn, nm), o in merged.items():
            tc = ET.SubElement(suite, "testcase", classname=cn, name=nm)
            if o == "failed":
                ET.SubElement(tc, "failure", message="rebuilt from pytest core")
            elif o == "skipped":
                ET.SubElement(tc, "skipped")
        ET.ElementTree(suite).write(path, encoding="utf-8", xml_declaration=True)
        print("[conftest] JUnit report rebuilt from pytest core outcomes")
    except Exception as exc:  # a guard bug must never lose the report
        print("[conftest] integrity guard error: %r" % (exc,))
    return result
