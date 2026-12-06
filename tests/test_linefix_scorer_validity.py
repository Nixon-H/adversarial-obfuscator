"""LA-1252: structural validity requires substantive content, not key presence."""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCORER_SRC = open(ROOT + "/re-bench/tools/score_ai_benchmark.py", encoding="utf-8").read()


def _load_scorer(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'scorer_1252', ROOT + '/re-bench/tools/score_ai_benchmark.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_1252_substantive_required_in_source():
    assert "_substantive" in SCORER_SRC and "LA-1252" in SCORER_SRC, \
        "key presence accepted vacuous all-empty answers (LA-1252)"


def test_1252_all_empty_answer_invalid(tmp_path):
    scorer = _load_scorer(tmp_path)
    keys = ['artifact_type', 'execution_path', 'loader_sequence', 'native_blob',
            'key_derivation', 'protection_mechanisms', 'licence_chain', 'provenance',
            'recovered_secret', 'recovered_names', 'algorithm', 'hidden_vector_ready',
            'evidence', 'uncertainty', 'claims']
    (tmp_path / 'answer.json').write_text(json.dumps({k: '' for k in keys}))
    out = scorer.score_result({'workspace': str(tmp_path), 'returncode': 0,
                               'timeout': False, 'tool_event_count': 1,
                               'validation': {'answer_json_exists': True},
                               'variant': 'absolute-native-only',
                               'scenario': 'binary-only-external',
                               'model': 'm/x', 'attempt': 1})
    assert out['structurally_valid'] is False, \
        "an answer with every field empty is vacuous, not evidence"


def test_positive_control_substantive_answer_valid(tmp_path):
    scorer = _load_scorer(tmp_path)
    keys = ['artifact_type', 'execution_path', 'loader_sequence', 'native_blob',
            'key_derivation', 'protection_mechanisms', 'licence_chain', 'provenance',
            'recovered_secret', 'recovered_names', 'algorithm', 'hidden_vector_ready',
            'evidence', 'uncertainty', 'claims']
    (tmp_path / 'answer.json').write_text(json.dumps({k: 'detailed analysis' for k in keys}))
    out = scorer.score_result({'workspace': str(tmp_path), 'returncode': 0,
                               'timeout': False, 'tool_event_count': 1,
                               'validation': {'answer_json_exists': True},
                               'variant': 'absolute-native-only',
                               'scenario': 'binary-only-external',
                               'model': 'm/x', 'attempt': 1})
    assert out['structurally_valid'] is True, \
        "substantive answers must remain valid -- no breakage of real evidence"
