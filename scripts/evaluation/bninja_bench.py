import os
import shutil
import subprocess
import sys


class BinaryNinjaSimulator:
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

        il = self._score_component(cfg_blocks, 80, 1.3)
        ac = self._score_component(opaque_preds, 25, 1.8)
        hlil = self._score_component(mba_depth, 6, 2.5)

        return {
            'il_translation': il,
            'analysis_completeness': ac,
            'hlil_quality': hlil,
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


class BinaryNinjaBenchmark:
    def __init__(self):
        self.simulator = BinaryNinjaSimulator()
        self._bn_available = (
            shutil.which('binaryninja') is not None
            or shutil.which('bnheadless') is not None
            or shutil.which('binaryninja-headless') is not None
        )

    def run(self, artifact_path: str) -> dict:
        complexity = self._extract_complexity(artifact_path)
        if self._bn_available:
            try:
                return self._run_bn_real(artifact_path)
            except Exception as exc:
                # LA-492: a broken real-tool invocation used to be silently
                # replaced with simulator output -- broken benchmark
                # environments produced strong-looking resistance evidence.
                # Real-tool failure is invalid evidence with provenance;
                # simulation is only for genuinely absent tools.
                return {
                    'tool': 'binaryninja',
                    'evidence_type': 'invalid_evidence',
                    'error': type(exc).__name__ + ': ' + str(exc)[:200],
                }
        scores = self.simulator.simulate(complexity)
        scores['tool'] = 'simulator'
        scores['evidence_type'] = 'simulated_projection'
        scores['simulation_boundary'] = 'tool absent: these are model projections, not measurements'
        return scores

    def _run_bn_real(self, path: str) -> dict:
        bn_bin = 'binaryninja'
        for candidate in ('binaryninja', 'bnheadless', 'binaryninja-headless'):
            if shutil.which(candidate):
                bn_bin = candidate
                break
        # LA-491: the invocation referenced a relative analysis_report.py
        # absent from the repository, and "scores" counted occurrences of
        # the strings IL/analysis/function in stdout noise -- neither
        # recovery correctness nor ground truth.  A real measurement needs
        # an analysis script that emits structured recovery data; without
        # it the measurement is impossible and must fail honestly.
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'analysis_report.py')
        if not os.path.exists(script):
            return {
                'tool': 'binaryninja',
                'evidence_type': 'invalid_evidence',
                'error': 'analysis script absent: no structured recovery measurement possible',
            }
        try:
            result = subprocess.run(
                [bn_bin, '-execute', '-script', script, path],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
            )
            # Structured output only: the analysis script emits JSON with
            # recovered-function ground-truth comparison.  Unparseable
            # output is invalid evidence, not a score.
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
                        'il_translation': pct,
                        'analysis_completeness': pct,
                        'hlil_quality': pct,
                        'tool': 'binaryninja',
                        'evidence_type': 'measured_recovery',
                    }
            return {
                'tool': 'binaryninja',
                'evidence_type': 'invalid_evidence',
                'error': 'no structured recovery report in tool output',
            }
        except subprocess.TimeoutExpired:
            return {'il_translation': 0, 'analysis_completeness': 0, 'hlil_quality': 0, 'tool': 'binaryninja', 'error': 'timeout'}
        except FileNotFoundError:
            return {'il_translation': 0, 'analysis_completeness': 0, 'hlil_quality': 0, 'tool': 'binaryninja', 'error': 'binaryninja not found'}
        except Exception as e:
            return {'il_translation': 0, 'analysis_completeness': 0, 'hlil_quality': 0, 'tool': 'binaryninja', 'error': str(e)}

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


def run_bninja_benchmark(artifact_path: str, verbose: bool = False) -> dict:
    benchmark = BinaryNinjaBenchmark()
    if verbose:
        print(f"BinaryNinjaBenchmark: analyzing {artifact_path}...", file=sys.stderr)
    try:
        result = benchmark.run(artifact_path)
        if verbose:
            print("BinaryNinjaBenchmark complete", file=sys.stderr)
        return result
    except Exception as e:
        if verbose:
            print(f"BinaryNinjaBenchmark error: {e}", file=sys.stderr)
        return {"error": str(e), "tool": "simulator"}


if __name__ == "__main__":
    import json
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <artifact_path> [--verbose]", file=sys.stderr)
        sys.exit(1)
    verbose = "--verbose" in sys.argv
    artifact_path = sys.argv[1]
    result = run_bninja_benchmark(artifact_path, verbose)
    print(json.dumps(result, indent=2))
