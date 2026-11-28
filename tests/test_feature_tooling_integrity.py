"""Regression tests for the knowledge/feature-optimization tooling shard.

Each test pins a concrete, verified bug that was found by adversarial audit:
- data_protector: shallow layout rewriting, mutation/ORAM pass ordering,
  multi-target assignment corruption, ORAM nonlocal capture, dict aliasing
- oram_sim: stash duplication for None-valued blocks
- dependency_graph/validator: cycle detection never resolving edges
- preservation/stage_ir_llvm: select operand indices, unsigned icmp signedness
- provenance/poisoner: seeded determinism contract
- knowledge_graph/builder: graphml export TypeError
- knowledge_base/database: scan_fixes --all-match matching nothing
- evolution/ir_genome: signed immediate packing
- optimizer/cost_optimizer: budget units mismatch
"""
import ast
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))


def _run_protected(source: str, level: int, seed: bytes = b"x" * 32):
    """Obfuscate `source` at `level` and exec the result; return the namespace."""
    from data_obfuscation.data_protector import DataProtector

    tree = ast.parse(source)
    protector = DataProtector(level=level, seed=seed)
    out = protector.protect(tree)
    code = compile(ast.fix_missing_locations(out), "<protected>", "exec")
    ns: dict = {}
    exec(code, ns)  # noqa: S102 - executing generated artefacts is the point
    return ns


class TestDataProtectorLayout:
    def test_level1_reads_inside_control_flow_resolve(self):
        """Reads of layout-virtualized names inside `if`/`while`/nested
        expressions were never rewritten by the shallow top-level rewrite,
        so the artefact died with NameError at runtime."""
        src = (
            "def f():\n"
            "    alpha = 3\n"
            "    beta = 4\n"
            "    gamma = 0\n"
            "    if alpha < beta:\n"
            "        gamma = alpha + beta\n"
            "    return gamma\n"
        )
        for level in (1, 2):
            ns = _run_protected(src, level)
            assert ns["f"]() == 7, f"level {level} broke control-flow reads"

    def test_level1_while_loop_reads_resolve(self):
        src = (
            "def f():\n"
            "    count = 0\n"
            "    limit = 5\n"
            "    total = 0\n"
            "    while count < limit:\n"
            "        total = total + count\n"
            "        count = count + 1\n"
            "    return total\n"
        )
        ns = _run_protected(src, 1)
        assert ns["f"]() == 10

    def test_level1_return_of_expression_resolve(self):
        src = (
            "def f(x):\n"
            "    aa = x\n"
            "    bb = x * 2\n"
            "    return (aa + bb) * (bb - aa)\n"
        )
        ns = _run_protected(src, 1)
        assert ns["f"](3) == (3 + 6) * (6 - 3)


class TestDataProtectorStructures:
    def test_level2_dict_key_roundtrip(self):
        """Dict keys are XOR-encrypted at level >= 2; reads through the same
        name must be encrypted consistently or every lookup is a KeyError."""
        src = (
            "def f():\n"
            "    data = {'alpha': 42, 'beta': 7}\n"
            "    return data['alpha'] + data['beta']\n"
        )
        ns = _run_protected(src, 2)
        assert ns["f"]() == 49

    def test_level2_dict_alias_reads(self):
        """`alias = d` aliases the SAME encrypted-key dict object; reads
        through the alias must use encrypted keys too."""
        src = (
            "def f():\n"
            "    data = {'alpha': 42}\n"
            "    twin = data\n"
            "    return twin['alpha']\n"
        )
        ns = _run_protected(src, 2)
        assert ns["f"]() == 42


class TestDataProtectorOram:
    def test_level3_oram_artefact_correct_answer(self):
        """The inlined ORAM library used to be rewritten by the artefact's
        own mutation pass (pass ordering), so 100% of level-3 artefacts
        raised KeyError: 'id' inside the ORAM access path."""
        src = (
            "def encrypt(key, data):\n"
            "    key_iv = key ^ 0xFF\n"
            "    result = key_iv ^ data\n"
            "    return result\n"
        )
        for seed in (b"a" * 32, b"b" * 32, b"c" * 32):
            ns = _run_protected(src, 3, seed=seed)
            assert ns["encrypt"](10, 6) == ((10 ^ 0xFF) ^ 6)

    def test_level3_multi_target_assignment_preserved(self):
        """`a = b = 5` rewrote only one slot; the second name silently read
        the zero-filled slot -- a silent wrong answer."""
        src = (
            "def f():\n"
            "    key_one = key_two = 5\n"
            "    nonce = key_one + key_two\n"
            "    return nonce\n"
        )
        ns = _run_protected(src, 3)
        assert ns["f"]() == 10

    def test_level3_nonlocal_capture_still_compiles(self):
        """ORAM virtualization removed the binding a nested `nonlocal`
        referred to: SyntaxError at import."""
        src = (
            "def outer():\n"
            "    key_count = 0\n"
            "    other = 1\n"
            "    def bump():\n"
            "        nonlocal key_count\n"
            "        key_count += 1\n"
            "        return key_count\n"
            "    bump()\n"
            "    return bump()\n"
        )
        ns = _run_protected(src, 3)
        assert ns["outer"]() == 2


