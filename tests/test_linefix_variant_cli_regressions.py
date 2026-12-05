"""LA-043 regression pins: the variant CLI generate/select workflow must
round-trip end-to-end — generate must emit the JSON select consumes."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import json
import subprocess
import tempfile


def _env():
    env = dict(os.environ)
    env['PYTHONPATH'] = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    env['NIXON_ADVANCED_PROTECTION'] = '1'
    return env


def _root():
    return os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


def test_generate_writes_pool_json():
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, 'target.py')
        with open(src, 'w') as f:
            f.write('def compute(x):\n    return x * 2 + 1\n')
        outdir = os.path.join(td, 'out')
        os.makedirs(outdir)
        g = subprocess.run(
            [sys.executable, '-m', 'irgen.variant_pool', 'generate', src,
             '--functions', 'compute', '--output-dir', outdir],
            capture_output=True, text=True, env=_env(), cwd=_root())
        assert g.returncode == 0, g.stderr[-300:]
        pool_json = os.path.join(outdir, 'variants.json')
        assert os.path.exists(pool_json), "generate must write variants.json"
        data = json.load(open(pool_json))
        assert 'compute' in data
        assert isinstance(data['compute'], list) and len(data['compute']) > 0


def test_generate_select_round_trip():
    """The advertised end-to-end workflow."""
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, 'target.py')
        with open(src, 'w') as f:
            f.write('def compute(x):\n    return x * 2 + 1\n')
        outdir = os.path.join(td, 'out')
        os.makedirs(outdir)
        g = subprocess.run(
            [sys.executable, '-m', 'irgen.variant_pool', 'generate', src,
             '--functions', 'compute', '--output-dir', outdir],
            capture_output=True, text=True, env=_env(), cwd=_root())
        assert g.returncode == 0, g.stderr[-300:]
        seed = [l for l in g.stdout.splitlines() if 'Build seed' in l][0].split(':')[1].strip()
        pool_json = os.path.join(outdir, 'variants.json')
        s = subprocess.run(
            [sys.executable, '-m', 'irgen.variant_pool', 'select',
             '--seed', seed, pool_json],
            capture_output=True, text=True, env=_env(), cwd=_root())
        assert s.returncode == 0, s.stderr[-300:]
        selected = json.load(open(pool_json.replace('.json', '_selected.json')))
        assert 'compute' in selected
        assert 'def ' in selected['compute']


def test_pool_json_explicit_path():
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, 'target.py')
        with open(src, 'w') as f:
            f.write('def compute(x):\n    return x * 2 + 1\n')
        pj = os.path.join(td, 'custom_pool.json')
        g = subprocess.run(
            [sys.executable, '-m', 'irgen.variant_pool', 'generate', src,
             '--functions', 'compute', '--pool-json', pj],
            capture_output=True, text=True, env=_env(), cwd=_root())
        assert g.returncode == 0, g.stderr[-300:]
        assert os.path.exists(pj)
