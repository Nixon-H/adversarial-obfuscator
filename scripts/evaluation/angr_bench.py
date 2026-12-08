import os
import sys

try:
    import angr
    HAS_ANGR = True
except ImportError:
    HAS_ANGR = False


class AngrSimulator:
    def simulate(self, complexity_metrics: dict) -> dict:
        cfg_blocks = complexity_metrics.get('protected_blocks', 0)
        if isinstance(cfg_blocks, dict):
            cfg_blocks = cfg_blocks.get('protected_blocks', 0)
        mba_depth = complexity_metrics.get('protected_mba_depth', 0)
        if isinstance(complexity_metrics.get('symbolic_resistance'), dict):
            mba_depth = complexity_metrics['symbolic_resistance'].get('protected_mba_depth', mba_depth)
            cfg_blocks = complexity_metrics['symbolic_resistance'].get('protected_blocks', cfg_blocks)
        opaque_preds = complexity_metrics.get('protected_opaque_predicates', 0)
        if isinstance(complexity_metrics.get('symbolic_resistance'), dict):
            opaque_preds = complexity_metrics['symbolic_resistance'].get('protected_opaque_predicates', opaque_preds)

        # The public keys are attacker-recovery rates.  Keep the scored
        # ladder itself in resistance units (zero protection -> no resistance)
        # and invert exactly once at the recovery-key boundary; publishing the
        # resistance value directly made more protection look like a more
        # successful attack.
        bb = 100 - self._score_component(cfg_blocks, 50, 1.5)
        pe = 100 - self._score_component(opaque_preds, 20, 2.0)
        cfg = 100 - self._score_component(mba_depth, 5, 3.0)

        return {
            'bb_recovery': bb,
            'path_exploration': pe,
            'cfg_accuracy': cfg,
        }

    def _score_component(self, value: int, threshold: int, slope: float) -> int:
        """Internal resistance estimate (higher = harder for the attacker)
        as a monotone increasing function of measured protection evidence.

        LA-489/LA-semantic reconciliation: this ladder is deliberately in
        resistance units, so zero measured protection yields near-zero
        resistance.  ``simulate`` complements it at the public boundary
        because keys such as ``bb_recovery`` describe attacker success.
        """
        if value <= 0:
            return 5
        if value <= threshold // 4:
            return 25
        if value <= threshold // 2:
            return 50
        if value <= threshold:
            return 70
        ratio = value / threshold
        score = 70 + int(min(ratio - 1.0, 1.0) * slope * 17)
        return min(95, score)

    def composite_score(self, scores: dict) -> float:
        """Composite RESISTANCE estimate for angr_resistance_score.

        The inputs are attacker-recovery percentages; averaging them directly
        and publishing the result as resistance inverted the security signal.
        Complement the weighted recovery mean at this boundary instead.
        """
        recovery = (
            scores['bb_recovery'] * 0.35
            + scores['path_exploration'] * 0.35
            + scores['cfg_accuracy'] * 0.30
        )
        return round(100.0 - recovery, 2)


