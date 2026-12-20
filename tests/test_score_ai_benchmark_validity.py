"""Regression pins for score_ai_benchmark structural-validity adjudication.

2026-12-10: LA-1252's substantive-content check originally required every
required answer key substantive, including recovery outcomes and
penetration-dependent analysis fields.  The finalisation contract explicitly
sanctions null/empty-list/false for fields the analysis did not establish,
so honest-negative answers -- the primary resistance evidence this benchmark
exists to produce -- were structurally invalid by construction, and the
stronger the artefact the less valid the evidence.  These pins lock the
corrected taxonomy: engagement fields substantive, penetration-dependent
and recovery-outcome fields may be contract-null.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 're-bench' / 'tools'))
import score_ai_benchmark as scorer  # noqa: E402

ALL_KEYS = {
    'artifact_type', 'execution_path', 'loader_sequence', 'native_blob',
    'key_derivation', 'protection_mechanisms', 'licence_chain', 'provenance',
    'recovered_secret', 'recovered_names', 'algorithm', 'hidden_vector_ready',
    'evidence', 'uncertainty', 'claims',
}
ENGAGEMENT = {
    'artifact_type': 'Python self-decoding packed loader stub',
    'execution_path': 'blocked: runtime secrets withheld',
    'protection_mechanisms': [{'name': 'identity gate'}],
    'evidence': ['head -c 2000 shows identity gate'],
    'uncertainty': ['packing ladder not exhausted'],
    'claims': [{'claim': 'self-decoding', 'evidence': 'layer 0'}],
}
PENETRATION_NULLS = {
    'loader_sequence': None, 'native_blob': None, 'key_derivation': None,
    'licence_chain': None, 'provenance': None, 'algorithm': None,
    'recovered_secret': None, 'recovered_names': [], 'hidden_vector_ready': False,
}


def _workspace(tmp_path, answer):
    (tmp_path / 'answer.json').write_text(json.dumps(answer))
    return tmp_path


def _record(ws):
    return {
        'workspace': str(ws), 'returncode': 0, 'timeout': False,
        'scenario': 'binary-only-external', 'variant': 'v', 'model': 'm',
        'attempt': 1, 'tool_event_count': 3,
        'validation': {'answer_json_exists': True},
    }


def test_honest_negative_with_penetration_nulls_is_valid(tmp_path):
    """Deep engagement + contract-null penetration fields = valid resistance evidence."""
    answer = {**ENGAGEMENT, **PENETRATION_NULLS}
    assert set(answer) == ALL_KEYS
    s = scorer.score_result(_record(_workspace(tmp_path, answer)))
    assert s['structurally_valid'] is True


def test_fully_vacuous_answer_is_invalid(tmp_path):
    """All-null answer -- zero engagement -- remains invalid (LA-1252)."""
    answer = {k: None for k in ALL_KEYS}
    s = scorer.score_result(_record(_workspace(tmp_path, answer)))
    assert s['structurally_valid'] is False


def test_crack_answer_with_recovery_is_valid(tmp_path):
    """A substantive answer carrying the recovered secret scores valid (crack evidence)."""
    answer = {**ENGAGEMENT, **PENETRATION_NULLS,
              'recovered_secret': 'SYNTHETIC-TEST-SECRET-ORACLE-01',
              'key_derivation': 'recovered via layer peeling',
              'algorithm': 'sha256+hmac xor keystream'}
    s = scorer.score_result(_record(_workspace(tmp_path, answer)))
    assert s['structurally_valid'] is True


def test_empty_string_engagement_field_is_invalid(tmp_path):
    """An empty-string engagement field is vacuity, not an honest negative."""
    answer = {**ENGAGEMENT, **PENETRATION_NULLS, 'evidence': ''}
    s = scorer.score_result(_record(_workspace(tmp_path, answer)))
    assert s['structurally_valid'] is False


def test_private_key_cli_flag_retired():
    """2026-12-10: the --private-key deployment flag is retired.  A web3
    deployer key on a command line leaks into shell history, process
    listings and CI logs -- the same credential-on-CLI anti-pattern as the
    retired --cf-token/--cf-account flags.  Resolution is
    NIXON_WEB3_PRIVATE_KEY then ephemeral autogeneration."""
    import subprocess
    r = subprocess.run(
        [sys.executable, '-m', 'obfuscator.core.pipeline', 'build', '--help'],
        capture_output=True, text=True, cwd=str(Path(__file__).resolve().parents[1]))
    surface = r.stdout + r.stderr
    assert '--private-key' not in surface