class TestOramSim:
    def test_no_duplicate_blocks_for_none_data(self):
        """`old_data is None` conflated not-found with found-but-None, so
        repeated reads of a None-data address appended duplicate stash blocks."""
        from runtime.oram_sim import PythonORAM

        oram = PythonORAM(num_blocks=16)
        oram.write(3, None)  # None-valued write is a valid access
        for _ in range(5):
            oram.read(3)
        ids = [b["id"] for b in oram.stash if isinstance(b, dict)]
        assert ids.count(3) <= 1, f"duplicate stash blocks for id 3: {ids.count(3)}"

    def test_write_read_roundtrip(self):
        from runtime.oram_sim import PythonORAM

        oram = PythonORAM(num_blocks=16)
        oram.write(1, b"hello")
        assert oram.read(1) == b"hello"


class TestDependencyGraphValidator:
    def _make_cycle(self, tmp_path):
        pkg = os.path.join(tmp_path, "scripts", "pkg")
        os.makedirs(pkg)
        open(os.path.join(pkg, "__init__.py"), "w").write("")
        open(os.path.join(pkg, "a.py"), "w").write("import scripts.pkg.b\n\nX = 1\n")
        open(os.path.join(pkg, "b.py"), "w").write("import scripts.pkg.a\n\nY = 2\n")
        return tmp_path

    def test_two_module_cycle_detected(self):
        """Import names reduced to `split('.')[0]` == 'scripts' never matched
        any node, so no edge ever resolved and cycles was always empty."""
        from dependency_graph.validator import DependencyGraphValidator

        import tempfile
        with tempfile.TemporaryDirectory() as td:
            root = self._make_cycle(td)
            v = DependencyGraphValidator(root_dir=root)
            graph = v._build_graph()
            cycles = v._find_cycles(graph)
        assert cycles, f"2-module circular import not detected: {cycles}"

    def test_relative_import_cycle_detected(self):
        """`from . import b` was dropped entirely (module is None)."""
        from dependency_graph.validator import DependencyGraphValidator

        import tempfile
        with tempfile.TemporaryDirectory() as td:
            pkg = os.path.join(td, "scripts", "pkg")
            os.makedirs(pkg)
            open(os.path.join(pkg, "__init__.py"), "w").write("")
            open(os.path.join(pkg, "a.py"), "w").write("from . import b\nX = 1\n")
            open(os.path.join(pkg, "b.py"), "w").write("from . import a\nY = 2\n")
            v = DependencyGraphValidator(root_dir=td)
            graph = v._build_graph()
            cycles = v._find_cycles(graph)
        assert cycles, "relative-import circular dependency not detected"

    def test_depth_nonzero_for_chain(self):
        from dependency_graph.validator import DependencyGraphValidator

        import tempfile
        with tempfile.TemporaryDirectory() as td:
            pkg = os.path.join(td, "scripts", "pkg")
            os.makedirs(pkg)
            open(os.path.join(pkg, "__init__.py"), "w").write("")
            open(os.path.join(pkg, "base.py"), "w").write("X = 1\n")
            open(os.path.join(pkg, "mid.py"), "w").write("import scripts.pkg.base\n")
            open(os.path.join(pkg, "top.py"), "w").write("import scripts.pkg.mid\n")
            v = DependencyGraphValidator(root_dir=td)
            graph = v._build_graph()
            depth = v._compute_depth(graph)
        assert depth.get("scripts.pkg.base", 0) == 0
        assert depth.get("scripts.pkg.mid", 0) >= 1, f"depths flat: {depth}"
        assert depth.get("scripts.pkg.top", 0) >= 2, f"depths flat: {depth}"


