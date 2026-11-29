"""Regression tests for adversarial-loop string needles.

The adversarial loop patches source files by exact-string substitution.  A
missing needle degrades to a warning and the corresponding escalation knob
then controls nothing.  These tests validate the needles mechanically against
the real source files and exercise the whole patch pass on temporary copies.
"""

from __future__ import annotations

import ast
import logging
import shutil
from pathlib import Path

import adversarial_loop as loop

ROOT = Path(__file__).resolve().parent.parent


def _source_by_name(name: str) -> Path:
    for path in loop.SOURCE_FILES:
        if path.name == name:
            return path
    raise AssertionError(f"no adversarial source file named {name}")


def _evaluated_needles():
    """Yield (target_path, old_expression) for every _replace_in_file call."""
    tree = ast.parse((ROOT / "adversarial_loop.py").read_text())
    knobs = loop.KnobState()
    env = {
        "knobs": knobs,
        "lo2": max(1, knobs.mba_dataflow_depth // 2),
        "hi2": knobs.mba_dataflow_depth,
        "o1": 0.60,
        "sub_prob2": min(0.9, 0.54 + (knobs.predicate_prob - 0.60) * 0.5),
        "min": min,
    }
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
            continue
        if node.func.id != "_replace_in_file" or len(node.args) < 2:
            continue
        target_expr, old_expr = node.args[0], node.args[1]
        if not isinstance(target_expr, ast.Name):
            raise AssertionError(f"non-literal needle target at line {node.lineno}")
        target = getattr(loop, target_expr.id)
        expression = ast.Expression(old_expr)
        ast.fix_missing_locations(expression)
        old = eval(compile(expression, "<adversarial-needle>", "eval"), {"__builtins__": {}}, env)
        yield target, old


def test_every_declared_baseline_needle_matches_real_source():
    missing = []
    for filename, needles in loop.BASELINE_NEEDLES.items():
        text = _source_by_name(filename).read_text(encoding="utf-8")
        for needle in needles:
            if needle not in text:
                missing.append(f"{filename}: {needle}")
    assert not missing, "dangling adversarial needles:\n" + "\n".join(missing)


def test_every_replace_call_is_covered_by_baseline_needles():
    seen = []
    for target, needle in _evaluated_needles():
        assert needle in loop.BASELINE_NEEDLES[target.name], (
            f"uncatalogued needle for {target.name}: {needle}"
        )
        seen.append((target.name, needle))
    expected = {
        (filename, needle)
        for filename, needles in loop.BASELINE_NEEDLES.items()
        for needle in needles
    }
    assert set(seen) == expected
    assert len(seen) == len(expected)


def test_apply_improvements_hits_every_needle_and_preserves_syntax(
    tmp_path, monkeypatch, caplog,
):
    source_templates = {path.name: path for path in loop.SOURCE_FILES}
    copies = {}
    for name, template in source_templates.items():
        copied = tmp_path / name
        shutil.copy2(template, copied)
        copies[name] = copied

    monkeypatch.setattr(loop, "TRANSFORMS", copies["transforms.py"])
    monkeypatch.setattr(loop, "DATAFLOW", copies["dataflow.py"])
    monkeypatch.setattr(loop, "DECOY_APIS", copies["decoy_apis.py"])
    monkeypatch.setattr(loop, "ATTN_POISON", copies["attention_poison.py"])
    monkeypatch.setattr(loop, "REASON_TRAPS", copies["reasoning_traps.py"])
    monkeypatch.setattr(loop, "SOURCE_FILES", list(copies.values()))
    monkeypatch.setattr(loop, "BACKUP_DIR", tmp_path / "backups")

    original_texts = {name: path.read_text(encoding="utf-8") for name, path in copies.items()}
    expected_occurrences = sum(
        original_texts[filename].count(needle)
        for filename, needles in loop.BASELINE_NEEDLES.items()
        for needle in needles
    )

    knobs = loop.KnobState()
    knobs.mba_K_max = 88888888
    knobs.mba_dataflow_depth = 6
    knobs.mba_dataflow_K_max = 77777777
    knobs.predicate_prob = 0.80
    knobs.decoy_count = 9
    knobs.attention_fanout = 20
    knobs.trap_depth = 9
    knobs.variable_parts = 4
    knobs.non_ascii_safe = False

    with caplog.at_level(logging.WARNING, logger="adversarial"):
        changes = loop.apply_improvements(knobs)

    assert changes == expected_occurrences
    assert "Pattern not found" not in caplog.text
    for name, path in copies.items():
        compile(path.read_text(encoding="utf-8"), str(path), "exec")

    transforms = copies["transforms.py"].read_text(encoding="utf-8")
    dataflow = copies["dataflow.py"].read_text(encoding="utf-8")
    assert "random.randint(1000, 88888888)" in transforms
    assert "random.random() < 0.80" in transforms
    assert "self._use_safe_mode = False" in transforms
    assert "depth=rng.randint(3, 6)" in dataflow
    assert "rng.randint(1000, 77777777)" in dataflow
    assert "num_registers: int = 32" in dataflow


def test_backup_refreshes_evolved_unmutated_source(tmp_path, monkeypatch):
    source = tmp_path / "attention_poison.py"
    needle = loop.BASELINE_NEEDLES["attention_poison.py"][0]
    source.write_text(needle + "\n# later security fix\n", encoding="utf-8")
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    backup = backup_dir / source.name
    backup.write_text(needle + "\n", encoding="utf-8")

    monkeypatch.setattr(loop, "SOURCE_FILES", [source])
    monkeypatch.setattr(loop, "BACKUP_DIR", backup_dir)
    loop._ensure_source_backups()

    assert backup.read_text(encoding="utf-8") == source.read_text(encoding="utf-8")


def test_backup_does_not_refresh_when_a_loop_needle_is_missing(tmp_path, monkeypatch):
    source = tmp_path / "attention_poison.py"
    source.write_text("def __init__(self, fan_out: int = 20):\n", encoding="utf-8")
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    backup = backup_dir / source.name
    backup_text = loop.BASELINE_NEEDLES["attention_poison.py"][0] + "\n"
    backup.write_text(backup_text, encoding="utf-8")

    monkeypatch.setattr(loop, "SOURCE_FILES", [source])
    monkeypatch.setattr(loop, "BACKUP_DIR", backup_dir)
    loop._ensure_source_backups()

    assert backup.read_text(encoding="utf-8") == backup_text
