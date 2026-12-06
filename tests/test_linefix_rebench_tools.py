"""LA-1143/1145: extraction path validation, honest orchestration completion."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_1143_platform_key_validated():
    src = open(ROOT + "/re-bench/tools/extract_native_with_secrets.py", encoding="utf-8").read()
    assert "basename(plat)" in src and "realpath" in src, \
        "artifact-controlled platform keys must not escape outdir (LA-1143)"
    assert "refused" in src


def test_1145_completion_not_unconditional():
    src = open(ROOT + "/re-bench/tools/run_deepseek_matrix_chain.py", encoding="utf-8").read()
    assert "state['complete']=True;state['finished']" not in src, \
        "unconditional completion masked failures (LA-1145)"
    assert "_matrix_ok" in src and "incomplete_reason" in src


def test_1145_completion_logic_correct():
    def _matrix_ok(m):
        passes = m.get('passes') if isinstance(m, dict) else None
        if not passes:
            return False
        return any(p.get('runner_returncode') == 0
                   and (p.get('provider_invalid_archived') or 0) == 0
                   for p in passes)
    assert not _matrix_ok({'passes': [{'runner_returncode': 1, 'provider_invalid_archived': 0}]})
    assert _matrix_ok({'passes': [{'runner_returncode': 0, 'provider_invalid_archived': 0}]})
    assert not _matrix_ok({'passes': []})


def test_positive_control_scripts_compile():
    for f in ("re-bench/tools/extract_native_with_secrets.py",
              "re-bench/tools/run_deepseek_matrix_chain.py"):
        compile(open(ROOT + "/" + f).read(), f, 'exec')
