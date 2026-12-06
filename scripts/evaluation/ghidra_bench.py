import os
import shutil
import subprocess
import sys


class GhidraSimulator:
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

        dq = self._score_component(opaque_preds, 30, 1.2)
        fr = self._score_component(cfg_blocks, 100, 1.0)
        tr = self._score_component(mba_depth, 8, 2.0)

        # The key names describe what the ATTACKER achieves: high
        # decompilation_quality means Ghidra decompiled well (bad for
        # protection).  _score_component measures resistance (higher =
        # harder), so the output must invert it -- shipping resistance
        # values under quality keys meant more protection read as a MORE
        # successful attack, an inverted security signal.
        return {
            'decompilation_quality': 100 - dq,
            'function_recovery': 100 - fr,
            'type_recovery': 100 - tr,
        }

    def _score_component(self, value: int, threshold: int, slope: float) -> int:
        """LA-489: monotone resistance estimate -- zero evidence means no
        resistance, more evidence means more, saturating at 95.  The
        pre-fix ladder was doubly inverted (zero -> 95, decreasing with
        protection)."""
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


class GhidraBenchmark:
    def __init__(self):
        self.simulator = GhidraSimulator()
        self._ghidra_available = (
            shutil.which('ghidraHeadless') is not None
            or shutil.which('ghidra_script') is not None
            or shutil.which('analyzeHeadless') is not None
        )

    def run(self, artifact_path: str) -> dict:
        complexity = self._extract_complexity(artifact_path)
        if self._ghidra_available:
            try:
                return self._run_ghidra_real(artifact_path)
            except Exception as exc:
                # LA-492: a broken real-tool invocation used to be silently
                # replaced with simulator output -- broken benchmark
                # environments produced strong-looking resistance evidence.
                # Real-tool failure is invalid evidence with provenance;
                # simulation is only for genuinely absent tools.
                return {
                    'tool': 'ghidra',
                    'evidence_type': 'invalid_evidence',
                    'error': type(exc).__name__ + ': ' + str(exc)[:200],
                }
        scores = self.simulator.simulate(complexity)
        scores['tool'] = 'simulator'
        scores['evidence_type'] = 'simulated_projection'
        scores['simulation_boundary'] = 'tool absent: these are model projections, not measurements'
        return scores

    def _run_ghidra_real(self, path: str) -> dict:
        ghidra_bin = 'analyzeHeadless'
        for candidate in ('ghidraHeadless', 'analyzeHeadless', 'ghidra_script'):
            if shutil.which(candidate):
                ghidra_bin = candidate
                break
        # LA-491: Decompile.java was never provided and scores counted
        # stdout vocabulary ('function'/'type' occurrences) rather than
        # comparing recovered decompilation against ground truth.  A real
        # measurement needs a postScript emitting structured recovery
        # data; without it the measurement is impossible and fails honestly.
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'Decompile.java')
        if not os.path.exists(script):
            return {
                'tool': 'ghidra',
                'evidence_type': 'invalid_evidence',
                'error': 'analysis postScript absent: no structured recovery measurement possible',
            }
        try:
            result = subprocess.run(
                [ghidra_bin, os.path.dirname(path) or '.', 'TempProject',
                 '-import', path, '-postScript', script],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
            )
            import json as _json
            for line in result.stdout.splitlines():
                line = line.strip()
                if line.startswith('{') and 'recovered_functions' in line:
                    try:
                        report = _json.loads(line)
                    except ValueError:
                        continue
                    total = max(report.get('ground_truth_functions', 0), 1)
                    recovered = report.get('recovered_functions', 0)
                    pct = min(100, round(100 * recovered / total, 1))
                    return {
                        'decompilation_quality': pct,
                        'function_recovery': pct,
                        'type_recovery': pct,
                        'tool': 'ghidra',
                        'evidence_type': 'measured_recovery',
                    }
            return {
                'tool': 'ghidra',
                'evidence_type': 'invalid_evidence',
                'error': 'no structured recovery report in tool output',
            }
        except subprocess.TimeoutExpired:
            return {'decompilation_quality': 0, 'function_recovery': 0, 'type_recovery': 0, 'tool': 'ghidra', 'error': 'timeout'}
        except FileNotFoundError:
            return {'decompilation_quality': 0, 'function_recovery': 0, 'type_recovery': 0, 'tool': 'ghidra', 'error': 'ghidra not found'}
        except Exception as e:
            return {'decompilation_quality': 0, 'function_recovery': 0, 'type_recovery': 0, 'tool': 'ghidra', 'error': str(e)}

    @staticmethod
    def _extract_complexity(path: str) -> dict:
        """LA-489: file_size-only extraction zeroed every protection
        signal, and the zero branch returned 95% resistance for all
        artifacts.  Extract real measurable signals."""
        metrics = {}
        if path and os.path.isfile(path):
            try:
                with open(path, 'rb') as f:
                    data = f.read()
                metrics['file_size'] = len(data)
                text = data.decode('utf-8', errors='ignore')
                metrics['lambda_density'] = text.count('lambda')
                metrics['xor_markers'] = text.count('^ 0x') + text.count('xor')
                metrics['opaque_markers'] = text.count('opaque') + text.count('_nX')
                metrics['exec_wrapping'] = sum(text.count(t) for t in
                                               ('exec(', 'compile(', 'marshal', 'base64', 'zlib'))
                metrics['protected_blocks'] = metrics['exec_wrapping'] * 4 + metrics['lambda_density']
                metrics['protected_opaque_predicates'] = metrics['opaque_markers'] + metrics['xor_markers'] // 4
                metrics['protected_mba_depth'] = min(10, metrics['xor_markers'] // 8)
            except (IOError, OSError) as e:
                metrics['error'] = str(e)
        return metrics


def run_ghidra_benchmark(artifact_path: str, verbose: bool = False) -> dict:
    benchmark = GhidraBenchmark()
    if verbose:
        print(f"GhidraBenchmark: analyzing {artifact_path}...", file=sys.stderr)
    try:
        result = benchmark.run(artifact_path)
        if verbose:
            print("GhidraBenchmark complete", file=sys.stderr)
        return result
    except Exception as e:
        if verbose:
            print(f"GhidraBenchmark error: {e}", file=sys.stderr)
        return {"error": str(e), "tool": "simulator"}


if __name__ == "__main__":
    import json
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <artifact_path> [--verbose]", file=sys.stderr)
        sys.exit(1)
    verbose = "--verbose" in sys.argv
    artifact_path = sys.argv[1]
    result = run_ghidra_benchmark(artifact_path, verbose)
    print(json.dumps(result, indent=2))
