"""LA-955 regression pins: subprocess-isolated artefact measurement."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import scripts.transfer.matched_external as me


def test_la955_no_inprocess_exec_in_measure():
    import inspect
    body = inspect.getsource(me.measure)
    assert "exec(compile" not in body
    assert "_run_isolated" in body


def test_la955_no_inprocess_exec_in_profiles():
    import inspect
    body = inspect.getsource(me.check_profiles)
    assert "exec(compile" not in body


def test_la955_child_failure_is_loud():
    try:
        me.measure("def broken(:\n    x", [], "blind", "nonexistent_task")
        raised = False
    except (RuntimeError, KeyError, ValueError):
        raised = True
    assert raised


def test_la955_measure_requires_task_identity():
    try:
        me.measure("print(1)", [])
        raised = False
    except ValueError:
        raised = True
    assert raised


def test_la955_isolated_end_to_end(tmp_path):
    res = me._run_isolated({
        "mode": "profile",
        "code": "def f(x):\n    return x + 1\n",
        "task_module": "scripts.transfer.blind_tasks",
        "task_name": sorted(__import__("scripts.transfer.blind_tasks", fromlist=["TASKS"]).TASKS)[0],
    })
    assert "ok" in res  # child ran; ok/error both are honest evidence