class TestStageIrLlvm:
    def test_select_binds_output_variable(self):
        """Operand indices 1/3/4 hit the interleaved TYPE tokens of
        `select i1 %c, i64 %a, i64 %b`, so the result was never bound and
        the ret resolution produced output_var=None on trivial IR."""
        pytest.importorskip("z3")
        from preservation.stage_ir_llvm import _parse_llvm_ir_smt

        ir = (
            "define i64 @f(i64 %x) {\n"
            "  %c = icmp slt i64 %x, 5\n"
            "  %r = select i1 %c, i64 %x, i64 0\n"
            "  ret i64 %r\n"
            "}\n"
        )
        _formula, _inputs, output_var = _parse_llvm_ir_smt(ir)
        assert output_var is not None, "select result never bound -> output_var None"

    def test_unsigned_icmp_uses_unsigned_comparison(self):
        """z3 `<` on BitVecs is signed; `icmp ult` must use z3.ULT. For
        x = -1 (0xFFFF...), ult(x, 1) is false but signed x < 1 is true."""
        pytest.importorskip("z3")
        import z3
        from preservation.stage_ir_llvm import _parse_llvm_ir_smt

        ir = (
            "define i64 @f(i64 %x) {\n"
            "  %c = icmp ult i64 %x, 1\n"
            "  ret i64 %c\n"
            "}\n"
        )
        formula, inputs, output_var = _parse_llvm_ir_smt(ir)
        assert output_var is not None
        s = z3.Solver()
        x = inputs[0]
        # x = -1 (all bits set): unsigned x < 1 is FALSE, so output must be 0.
        s.add(formula)
        s.add(x == z3.BitVecVal(-1, 64) if x.size() == 64 else x == -1)
        # The formula must be satisfiable at all -- an unsat formula would
        # otherwise skip the real assertion below and pass vacuously.
        assert s.check() == z3.sat, "icmp ult encoding is unsatisfiable at x=-1"
        m = s.model()
        out = m.eval(output_var, model_completion=True)
        assert out.as_long() == 0, (
            "icmp ult treated as signed: x=-1 reported < 1")


class TestProvenancePoisoner:
    def test_seeded_instances_produce_identical_trees(self):
        """The documented invariant: ProvenancePoisoner(seed=N) must produce
        identical trees. secrets.token_hex in the salt/dead-var names made
        every instance unique."""
        from provenance.poisoner import ProvenancePoisoner

        t1 = ProvenancePoisoner(seed=42).poison(ast.parse("def target():\n    return 1\n"), {})
        t2 = ProvenancePoisoner(seed=42).poison(ast.parse("def target():\n    return 1\n"), {})
        assert ast.dump(t1) == ast.dump(t2), "seeded poisoner is non-deterministic"


class TestKnowledgeGraphExport:
    def test_graphml_export_returns_str(self):
        """networkx writes graphml as UTF-8 bytes; a StringIO buffer raised
        TypeError: string argument expected, got bytes."""
        pytest.importorskip("networkx")
        from knowledge_graph.graph import KnowledgeGraph
        from knowledge_graph.builder import graph_to_graphml

        g = KnowledgeGraph()
        out = graph_to_graphml(g)
        assert isinstance(out, str)
        assert "graphml" in out.lower()


class TestKnowledgeBaseScanFixes:
    def test_scan_fixes_matches_any_case_variant(self, tmp_path):
        """`git log --all-match --grep=fix --grep=Fix --grep=FIX` requires a
        commit message containing ALL THREE case variants -- matching almost
        nothing. The case variants must OR."""
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True,
                       capture_output=True)
        subprocess.run(["git", "config", "user.email", "t@t"], cwd=repo,
                       check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=repo,
                       check=True, capture_output=True)
        (repo / "f.py").write_text("x = 1\n")
        subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-q", "-m", "fix off-by-one in parser"],
                       cwd=repo, check=True, capture_output=True)
        from knowledge_base.database import SecurityKnowledgeBase

        kb = SecurityKnowledgeBase(str(repo))
        kb.scan_fixes()
        assert kb.entries, "scan_fixes found zero commits in a repo with a 'fix' commit"


class TestIrGenomeEncoding:
    def test_large_immediate_roundtrip(self):
        """imm up to 0xFFFF (65535) cannot pack into signed '>h' (max 32767):
        struct.error. Mutation produces such values."""
        from evolution.ir_genome import IrInstruction

        inst = IrInstruction(opcode=1, rd=2, rs1=3, rs2=4, imm=65535)
        blob = inst.encode()
        decoded, _off = IrInstruction.decode(blob, 0)
        assert decoded.imm == 65535


class TestCostOptimizer:
    def test_budget_comparison_units(self):
        """total_cpu is weight-scaled; comparing it against the raw fraction
        max_overhead made the tighten pass fire whenever total_weight > 1."""
        from optimizer.cost_optimizer import CostOptimizer, FunctionInfo

        fns = [
            FunctionInfo(name=f"fn{i}", exec_frequency=10.0,
                         lines_of_code=50, category="crypto")
            for i in range(4)
        ]
        opt = CostOptimizer(max_overhead_pct=20.0)
        assignment = opt.optimize(fns, ["ast_rename"])
        # ast_rename is cheap: the assignment must survive without the
        # spurious always-fire tightening path stripping it.
        assert any(assignment.get(f"fn{i}") for i in range(4))
