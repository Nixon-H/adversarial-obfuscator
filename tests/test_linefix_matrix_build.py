"""LA-1184/1194: matrix completion honesty, build-output redaction."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_1184_completion_derived():
    src = open(ROOT + "/re-bench/tools/run_profile_matrix.py", encoding="utf-8").read()
    assert "state['complete']=True" not in src.replace(" = ", "="), \
        "unconditional completion inflated by errors (LA-1184)"
    assert "_job_completed" in src and "incomplete_reason" in src


def test_1184_executor_errors_not_completions():
    src = open(ROOT + "/re-bench/tools/run_profile_matrix.py", encoding="utf-8").read()
    assert "executor_error" in src and "jobs_completed_genuine" in src


def test_1194_output_redacted_before_write():
    src = open(ROOT + "/re-bench/tools/build_absolute.py", encoding="utf-8").read()
    assert "_redact_build_output" in src, \
        "raw build output preserved secrets before any scan (LA-1194)"
    assert src.count("_redact_build_output(") >= 5, \
        "all four write sites must redact"
    assert "write_text(p.stdout)" not in src and "write_text(p.stderr)" not in src


def test_positive_control_scripts_compile():
    for f in ("re-bench/tools/run_profile_matrix.py", "re-bench/tools/build_absolute.py"):
        compile(open(ROOT + "/" + f).read(), f, 'exec')

def test_1207_oversize_files_streamed_not_skipped(tmp_path):
    src = open(ROOT + "/re-bench/tools/redact_benchmark_credentials.py", encoding="utf-8").read()
    # LA-1207's hardened contract is stronger than reporting skipped files:
    # oversize evidence is redacted through a bounded-memory streaming path
    # and accounted as streamed.  A skip counter would mean the old silent
    # coverage gap had been reintroduced.
    assert "redact_large_file" in src
    assert "large_files_streamed" in src
    assert "oversize_files_skipped" not in src
    assert "oversize_skipped_paths" not in src

    # Behavioral positive control of the same streaming implementation (the
    # size branch itself is pinned statically above; mmap streaming must not
    # depend on the input being small).
    import sys
    sys.path.insert(0, ROOT + "/re-bench/tools")
    import redact_benchmark_credentials as redactor
    secret = "unit-test-credential-value-32-bytes"
    rx, mapping = redactor.compile_secret_matcher([("UNIT_TEST_KEY", secret)])
    target = tmp_path / "large-evidence.log"
    target.write_bytes(b"prefix\n" + secret.encode() + b"\nsuffix\n")
    stats = {"files_changed": 0, "replacements": {}, "changed_files": []}
    redactor.redact_large_file(target, rx, mapping, frozenset(), stats)
    data = target.read_bytes()
    assert secret.encode() not in data
    assert b"<redacted-env-UNIT_TEST_KEY>" in data
    assert stats["files_changed"] == 1
    assert stats["replacements"]["UNIT_TEST_KEY"] == 1


def test_1196_runtime_smoke_validation():
    src = open(ROOT + "/re-bench/tools/build_absolute.py", encoding="utf-8").read()
    assert "runtime_smoke" in src, \
        "artifacts entered authoritative evidence without runtime validation (LA-1196)"
    assert "smoke={'ran'" in src or 'smoke={"ran"' in src or "smoke={" in src


def test_positive_control_build_compiles():
    compile(open(ROOT + "/re-bench/tools/redact_benchmark_credentials.py").read(), 'r', 'exec')
