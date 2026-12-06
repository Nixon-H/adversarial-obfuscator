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

def test_1207_redactor_oversize_reported():
    src = open(ROOT + "/re-bench/tools/redact_benchmark_credentials.py", encoding="utf-8").read()
    assert "oversize_files_skipped" in src and "oversize_skipped_paths" in src, \
        "silent skipping left large files unredacted and invisible (LA-1207)"


def test_1196_runtime_smoke_validation():
    src = open(ROOT + "/re-bench/tools/build_absolute.py", encoding="utf-8").read()
    assert "runtime_smoke" in src, \
        "artifacts entered authoritative evidence without runtime validation (LA-1196)"
    assert "smoke={'ran'" in src or 'smoke={"ran"' in src or "smoke={" in src


def test_positive_control_build_compiles():
    compile(open(ROOT + "/re-bench/tools/redact_benchmark_credentials.py").read(), 'r', 'exec')
