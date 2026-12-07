"""LA-450/459/488/587/590/591/603 regression pins."""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ---- LA-450: offspring failures are recorded with their exception text ----

def test_la450_offspring_failure_recorded_not_swallowed(tmp_path):
    from scripts.diversity.guided_generator import GuidedDiversityGenerator
    src = tmp_path / "payload.py"
    src.write_text("def add(a, b):\n    return a + b\n\nprint(add(1, 2))\n")
    gen = GuidedDiversityGenerator(population_size=3, generations=2,
                                   evolution_history_path=str(tmp_path / "h.json"))
    # Force offspring creation to fail: parents that cannot exist on disk.
    gen.offspring_failures.clear()
    result = gen._create_offspring(str(tmp_path / "missing_a.py"),
                                   str(tmp_path / "missing_b.py"), 0,
                                   str(tmp_path))
    assert result is None
    assert len(gen.offspring_failures) == 1
    rec = gen.offspring_failures[0]
    assert rec["error_type"] in ("FileNotFoundError", "OSError")
    assert rec["error"], "exception text must be preserved"
    assert rec["offspring_index"] == 0


def test_la450_history_file_carries_failure_register(tmp_path):
    from scripts.diversity.guided_generator import GuidedDiversityGenerator
    src = tmp_path / "payload.py"
    src.write_text("def add(a, b):\n    return a + b\n\nprint(add(1, 2))\n")
    gen = GuidedDiversityGenerator(population_size=3, generations=1,
                                   evolution_history_path=str(tmp_path / "h.json"))
    gen.offspring_failures.append({"offspring_index": 0, "output_dir": "x",
                                   "error_type": "IOError", "error": "boom"})
    gen.evolve(str(src), str(tmp_path / "out"))
    data = json.loads((tmp_path / "h.json").read_text())
    assert data["offspring_failures"], "failure register must persist in the history file"
    assert data["offspring_failures"][0]["error"] == "boom"
    assert len(data["generations"]) >= 1


# ---- LA-459: uarch metrics are syntax-aware ----

def test_la459_substring_noise_not_counted():
    from scripts.diversity.uarch_diversity import MicroarchitecturalDiversityGenerator
    u = MicroarchitecturalDiversityGenerator()
    # A source whose "subscript"/"assignment"/"for"/"4096" tokens exist only
    # inside strings and comments must measure ZERO syntax-level activity.
    noisy = (
        's = "for x in range(4096): a[0] = b[1] << 2"\n'
        '# for i in range(4096): page_size bytearray\n'
        'text = "4096 4096 4096 [ = ] << >> //"\n'
    )
    fp = u.uarch_fingerprint(noisy)
    # exactly one assignment, no subscripts: cache density 0
    assert fp["cache_access_density"] == 0.0
    # no real for loops or shift binops: simd usage 0
    assert fp["simd_usage"] == 0.0
    # string/comment occurrences of 4096/page_size must not count
    assert fp["tlb_pressure"] == 0.0


def test_la459_real_constructs_measured():
    from scripts.diversity.uarch_diversity import MicroarchitecturalDiversityGenerator
    u = MicroarchitecturalDiversityGenerator()
    real = (
        "def f(buf, page_size):\n"
        "    total = 0\n"
        "    for i in range(len(buf)):\n"
        "        total += buf[i] << 2\n"
        "    block = bytearray(4096)\n"
        "    return total\n"
    )
    fp = u.uarch_fingerprint(real)
    assert fp["cache_access_density"] > 0.0, "real subscripts must register"
    assert fp["simd_usage"] > 0.0, "real loop+shift must register"
    assert fp["tlb_pressure"] > 0.0, "real bytearray(4096)/page_size must register"


def test_la459_invalid_source_measures_zero_not_crash():
    from scripts.diversity.uarch_diversity import MicroarchitecturalDiversityGenerator
    u = MicroarchitecturalDiversityGenerator()
    assert u._estimate_cache_density("def broken(:\n") == 0.0
    assert u._estimate_tlb_pressure("def broken(:\n") == 0.0
    assert u._estimate_simd_usage("def broken(:\n") == 0.0


