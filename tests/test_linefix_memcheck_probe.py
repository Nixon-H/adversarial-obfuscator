"""LA-229: the emitted memory-timing probe must be input-dependent.

Pre-fix the probe computed a baseline and a workload timing, then returned
the constant False on every path -- an inert check wearing detection
clothing. The fix compares the interpreter-level wipe workload against the
machine's own bulk-allocation baseline (minimum of three trials, since
interference only inflates measurements) and reports True only when the
ratio grossly exceeds the hardware envelope.
"""
import re
from pathlib import Path as _Pth
_REPO_ROOT = _Pth(__file__).resolve().parents[1]

SRC = None


def _load():
    global SRC
    if SRC is None:
        with open(str(_REPO_ROOT) + '/obfuscator/core/sources.py') as fh:
            SRC = fh.read()
    return SRC


def _extract(src, sig):
    i = src.find(sig)
    assert i != -1, sig
    lines = src[i:].splitlines(keepends=True)
    out = [lines[0]]
    for ln in lines[1:]:
        if ln.strip() == '':
            out.append(ln)
            continue
        if not ln.startswith((' ', '\t')):
            break
        out.append(ln)
    return ''.join(out).rstrip() + '\n'


def test_probe_is_input_dependent_not_constant():
    body = _extract(_load(), 'def {FUNC_MEM}():')
    # the pre-fix shape: both exit paths return the constant False
    assert not re.search(r'return False\s*\n\s*return False', body), \
        'probe still returns constant False on all paths'
    # the verdict must derive from a ratio of measured quantities
    assert 'diff / base' in body, 'no ratio-based verdict found'
    assert re.search(r'if\s+diff\s*/\s*base\s*>\s*[\d.]+', body), \
        'ratio is not compared against a threshold'


def test_probe_uses_stable_min_of_trials_baseline():
    body = _extract(_load(), 'def {FUNC_MEM}():')
    assert 'min(base, e)' in body, 'baseline is not the interference-robust minimum'


def test_probe_verdict_flips_with_measured_timing():
    import secrets, gc as _gc
    src = _load()
    prog = (_extract(src, 'def {FUNC_WIPE}(data):') + '\n\n'
            + _extract(src, 'def {FUNC_MEM}():'))
    prog = prog.replace('{FUNC_WIPE}', 'WIPE').replace('{FUNC_MEM}', 'MEM')

    class Clock:
        def __init__(self, workload_cost):
            self.t = 1000.0
            self.calls = 0
            self.workload_cost = workload_cost

        def perf_counter(self):
            now = self.t
            self.calls += 1
            if self.calls > 6:
                self.t += self.workload_cost
            else:
                self.t += 0.0002
            return now

    verdicts = {}
    for label, cost in (('normal', 0.01), ('amplified', 30.0)):
        clock = Clock(cost)
        ns = {'_nixon_ガベージが비지': _gc, '_nixon_時間시간': clock,
              '_nixon_シークレット시크릿': secrets}
        ns = {'_nixon_ガベージ가비지': _gc, '_nixon_時間시간': clock,
              '_nixon_シークレット시크릿': secrets}
        exec(compile(prog, '<tpl>', 'exec'), ns)
        verdicts[label] = ns['MEM']()
    assert verdicts['normal'] is False, verdicts
    assert verdicts['amplified'] is True, verdicts
