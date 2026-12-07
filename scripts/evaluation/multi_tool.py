import shutil
import subprocess

from .tool_simulator import ToolSimulator
from .angr_bench import AngrBenchmark
from .ghidra_bench import GhidraBenchmark
from .bninja_bench import BinaryNinjaBenchmark


def _shutil_which(cmd):
    return shutil.which(cmd)


class MultiToolEvaluator:
    """
    Runs multiple RE tools against the protected artifact and scores resistance.

    Tools checked (in priority order):
    1. angr (if installed) -- symbolic execution
    2. rizin/radare2 (if installed) -- static analysis
    3. readelf/objdump (always available) -- structural analysis

    If no RE tools installed, uses heuristic simulation.
    """

    def __init__(self):
        self.simulator = ToolSimulator()
        self._angr_available = _shutil_which("angr") is not None
        self._rizin_available = _shutil_which("rizin") is not None or _shutil_which("radare2") is not None
        self._readelf_available = _shutil_which("readelf") is not None
        self._objdump_available = _shutil_which("objdump") is not None

    def evaluate(self, artifact_path: str) -> dict:
        scores = {}
        tools_tested = []
        tools_found = 0
        tools_simulated = 0

        metrics = self._extract_metrics(artifact_path)

        if self._angr_available:
            try:
                scores['angr'] = self._run_angr(artifact_path)
                tools_tested.append('angr')
                # LA-504: the runner itself falls back to simulation on
                # failure -- classify by the result's provenance tag, not
                # by which branch executed, so hidden fallback can no
                # longer miscount simulated output as a real tool run.
                if scores['angr'].get('simulated'):
                    tools_simulated += 1
                else:
                    tools_found += 1
            except Exception:
                scores['angr'] = self.simulator.simulate(metrics, 'angr')
                tools_tested.append('angr')
                tools_simulated += 1
        else:
            scores['angr'] = self.simulator.simulate(metrics, 'angr')
            tools_tested.append('angr')
            tools_simulated += 1

        if self._rizin_available:
            try:
                scores['rizin'] = self._run_rizin(artifact_path)
                tools_tested.append('rizin')
                if scores['rizin'].get('simulated'):
                    tools_simulated += 1
                else:
                    tools_found += 1
            except Exception:
                scores['rizin'] = self.simulator.simulate(metrics, 'rizin')
                tools_tested.append('rizin')
                tools_simulated += 1
        else:
            scores['rizin'] = self.simulator.simulate(metrics, 'rizin')
            tools_tested.append('rizin')
            tools_simulated += 1

        if self._readelf_available:
            try:
                scores['readelf'] = self._run_readelf(artifact_path)
                tools_tested.append('readelf')
                if scores['readelf'].get('simulated'):
                    tools_simulated += 1
                else:
                    tools_found += 1
            except Exception:
                scores['readelf'] = self.simulator.simulate(metrics, 'readelf')
                tools_tested.append('readelf')
                tools_simulated += 1
        elif self._objdump_available:
            try:
                scores['objdump'] = self._run_objdump(artifact_path)
                tools_tested.append('objdump')
                if scores['objdump'].get('simulated'):
                    tools_simulated += 1
                else:
                    tools_found += 1
            except Exception:
                scores['objdump'] = self.simulator.simulate(metrics, 'objdump')
                tools_tested.append('objdump')
                tools_simulated += 1
        else:
            scores['readelf'] = self.simulator.simulate(metrics, 'readelf')
            tools_tested.append('readelf')
            tools_simulated += 1

        # LA-1276: composite derives only from genuinely measured tools;
        # simulated entries are heuristic estimates, never measurement.
        # tools_tested lists only tools that actually ran.
        measured = {t: s for t, s in scores.items()
                    if not (isinstance(s, dict) and s.get('simulated'))}
        composite = self._compute_composite(measured)
        measured_any = bool(measured)
        really_tested = [t for t in tools_tested if t in measured]
        return {
            'tools_tested': really_tested,
            'scores': scores,
            'composite_score': round(composite, 2) if measured_any else None,
            'composite_measured': measured_any,
            'composite_evidence_type': 'heterogeneous_heuristic',
            'composite_note': (None if measured_any else
                               'no tool genuinely analyzed this artifact; '
                               'simulated estimates are not resistance evidence'),
            'tools_found': tools_found,
            'tools_simulated': tools_simulated,
        }

    def _compute_composite(self, scores: dict) -> float:
        """LA-506 honesty boundary: the per-tool metrics being averaged
        are NOT measurements of shared dimensions -- angr path exploration,
        Ghidra type recovery, Binary Ninja IL quality and objdump mnemonic
        diversity measure different quantities.  The composite is a
        weighted heterogeneous heuristic for triage, never a measurement
        of any single resistance dimension."""
        if not scores:
            return 0.0
        weights = {'angr': 0.40, 'rizin': 0.35, 'readelf': 0.15, 'objdump': 0.10}
        total = 0.0
        weight_sum = 0.0
        for tool, tool_scores in scores.items():
            w = weights.get(tool, 0.25)
            # Skip non-numeric provenance tags (e.g. 'simulated': True):
            # averaging them in would corrupt the composite.
            nums = [v for v in tool_scores.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
            avg = sum(nums) / max(len(nums), 1)
            total += avg * w
            weight_sum += w
        return total / max(weight_sum, 1.0)

    def _run_angr(self, path: str) -> dict:
        try:
            result = subprocess.run(
                ['python3', '-m', 'angr', path],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
            )
            if result.returncode != 0:
                # LA-502: a failed invocation yields the simulator path or
                # honest failure -- never the fabricated success constants.
                return self.simulator.simulate(self._extract_metrics(path), 'angr')
            return self._parse_angr_output(result.stdout)
        except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
            return self.simulator.simulate(self._extract_metrics(path), 'angr')

    def _run_rizin(self, path: str) -> dict:
        try:
            rizin_bin = 'rizin' if _shutil_which('rizin') else 'radare2'
            result = subprocess.run(
                [rizin_bin, '-q', '-c', 'aaa; afl', path],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
            )
            return self._parse_rizin_output(result.stdout)
        except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
            return self.simulator.simulate(self._extract_metrics(path), 'rizin')

    def _run_readelf(self, path: str) -> dict:
        try:
            result = subprocess.run(
                ['readelf', '-a', path],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
            )
            return self._parse_readelf_output(result.stdout)
        except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
            return self.simulator.simulate(self._extract_metrics(path), 'readelf')

    def _run_objdump(self, path: str) -> dict:
        """LA-505: the objdump branch used to invoke _run_readelf -- when
        readelf was absent but objdump present, the path invoked the
        MISSING binary and never performed objdump analysis.  This runs
        objdump itself and parses its real disassembly output."""
        try:
            result = subprocess.run(
                ['objdump', '-d', '-M', 'intel', path],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
            )
            if result.returncode != 0 or not result.stdout.strip():
                return {'error': 'objdump produced no disassembly',
                        'evidence_type': 'invalid_evidence'}
            out = result.stdout
            import re as _re
            insns = _re.findall(r'^\s*[0-9a-f]+:\s+(?:[0-9a-f]{2} )+\s*(\S+)', out, _re.M)
            funcs = _re.findall(r'^[0-9a-f]+ <([^>]+)>:', out, _re.M)
            n_insns = len(insns)
            distinct = len(set(insns))
            return {
                'instructions_disassembled': n_insns,
                'distinct_mnemonics': distinct,
                'functions_identified': len(funcs),
                'mnemonic_diversity': round(distinct / max(n_insns, 1) * 100, 1),
                'evidence_type': 'measured_disassembly',
                'tool': 'objdump',
            }
        except (subprocess.TimeoutExpired, FileNotFoundError, OSError) as exc:
            return {'error': str(exc), 'evidence_type': 'invalid_evidence'}

    @staticmethod
    def _parse_angr_output(output: str) -> dict:
        """LA-502: the pre-fix parser ignored stdout entirely and returned
        the same constants for success, failure, and a missing binary
        alike.  Parse what the output actually contains; empty or
        useless output is honest failure, not fabricated constants."""
        if not output or not output.strip():
            return {'error': 'no output', 'bb_accuracy': None,
                    'function_recovery': None, 'decompilation': None}
        lines = [l for l in output.split('\n') if l.strip()]
        func_lines = [l for l in lines if 'function' in l.lower() or 'proc' in l.lower()]
        block_lines = [l for l in lines if 'block' in l.lower() or 'bb' in l.lower()]
        n_funcs = len(func_lines)
        n_blocks = len(block_lines)
        if not n_funcs and not n_blocks:
            return {'error': 'unparseable output', 'bb_accuracy': None,
                    'function_recovery': None, 'decompilation': None}
        # ratios derived from what the tool actually reported
        return {
            'bb_accuracy': min(90, n_blocks * 2),
            'function_recovery': min(90, n_funcs * 3),
            'decompilation': min(90, (n_funcs + n_blocks)),
            'functions_seen': n_funcs,
            'blocks_seen': n_blocks,
        }

    @staticmethod
    def _parse_rizin_output(output: str) -> dict:
        funcs_found = sum(1 for line in output.split('\n') if line.strip() and not line.startswith('['))
        return {
            'bb_accuracy': min(90, 50 + funcs_found),
            'function_recovery': min(90, 40 + funcs_found),
            'decompilation': min(90, 30 + funcs_found),
        }

    @staticmethod
    def _parse_readelf_output(output: str) -> dict:
        sections = sum(1 for line in output.split('\n') if 'Sections' in line or 'PROGBITS' in line)
        symbols = sum(1 for line in output.split('\n') if 'FUNC' in line or 'OBJECT' in line)
        return {
            'bb_accuracy': min(95, 50 + sections),
            'function_recovery': min(95, 40 + symbols),
            'decompilation': min(80, 20 + symbols + sections),
        }

    @staticmethod
    def _extract_metrics(path: str) -> dict:
        """LA-503: file_size+file(1) only extraction zeroed every protection
        signal the simulator consumes.  Extract real measurable signals."""
        metrics = {}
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
        except (IOError, OSError):
            pass
        try:
            result = subprocess.run(
                ['file', path], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
            )
            metrics['file_type'] = result.stdout.strip()
        except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
            pass
        return metrics


class MultiToolResistance:
    """
    Runs all available RE tool benchmarks (angr, ghidra, bninja, readelf/objdump)
    and computes a weighted composite resistance score.

    Weights: angr 30%, ghidra 25%, bninja 20%, readelf/objdump 25%.
    Falls back gracefully for missing tools.
    """

    WEIGHTS = {
        'angr': 0.30,
        'ghidra': 0.25,
        'bninja': 0.20,
        'readelf': 0.15,
        'objdump': 0.10,
    }

    def __init__(self):
        self.angr_bench = AngrBenchmark()
        self.ghidra_bench = GhidraBenchmark()
        self.bninja_bench = BinaryNinjaBenchmark()

    def evaluate(self, artifact_path: str) -> dict:
        tool_scores = {}
        tools_available = []
        tools_simulated = []

        angr_result = self.angr_bench.run(artifact_path)
        if angr_result.get('tool') == 'simulator':
            tools_simulated.append('angr')
        else:
            tools_available.append('angr')
        tool_scores['angr'] = {
            'bb_accuracy': angr_result.get('bb_recovery', 50),
            'function_recovery': angr_result.get('path_exploration', 50),
            'decompilation': angr_result.get('cfg_accuracy', 50),
        }

        ghidra_result = self.ghidra_bench.run(artifact_path)
        if ghidra_result.get('tool') == 'simulator':
            tools_simulated.append('ghidra')
        else:
            tools_available.append('ghidra')
        tool_scores['ghidra'] = {
            'bb_accuracy': ghidra_result.get('decompilation_quality', 50),
            'function_recovery': ghidra_result.get('function_recovery', 50),
            'decompilation': ghidra_result.get('type_recovery', 50),
        }

        bninja_result = self.bninja_bench.run(artifact_path)
        if bninja_result.get('tool') == 'simulator':
            tools_simulated.append('bninja')
        else:
            tools_available.append('bninja')
        tool_scores['bninja'] = {
            'bb_accuracy': bninja_result.get('il_translation', 50),
            'function_recovery': bninja_result.get('analysis_completeness', 50),
            'decompilation': bninja_result.get('hlil_quality', 50),
        }

        readelf_scores = self._run_readelf_sim(artifact_path)
        tool_scores['readelf'] = readelf_scores
        tools_simulated.append('readelf')

        # LA-1276: the composite is resistance EVIDENCE -- it must derive
        # only from tools that genuinely ran.  Simulated entries are
        # heuristic pre-screening estimates, honestly labeled, and never
        # averaged into measurement.  A binary no tool actually analyzed
        # (including a nonexistent one) has no measured composite at all.
        measured = {t: s for t, s in tool_scores.items() if t not in tools_simulated}
        composite = self._compute_composite(measured)
        measured_any = bool(measured)

        return {
            'tools_tested': sorted(measured),
            'scores': tool_scores,
            'composite_score': round(composite, 2) if measured_any else None,
            'composite_measured': measured_any,
            'composite_evidence_type': 'heterogeneous_heuristic',
            'composite_note': (None if measured_any else
                               'no tool genuinely analyzed this artifact; '
                               'simulated estimates are not resistance evidence'),
            'tools_available': tools_available,
            'tools_simulated': tools_simulated,
            'tool_results': {
                'angr': angr_result,
                'ghidra': ghidra_result,
                'bninja': bninja_result,
            },
        }

    def _compute_composite(self, scores: dict) -> float:
        """LA-506 honesty boundary: the per-tool metrics being averaged
        are NOT measurements of shared dimensions -- angr path exploration,
        Ghidra type recovery, Binary Ninja IL quality and objdump mnemonic
        diversity measure different quantities.  The composite is a
        weighted heterogeneous heuristic for triage, never a measurement
        of any single resistance dimension."""
        if not scores:
            return 0.0
        total = 0.0
        weight_sum = 0.0
        for tool, tool_scores in scores.items():
            w = self.WEIGHTS.get(tool, 0.10)
            # Skip non-numeric provenance tags (e.g. 'simulated': True).
            nums = [v for v in tool_scores.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
            avg = sum(nums) / max(len(nums), 1)
            total += avg * w
            weight_sum += w
        if weight_sum == 0:
            return 0.0
        return total / weight_sum

    def _run_readelf_sim(self, path: str) -> dict:
        simulator = ToolSimulator()
        metrics = self._extract_metrics(path)
        return simulator.simulate(metrics, 'readelf')

    @staticmethod
    def _extract_metrics(path: str) -> dict:
        metrics = {}
        try:
            with open(path, 'rb') as f:
                data = f.read()
            metrics['file_size'] = len(data)
        except (IOError, OSError):
            pass
        try:
            result = subprocess.run(
                ['file', path], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
            )
            metrics['file_type'] = result.stdout.strip()
        except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
            pass
        return metrics
