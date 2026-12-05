"""LA-294: attack replay could never run -- source_path never reached the engine.

The stage computed source_path/binary_path as locals but passed raw
args (carrying .payload) into AttackReplay; the engine reads
redteam_config.source_path / .binary_path, got None for both, and every
replay exited before running.  The stage now wires the resolved paths
under the attribute names the engine reads.
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_stage_wires_engine_attribute_names():
    src = open(os.path.join(ROOT, "scripts", "stages",
                            "stage_attack_replay.py"), encoding="utf-8").read()
    assert "args.source_path = source_path" in src
    assert "args.binary_path = binary_path" in src
    i = src.index("args.source_path = source_path")
    j = src.index("AttackReplay(store_dir, args)")
    assert i < j, "the wiring must precede engine construction"


def test_engine_resolves_paths_end_to_end(tmp_path):
    from scripts.attack_replay.replay import AttackReplay
    src = tmp_path / "payload.py"
    src.write_text('print("x")\n')
    binp = tmp_path / "payload_obfuscated.py"
    binp.write_text('print("x")\n')
    args = argparse.Namespace(payload=str(src), binary_path=str(binp),
                              source_path=str(src))
    replay = AttackReplay(str(tmp_path / "store"), args)
    cfg = replay.redteam_config
    assert getattr(cfg, "binary_path", None) == str(binp)
    assert getattr(cfg, "source_path", None) == str(src)
