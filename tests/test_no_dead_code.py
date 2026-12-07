"""Dead code is a claim you cannot back.

On 2026-10-23 ten Rust modules (4,046 lines) and thirteen native
sources were archived. They were compiled, or compile-tested, and
unreachable: nothing could run them. In this project that was not
merely untidy — the feature report counted "a module with this name
exists" as evidence of a shipped protection, so dead code is what made
the report lie.

These tests make the decision stick:

* every module declared in `runtime/src/lib.rs` must be reachable from
  `init_runtime`;
* nothing archived may be declared, built, or present in the tree;
* `native/` may only contain sources the build actually uses, and each
  one must be referenced by the build.

If you restore something from git history, you must also wire it — that
is the point.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

ROOT = Path(__file__).resolve().parent.parent

# Sources that are genuinely compiled, linked or tested by the product.
# Every entry must be reachable from a real build path, or this guard is
# decoration.
#
# `pe_load_config.c` (2026-11-19) supplies IMAGE_LOAD_CONFIG_DIRECTORY64 as
# `_load_config_used`, which is what makes the Windows CFG flag a mechanism
# rather than a declaration. The farm driver compiles it into the payload
# extension when the platform is Windows and the file is present (FARM_DRIVER_DATA
# in obfuscator/core/utils.py uploads it); its absence is reported as
# inert: ['cfg'] by native_harden.check.
#
# `enforcement.c` (2026-11-20) is the §5l boundary push: nx_apply_protections()
# compiled into every locally-built blob, called by the loader BEFORE the
# module init runs payload code, refused if absent. Both blob producers in
# obfuscator/core/pipeline.py copy it into the build dir and compile it
# alongside payload.c (measured: the built blob exports it and applies the
# policy -- tests/test_native_enforcement.py).
#
# `core_abi_test.cpp` (2026-11-25) is the executed ABI regression harness for
# the white-box entry points: sizes, empty plaintext, malformed padding,
# exception containment. `make abi-test` compiles and runs it; the audit also
# runs it under ASan+UBSan.
KEPT_NATIVE = {"core.cpp", "whitebox_feistel.cpp", "simd_vm.c", "simd_vm_test.c",
               "pe_load_config.c", "enforcement.c", "core_abi_test.cpp"}

# What was removed. The code lives in git history (see
# archive/rust-runtime/README.md and archive/native/README.md for the
# recovery commands); the tree must not carry it again.
ARCHIVED_RUST_MODULES = {
    "branch_entangle", "cache_bound", "code_genome", "hpc_detect",
    "hw_entropy", "hwid_bind", "multicore_entangle", "oram", "rop",
    "rop_dispatch", "variant_pool", "cfg_mutation", "class_dispatch",
    "ssa_mutation", "state_isa", "per_exec_recompile", "self_healing",
}
ARCHIVED_PHASES = {
    "stage20_hpc_detect", "stage21_hw_entropy", "stage22_cache_bound",
    "stage23_branch_entangle", "stage24_multicore_entangle",
}
ARCHIVED_NATIVE = {
    "cross_process.c", "crypto_chain.c", "distributed_vm.c",
    "fragment_migration.c", "gpu_stub.c", "key_evolution.c",
    "microjit.c", "self_healing.c", "struct_random.c", "vm_stub.c",
    "stub_linux.cpp", "stub_win.cpp",
}

# Build files that may reference a kept native source.
BUILD_REFERERS = (
    "Makefile",
    "obfuscator/core/c_core_build.py",
    # The farm driver is a BUILD FILE: it emits the setup.py that compiles the
    # Windows payload extension, and it is the only place that references
    # native/pe_load_config.c (via FARM_DRIVER_DATA). Excluding it from this
    # list made the guard report a wired source as unreferenced.
    "obfuscator/core/utils.py",
    # The blob-build file: both native producers (build_local_cython and
    # compile_payload_to_cython) copy native/enforcement.c into the build
    # dir and add it to the compile command.
    "obfuscator/core/pipeline.py",
    "relay/build.rs",
    "relay/Cargo.toml",
    "scripts/build.py",
    "scripts/stages/stage03_compile.py",
)


def _without_comments(text):
    """Drop whole-line comments so a note about an archived file does not
    look like a build reference."""
    return "\n".join(
        ln for ln in text.splitlines() if not ln.lstrip().startswith("#")
    )


class TestRustReachability:
    def test_every_declared_module_is_reachable(self):
        from scripts.reachability import rust_callgraph as cg
        unreachable = cg.unreachable_modules()
        assert unreachable == set(), (
            "these modules are compiled but unreachable from init_runtime: "
            f"{sorted(unreachable)} — wire them or archive them"
        )

    def test_archived_modules_are_not_declared(self):
        from scripts.reachability import rust_callgraph as cg
        declared = cg.module_declarations()
        overlap = ARCHIVED_RUST_MODULES & declared
        assert not overlap, f"archived modules are still compiled: {sorted(overlap)}"

    def test_archived_modules_are_not_in_the_tree(self):
        """The tree must not carry dead code; history does."""
        present = [n for n in ARCHIVED_RUST_MODULES
                   if (ROOT / "runtime" / "src" / f"{n}.rs").exists()]
        assert present == [], f"archived modules are back in runtime/src: {sorted(present)}"

    def test_no_archive_directory_in_tree(self):
        """2026-12-05: the archive/ directory itself was removed from the
        tree (89 MB of superseded native/relay material, preserved in git
        history and in the operator's local backup). The tree must not
        carry dead code; history does -- that principle now covers the
        archive too. Its README rationales are in commit history."""
        assert not (ROOT / "archive").exists(), \
            "archive/ is back in the tree -- dead code belongs to history, not the checkout"


class TestNativeCorpus:
    def test_native_holds_only_kept_sources(self):
        present = {p.name for p in (ROOT / "native").glob("*.c")}
        present |= {p.name for p in (ROOT / "native").glob("*.cpp")}
        extra = present - KEPT_NATIVE
        assert not extra, (
            f"native/ contains sources the product does not build: {sorted(extra)}. "
            "Wire them or delete them -- history keeps the rest"
        )

    def test_kept_sources_are_referenced_by_the_build(self):
        """Require compilation-consumption structure, not prose substrings."""
        import ast

        # The C-core builder's actual source tuple is the input list passed
        # to the compiler; importing it tests the same object production uses.
        from obfuscator.core import c_core_build
        assert "native/core.cpp" in c_core_build.SOURCES
        assert "native/whitebox_feistel.cpp" in c_core_build.SOURCES

        # Makefile evidence must come from active recipe command lines, not
        # comments, target names, or documentation elsewhere in the file.
        def recipe_lines(target):
            lines = (ROOT / "Makefile").read_text().splitlines()
            collecting = False
            recipes = []
            for line in lines:
                if line.startswith(target + ":"):
                    collecting = True
                    continue
                if collecting and line and not line.startswith(("\t", " ")) \
                        and ":" in line:
                    break
                if collecting and line.startswith("\t"):
                    recipes.append(line.split("#", 1)[0])
            return "\n".join(recipes)

        assert "native/simd_vm.c" in recipe_lines("simd-vm-c")
        assert "native/simd_vm_test.c" in recipe_lines("simd-vm-c")
        assert "native/core_abi_test.cpp" in recipe_lines("abi-test")

        # pe_load_config.c is consumed by the farm driver's Extension sources;
        # the exact tuple entry is production data, not a prose mention.
        from obfuscator.core import utils as core_utils
        assert ("pe_load_config.c", "native/pe_load_config.c") in \
            core_utils.FARM_DRIVER_DATA

        # enforcement.c must occur inside the generated setup.py Extension
        # source list.  Extract the `setup_content` template AST node and
        # inspect its constant fragments: this is emitted compile code, not
        # comments, docstrings, dead branches, or prose.
        tree = ast.parse((ROOT / "obfuscator/core/pipeline.py").read_text())
        setup_templates = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue
            if not any(isinstance(target, ast.Name) and target.id == "setup_content"
                       for target in node.targets):
                continue
            values = node.value.values if isinstance(node.value, ast.JoinedStr) else [node.value]
            setup_templates.append("".join(
                part.value for part in values
                if isinstance(part, ast.Constant) and isinstance(part.value, str)))
        assert setup_templates, "pipeline no longer emits a setup_content template"
        enforcement_found = any(
            '"enforcement.c"],' in template for template in setup_templates)
        assert enforcement_found, (
            "native/enforcement.c is not in the emitted Extension compile-input list")

    def test_archived_sources_are_not_in_the_tree(self):
        present = [n for n in ARCHIVED_NATIVE if (ROOT / "native" / n).exists()]
        assert present == [], f"archived sources are back in native/: {sorted(present)}"

    def test_archived_sources_are_not_built(self):
        text = "\n".join(
            _without_comments((ROOT / rel).read_text(errors="replace"))
            for rel in BUILD_REFERERS
            if (ROOT / rel).exists()
        )
        # A real build path, not a mention: the READMEs deliberately name
        # these files.
        built = [n for n in ARCHIVED_NATIVE if f"native/{n}" in text]
        assert not built, f"archived sources are still referenced by the build: {sorted(built)}"



class TestArchivedPhases:
    """Five validation phases ran `cargo test` against archived modules.

    After the archive their filters matched zero tests, and `cargo test`
    exits 0 when nothing matches — so they logged "tests passed" while
    proving nothing. A green phase that runs nothing is worse than a
    red one.
    """

    def test_archived_phases_are_not_imported(self):
        build_py = (ROOT / "scripts" / "build.py").read_text()
        still = [n for n in ARCHIVED_PHASES if n in build_py]
        assert not still, f"archived phases still referenced by build.py: {sorted(still)}"

    def test_archived_phases_are_not_in_the_tree(self):
        present = [n for n in ARCHIVED_PHASES
                   if (ROOT / "scripts" / "stages" / f"{n}.py").exists()]
        assert present == [], f"archived phases are back: {sorted(present)}"

    def test_their_flags_are_removed_not_silently_accepted(self):
        """A flag that silently does nothing is the failure mode here.

        The five flags were deleted from the parser (commit 5cc8469), so the
        correct state is stronger than an "archived" log line: passing one is
        an argparse error. This test was written before that deletion and
        still demanded the old log strings; it now pins the removal instead.
        """
        import re

        build_py = (ROOT / "scripts" / "build.py").read_text()
        declared = set(re.findall(
            r'add_argument\(\s*"(--[a-z0-9][a-z0-9-]*)"', build_py))
        for flag in ("hpc_detect", "hw_entropy", "cache_bound",
                     "branch_entangle", "multicore_entangle"):
            opt = "--" + flag.replace("_", "-")
            assert opt not in declared, (
                f"{opt} is back in the parser; its native backend is archived")
            assert f'"{flag}: native backend archived' not in build_py, (
                f"{opt} still carries an archived-backend handler")


class TestNoOpFallbacks:
    def test_lowering_does_not_emit_errors_as_comments(self):
        """A failed instruction used to become `; ERROR: ...` while its
        result stayed in use. Check the source has no such handler."""
        src = (ROOT / "llvmgen" / "lower.py").read_text()
        assert '; ERROR: ' not in src, \
            "a lowering failure is being emitted as a comment again"
