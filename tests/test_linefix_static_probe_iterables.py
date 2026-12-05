"""LA-157 regression pins: static_probe materializes one-shot iterables once —
recall is exact for generators and empty input never crashes."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _artifact(tmp_path):
    art = tmp_path / "a.py"
    art.write_text("secret_token = 1\nother = 2\n")
    return str(art)


def test_generator_names_exact_recall(tmp_path):
    from obfuscator.post_build_attack import static_probe
    r = static_probe(_artifact(tmp_path),
                     names=(n for n in ["secret_token", "missing"]), markers=[])
    assert r.recall == 0.5


def test_empty_iterator_no_crash(tmp_path):
    from obfuscator.post_build_attack import static_probe
    r = static_probe(_artifact(tmp_path), names=iter([]), markers=[])
    assert r.recall == 0.0


def test_list_input_unchanged(tmp_path):
    from obfuscator.post_build_attack import static_probe
    r = static_probe(_artifact(tmp_path), names=["secret_token", "missing"], markers=[])
    assert r.recall == 0.5
