"""LA-639/640/641 regression pins: kernel-assist protection honesty."""
import sys

sys.path.insert(0, ".")
from scripts.kernel_assist.executor import KernelAssistedExecutor


def test_la639_no_exec_on_data_protection():
    src = open("scripts/kernel_assist/memory_guard.py").read()
    body = src[src.index("def protect_region"):src.index("def unprotect_region")]
    live = [l for l in body.splitlines() if l.strip() and not l.strip().startswith("#")
            and "pre-fix" not in l and '"""' not in l]
    joined = "\n".join(live)
    assert "PROT_READ | PROT_EXEC" not in joined, "data protection must never add EXEC"
    assert '"prot": "R"' in body or "PROT_READ," in joined


def test_la639_close_restores_protection():
    src = open("scripts/kernel_assist/memory_guard.py").read()
    body = src[src.index("def close"):]
    assert "restorable" in body or "restored" in body, "close must restore protected regions"
    assert "PROT_READ | PROT_WRITE" in body


def test_la641_no_rwx_allocation():
    src = open("scripts/kernel_assist/memory_guard.py").read()
    body = src[src.index("def allocate_guarded_page"):]
    body = body[:body.index("\n    def ") if "\n    def " in body else len(body)]
    live = [l for l in body.splitlines() if l.strip() and not l.strip().startswith("#")
            and "pre-fix" not in l]
    joined = "\n".join(live)
    assert "PROT_WRITE | mmap.PROT_EXEC" not in joined and "PROT_EXEC" not in joined.split("pre-fix")[0].replace("RWX", ""), \
        "guarded allocation must not be executable"


def test_la640_monitoring_provenance_recorded():
    ex = KernelAssistedExecutor()
    r = ex.execute_with_monitoring(lambda: 42, enable_memory_guard=True)
    assert r == 42, "execution result unaffected"
    p = ex.last_monitoring_provenance()
    assert p["memory_guard_requested"] is True
    assert "memory_guard_activated" in p
    assert isinstance(p["events"], list), "events collected not discarded"


def test_la640_no_discarding_lambda():
    src = open("scripts/kernel_assist/executor.py").read()
    body = src[src.index("def execute_with_monitoring"):]
    body = body[:body.index("\n    def ") if "\n    def " in body else len(body)]
    live = [l for l in body.splitlines() if l.strip() and not l.strip().startswith("#")]
    assert not any("lambda ev: None" in l for l in live), \
        "discarding callback must be gone from live code"