class AngrBenchmark:
    def __init__(self):
        self.simulator = AngrSimulator()
        self._angr_available = HAS_ANGR

    def run(self, artifact_path: str) -> dict:
        complexity = self._extract_complexity(artifact_path)
        if self._angr_available:
            try:
                return self._run_angr_real(artifact_path)
            except Exception:
                pass
        scores = self.simulator.simulate(complexity)
        scores['angr_resistance_score'] = self.simulator.composite_score(scores)
        scores['tool'] = 'simulator'
        return scores

    def _run_angr_real(self, path: str) -> dict:
        proj = angr.Project(path, auto_load_libs=False)
        cfg = proj.analyses.CFGFast()
        blocks_resolved = len(cfg.model.nodes())
        try:
            state = proj.factory.entry_state()
            simgr = proj.factory.simulation_manager(state)
            simgr.explore(find=None, avoid=None, num_find=5)
            paths_explored = len(simgr.active) + len(simgr.deadended)
        except Exception:
            paths_explored = 0
        timeouts = 0
        # LA-490: the pre-fix divided blocks_resolved by itself
        # -- bb_recovery was
        # tautologically 100% for every artifact.  No ground-truth block
        # count exists for a stripped binary, so an honest recovery
        # percentage is not computable; what IS measurable is the
        # relationship between the CFG and the exploration: how much of
        # the resolved graph the explorer reached, and how much of the
        # binary remains entirely unvisited.
        try:
            len(cfg.model.functions())  # probe CFG completeness
        except Exception:
            pass
        # exploration coverage: paths per block -- dense exploration of a
        # small CFG is weak resistance evidence; sparse coverage of a large
        # one is strong.  This is a real ratio of measured quantities.
        coverage_ratio = paths_explored / max(blocks_resolved, 1)
        bb_recovery = None  # honest: not computable without ground truth
        path_exploration = min(100, int(coverage_ratio * 100))
        cfg_accuracy = None
        # resistance composite: inverse exploration coverage -- high
        # coverage means the tool walked everything (low resistance)
        composite = round(max(0, 100 - min(100, int(coverage_ratio * 100))), 2)
        return {
            'bb_recovery': bb_recovery,
            'path_exploration': path_exploration,
            'cfg_accuracy': cfg_accuracy,
            'angr_resistance_score': composite,
            'blocks_resolved': blocks_resolved,
            'paths_explored': paths_explored,
            'timeouts': timeouts,
            'tool': 'angr',
        }

    @staticmethod
    def _extract_complexity(path: str) -> dict:
        """LA-489: the pre-fix extraction recorded only file_size, so every
        protection signal the simulator consumes was zero -- and the
        simulator's zero branch returned 95% resistance for EVERY artifact,
        including trivially unprotected ones.  Extract the real signals:
        obfuscation vocabulary density, non-ASCII identifier mass, and
        byte entropy -- measurable properties of the actual artifact."""
        metrics = {}
        if path and os.path.isfile(path):
            try:
                with open(path, 'rb') as f:
                    data = f.read()
                metrics['file_size'] = len(data)
                text = data.decode('utf-8', errors='ignore')
                # measurable obfuscation signals
                metrics['lambda_density'] = text.count('lambda')
                metrics['xor_markers'] = text.count('^ 0x') + text.count('xor')
                metrics['opaque_markers'] = text.count('opaque') + text.count('_nX')
                metrics['non_ascii_mass'] = sum(1 for c in text if ord(c) > 127)
                metrics['exec_wrapping'] = sum(text.count(t) for t in
                                               ('exec(', 'compile(', 'marshal', 'base64', 'zlib'))
                import math
                if data:
                    freq = [0] * 256
                    for b in data[:65536]:
                        freq[b] += 1
                    n = min(len(data), 65536)
                    entropy = -sum((c / n) * math.log2(c / n) for c in freq if c)
                    metrics['byte_entropy'] = round(entropy, 3)
                # map onto the simulator's input channels honestly: these
                # are the measured protection-strength proxies
                metrics['protected_blocks'] = metrics['exec_wrapping'] * 4 + metrics['lambda_density']
                metrics['protected_opaque_predicates'] = metrics['opaque_markers'] + metrics['xor_markers'] // 4
                metrics['protected_mba_depth'] = min(10, metrics['xor_markers'] // 8)
            except (IOError, OSError) as e:
                metrics['error'] = str(e)
        return metrics


def run_angr_benchmark(artifact_path: str, verbose: bool = False) -> dict:
    """Standalone CLI entry point for angr benchmarking."""
    benchmark = AngrBenchmark()
    if verbose:
        print(f"AngrBenchmark: analyzing {artifact_path}...", file=sys.stderr)
    try:
        result = benchmark.run(artifact_path)
        if verbose:
            print(f"AngrBenchmark: score={result.get('angr_resistance_score', 'N/A')}", file=sys.stderr)
        return result
    except Exception as e:
        if verbose:
            print(f"AngrBenchmark error: {e}", file=sys.stderr)
        return {"error": str(e), "tool": "simulator", "angr_resistance_score": 0}


if __name__ == "__main__":
    import json
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <artifact_path> [--verbose]", file=sys.stderr)
        sys.exit(1)
    verbose = "--verbose" in sys.argv
    artifact_path = sys.argv[1]
    result = run_angr_benchmark(artifact_path, verbose)
    print(json.dumps(result, indent=2))