# ---- LA-488: unknown skill level raises ----

def test_la488_unknown_skill_rejected():
    from scripts.evaluation.analyst_time import AnalystTimeEstimator
    est = AnalystTimeEstimator()
    with pytest.raises(ValueError, match="unknown analyst skill level"):
        est.estimate_with_skill("x = 1\n", "x = 1  # protected\n",
                                skill_level="senoir")


def test_la488_known_skills_still_work():
    from scripts.evaluation.analyst_time import AnalystTimeEstimator
    est = AnalystTimeEstimator()
    for level in ("junior", "mid", "senior"):
        out = est.estimate_with_skill("x = 1\n", "x = 1  # protected\n",
                                      skill_level=level)
        assert isinstance(out, dict)


# ---- LA-587: published vectors carry complete ciphertext ----

def test_la587_full_ciphertext_in_vectors():
    out = subprocess.run(
        [sys.executable, os.path.join(ROOT, "scripts/fuzz/gen_crypto_test_vectors.py")],
        capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-400:]
    ct_lines = [ln for ln in out.stdout.splitlines()
                if ln.startswith("ciphertext")]
    assert ct_lines, "vector output must contain ciphertext lines"
    for ln in ct_lines:
        hexpart = ln.split("=", 1)[1].strip()
        assert "..." not in hexpart, "truncated ciphertext is back"
        # must be pure complete hex
        int(hexpart, 16)
        assert len(hexpart) % 2 == 0


# ---- LA-590: empty stderr cannot crash compile_errors ----

def test_la590_empty_stderr_no_indexerror():
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import fuzz_c_transform as fct

    class FakeCompleted:
        returncode = 1
        stderr = ""
        stdout = ""

    def fake_run(*a, **kw):
        return FakeCompleted()

    orig = fct.subprocess.run
    fct.subprocess.run = fake_run
    try:
        fct._python_include_dir.cache_clear()
        errs = fct.compile_errors("x.c", "/tmp")
    finally:
        fct.subprocess.run = orig
    assert errs == ["gcc exited 1 with no stderr output"]


# ---- LA-591: transform-raise report keeps the exception text ----

def test_la591_tuple_signatures_print_message():
    src = open(os.path.join(ROOT, "scripts", "fuzz_c_transform.py"),
               encoding="utf-8").read()
    assert 'label = "%s: %s" % (sig[0], sig[1])' in src
    assert 'print("  [%d seeds] %s" % (len(hits), sig if isinstance(sig, str) else sig[0]))' not in src


# ---- LA-603: ghidra scripts escape and compile (verified at fix time) ----

def test_la603_escaper_present_and_complete():
    for name in ("BigFnSurvey.java", "DecompileProbe.java", "ScanFuncs.java"):
        src = open(os.path.join(ROOT, "scripts", "ghidra_scripts", name),
                   encoding="utf-8").read()
        assert "static String esc(String s)" in src
        assert 'case \'\\b\':' in src, f"{name}: control escapes missing"
        # no raw unescaped interpolation of the classic sinks
        assert ".append(f.getName())" not in src, f"{name}: raw function name"
    scan = open(os.path.join(ROOT, "scripts", "ghidra_scripts", "ScanFuncs.java"),
                encoding="utf-8").read()
    assert "evidence_files" in scan, "ScanFuncs must record decompiled evidence files"
    assert "PrintWriter cw = new PrintWriter(cPath" in scan


def test_la603_no_illegal_unicode_escape_in_comments():
    # javac lexes \u escapes even inside comments; the escaper doc comment
    # itself once broke compilation this way. Pin the absence of the shape.
    for name in ("BigFnSurvey.java", "DecompileProbe.java", "ScanFuncs.java"):
        src = open(os.path.join(ROOT, "scripts", "ghidra_scripts", name),
                   encoding="utf-8").read()
        assert "\\u00XX" not in src
