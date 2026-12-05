"""LA-045 regression pins: the watermark CLI must round-trip faithfully —
load_ir must not corrupt input IR, ECC metadata must flow gen->embed."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import ast
import re
import subprocess
import tempfile


def _env():
    env = dict(os.environ)
    env['PYTHONPATH'] = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    return env


def _root():
    return os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


def test_load_ir_round_trip_byte_exact():
    """The core corruption defect: loading and re-emitting IR must preserve
    instructions byte-exactly — the pre-fix parser NOP'd them out."""
    from irgen.compile import IrCompiler, ir_module_to_text
    from irgen.watermark import load_ir
    module = IrCompiler("wm").compile(ast.parse(
        "def f(x):\n    if x > 1:\n        return x\n    return x + 1\n"))
    text = ir_module_to_text(module)
    with tempfile.NamedTemporaryFile(mode='w', suffix='.ir', delete=False) as tf:
        tf.write(text)
        path = tf.name
    try:
        rt = ir_module_to_text(load_ir(path))
    finally:
        os.unlink(path)
    assert rt == text


def test_load_ir_preserves_signatures():
    from irgen.compile import IrCompiler, ir_module_to_text
    from irgen.watermark import load_ir
    module = IrCompiler("wm").compile(ast.parse("def g(x, y):\n    return x + y\n"))
    text = ir_module_to_text(module)
    with tempfile.NamedTemporaryFile(mode='w', suffix='.ir', delete=False) as tf:
        tf.write(text)
        path = tf.name
    try:
        rt = ir_module_to_text(load_ir(path))
    finally:
        os.unlink(path)
    assert "%x: i32" in rt and "-> i32" in rt


def test_cli_entry_point_live():
    """python -m irgen.watermark must actually execute main()."""
    with tempfile.TemporaryDirectory() as td:
        in_path = os.path.join(td, 'in.ir')
        out_path = os.path.join(td, 'out.ir')
        with open(in_path, 'w') as f:
            f.write('module @t\n  func @f() -> i32 {\n    entry:\n      ret i32 7\n  }\n')
        e = subprocess.run(
            [sys.executable, '-m', 'irgen.watermark', 'embed',
             in_path, '-o', out_path, '--watermark', 'abcd'],
            capture_output=True, text=True, env=_env(), cwd=_root())
        assert e.returncode == 0, e.stderr[-200:]
        assert os.path.exists(out_path), "embed produced no output — CLI inert"


def test_embedded_output_preserves_original_instructions():
    """The embedded artifact must still contain the original function's
    instructions — not NOP-filled corruption."""
    with tempfile.TemporaryDirectory() as td:
        in_path = os.path.join(td, 'in.ir')
        out_path = os.path.join(td, 'out.ir')
        with open(in_path, 'w') as f:
            f.write('module @t\n  func @f() -> i32 {\n    entry:\n      ret i32 7\n  }\n')
        subprocess.run(
            [sys.executable, '-m', 'irgen.watermark', 'embed',
             in_path, '-o', out_path, '--watermark', 'abcd'],
            check=True, capture_output=True, env=_env(), cwd=_root())
        content = open(out_path).read()
        assert 'ret i32 7' in content, "original terminator lost — input IR corrupted"


def test_gen_embed_detect_ecc_round_trip():
    """The advertised workflow with error correction end-to-end."""
    with tempfile.TemporaryDirectory() as td:
        g = subprocess.run(
            [sys.executable, '-m', 'irgen.watermark', 'gen',
             '--customer-id', '0102', '--build-id', 'aabb'],
            capture_output=True, text=True, env=_env(), cwd=_root())
        assert g.returncode == 0, g.stderr[-200:]
        wm_hex = re.search(r'Watermark: ([0-9a-f]+)', g.stdout)
        meta_json = re.search(r'Metadata JSON: (\{.*\})', g.stdout)
        assert wm_hex and meta_json, "gen must emit watermark hex and metadata JSON"
        in_path = os.path.join(td, 'in.ir')
        out_path = os.path.join(td, 'out.ir')
        with open(in_path, 'w') as f:
            f.write('module @t\n  func @f() -> i32 {\n    entry:\n      ret i32 7\n  }\n')
        meta_path = os.path.join(td, 'meta.json')
        with open(meta_path, 'w') as f:
            f.write(meta_json.group(1))
        subprocess.run(
            [sys.executable, '-m', 'irgen.watermark', 'embed',
             in_path, '-o', out_path, '--watermark', wm_hex.group(1),
             '--metadata', '@' + meta_path],
            check=True, capture_output=True, env=_env(), cwd=_root())
        seed = re.search(r'"build_seed":\s*"([0-9a-f]+)"', meta_json.group(1))
        seed_hex = seed.group(1) if seed else '00' * 16
        d = subprocess.run(
            [sys.executable, '-m', 'irgen.watermark', 'detect',
             out_path, '--seed', seed_hex],
            capture_output=True, text=True, env=_env(), cwd=_root())
        assert 'Detected watermark' in d.stdout
