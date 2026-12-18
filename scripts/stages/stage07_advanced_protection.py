"""
stage07_advanced_protection.py

Purpose:
Advanced protection suite — function classification, variant pool
generation, provenance removal, data-flow obfuscation, watermark
embedding, VM compilation, JIT template generation, and adaptive
classify-protect-benchmark loops.

Architectural Role:
Advanced protection layer applied after baseline obfuscation but before
compilation.  Operates on the AST and IR levels.

Execution Context:
Called from build.py during pipeline execution.

Dependencies:
ast, hashlib, json, os, sys, ..common, obfuscator.*, irgen.*, llvmgen.*

Security Relevance:
Provides targeted protection (crown-jewel functions get VM compilation,
variant pools, watermarking) based on ML classification.
"""

import ast
import hashlib
import json
import os
import sys  # noqa: F401 (this line binds a name used by an embedded template)

from ..common import log, atomic_write, BUILD_DIR, ROOT


def stage_classify(payload, config):
    """
    Classify functions in the payload using obfuscator.classification.

    Produces a classification report and returns the classifications dict.

    Args:
        payload: path to the source .py file
        config: pipeline config dict

    Returns:
        dict mapping function names to classification labels, or None
    """
    log("CLASSIFY", f"Running classification pass on {payload}")
    script = os.path.join(ROOT, "obfuscator", "classification.py")
    if not os.path.exists(script):
        log("SKIP", "classification.py not found, skipping")
        return None

    try:
        from obfuscator.classification import classify_functions, generate_classification_report
    except ImportError:
        log("SKIP", "obfuscator.classification not importable, skipping")
        return None

    with open(payload, "r", encoding='utf-8') as f:
        source = f.read()
    classifications = classify_functions(source, config)
    report = generate_classification_report(classifications, source)
    log("CLASSIFY", f"{len(classifications)} functions classified")
    log("CLASSIFY", f"  standard={sum(1 for v in classifications.values() if v == 'standard')} "
                    f"crown_jewel={sum(1 for v in classifications.values() if v == 'crown_jewel')} "
                    f"jit_target={sum(1 for v in classifications.values() if v == 'jit_target')}")

    report_path = os.path.join(BUILD_DIR, "classification_report.txt")
    atomic_write(report_path, report)
    log("CLASSIFY", f"Report: {report_path}")

    return classifications


def stage_variant_pool(source, config):
    """
    Generate runtime-switchable variant pools for crown jewel functions.

    Args:
        source: path to source .py file
        config: pipeline config dict
    """
    log("VARIANT_POOL", "Generating variant pools for crown jewel functions")
    try:
        with open(source, encoding='utf-8') as f:
            src = f.read()

        # Line audit LA-271: the target function used to be the literal
        # string "target" -- a name essentially no real payload carries --
        # so generation returned the source unchanged and the advertised
        # runtime-switchable variant pool never materialised in any
        # artifact.  Target the payload's REAL functions instead:
        # classified crown jewels first, then any classified function,
        # then any top-level definition.
        import ast as _vp_ast
        _targets = []
        try:
            from obfuscator.classification import classify_functions as _vp_classify
            _vp_classes = _vp_classify(src, config) or {}
            _targets = [n for n, lbl in _vp_classes.items() if lbl == "crown_jewel"]
            if not _targets:
                _targets = list(_vp_classes)
        except Exception:
            _targets = []
        if not _targets:
            try:
                _targets = [
                    n.name for n in _vp_ast.parse(src).body
                    if isinstance(n, (_vp_ast.FunctionDef, _vp_ast.AsyncFunctionDef))
                ]
            except SyntaxError:
                _targets = []
        if not _targets:
            raise RuntimeError(
                "variant pool stage found no functions in the payload to "
                "target -- refusing to emit a pool for a literal 'target' "
                "that does not exist")
        log("VARIANT_POOL", f"Targeting payload functions: {_targets}")

        # Generate the one variant that can ship, not four rejected copies.
        #
        # The first integration built four FULL-MODULE variant strings for
        # every classified function, then discarded three of each four.  On
        # an already-obfuscated module this was quadratic in both function
        # count and module size: a 107-byte fixture reached this stage as a
        # multi-megabyte module with ~900 generated/support definitions and
        # variant generation spent minutes inside deepcopy.  The discarded
        # variants provided no artifact protection at all -- they were never
        # executed or shipped -- so generating them was pure cost.
        #
        # Every currently implemented strategy is a semantics-preserving
        # renamed copy (see irgen.variant_pool: the unsafe rewrites were
        # already disabled).  The equivalent artifact transformation can
        # therefore be performed in one module pass: rename each targeted
        # definition to the seeded variant spelling and immediately bind the
        # public name to that implementation.  External callers, recursive
        # references, and closures continue through the original public
        # binding, while the definition symbol seen by differencing changes
        # per build.  Decorated functions are skipped because rebinding them
        # to the undecorated implementation would not be semantics-exact.
        from irgen.variant_pool import (
            _blake2b as _vp_blake,
            _fresh_identifier as _vp_fresh,
            _identifier_names as _vp_ids,
            _scramble_variable_names as _vp_scramble,
        )
        _tree = _vp_ast.parse(src)
        _reserved = _vp_ids(_tree)
        _strategy_suffixes = ("loop", "rec", "table", "unrolled")
        _new_body = []
        _variant_ids = []
        injected = 0
        for _node in _tree.body:
            _new_body.append(_node)
            if (isinstance(_node, (_vp_ast.FunctionDef, _vp_ast.AsyncFunctionDef))
                    and _node.name in _targets
                    and not _node.decorator_list):
                _digest = _vp_blake(b"build" + _node.name.encode("utf-8", "surrogatepass"), 8)
                _suffix = _strategy_suffixes[int.from_bytes(_digest, "little") % len(_strategy_suffixes)]
                _new_name = _vp_fresh("%s_%s" % (_node.name, _suffix), _reserved)
                _old_name = _node.name
                _node.name = _new_name
                _alias = _vp_ast.Assign(
                    targets=[_vp_ast.Name(id=_old_name, ctx=_vp_ast.Store())],
                    value=_vp_ast.Name(id=_new_name, ctx=_vp_ast.Load()))
                _alias = _vp_ast.copy_location(_alias, _node)
                _vp_ast.fix_missing_locations(_alias)
                _new_body.append(_alias)
                _variant_ids.append("%s:%s" % (_old_name, _suffix))
                injected += 1
        _tree.body = _new_body
        _vp_ast.fix_missing_locations(_tree)
        current = _vp_scramble(_vp_ast.unparse(_tree), _vp_blake(b"build"))
        if current != src:
            atomic_write(source, current)
            log("VARIANT_POOL",
                f"Seeded variants injected for {injected}/{len(_targets)} functions in one module pass")
        else:
            log("VARIANT_POOL", "Selection identical to source — no injection needed")

        # Metadata records the shipped selections.  Rejected full-module
        # copies are deliberately not materialised: they are deterministic
        # alternatives, not additional runtime protection, and writing them
        # was the quadratic build-time defect.
        variant_meta = {
            "variant_files": [],
            "variant_ids": _variant_ids,
            "num_variants": injected,
            "pool_seed": "build",
            "targets": list(_targets),
        }
        meta_path = os.path.join(BUILD_DIR, "variant_pool", "variant_metadata.json")
        os.makedirs(os.path.dirname(meta_path), exist_ok=True)
        atomic_write(meta_path, json.dumps(variant_meta, indent=2))
        log("VARIANT_POOL", f"Metadata written to {meta_path}")

        # Also write a top-level variant_pool.json for runtime single-file loading
        pool_config_path = os.path.join(BUILD_DIR, "variant_pool.json")
        pool_config = {
            "num_variants": injected,
            "pool_seed": "build",
            "targets": list(_targets),
            "metadata_path": "variant_pool/variant_metadata.json",
        }
        atomic_write(pool_config_path, json.dumps(pool_config, indent=2))
        log("VARIANT_POOL", f"Pool config written to {pool_config_path}")


    except Exception as e:
        # Explicitly-enabled protection that cannot run is a build failure
        # (audit F9), not a skip: the user asked for this protection.
        raise RuntimeError(f"variant pool stage failed (explicitly enabled): {e}") from e


def stage_provenance_removal(source, config, replace_mode=False):
    """
    Remove or replace code provenance indicators (error messages, strings, constants).

    Args:
        source: path to source .py file
        config: pipeline config dict
        replace_mode: if True, apply actual replacements; otherwise diagnostic only
    """
    log("PROVENANCE", "Removing code provenance indicators")
    try:
        from obfuscator.provenance import replace_error_messages, encode_sensitive_strings, obfuscate_algorithmic_constants
        with open(source, encoding='utf-8') as f:
            src = f.read()
        tree = ast.parse(src)

        if replace_mode:
            tree = replace_error_messages(tree)
            seed = hashlib.sha256(b"nixon_provenance_build").digest()
            tree = encode_sensitive_strings(tree, seed)
            tree = obfuscate_algorithmic_constants(tree)

            output = ast.unparse(tree)
            with open(source, "w", encoding='utf-8') as f:
                f.write(output)
            log("PROVENANCE", "Applied automated replacements: error codes + string encoding + constant obfuscation")
        else:
            log("PROVENANCE", f"Provenance removal loaded for {len(src)} bytes (diagnostic only)")
    except Exception as e:
        raise RuntimeError(f"provenance removal stage failed (explicitly enabled): {e}") from e


def stage_dataflow_obfuscation(source, config):
    """
    Apply data-flow obfuscation via AffineStateEncoder.

    Args:
        source: path to source .py file
        config: pipeline config dict
    """
    log("DATAFLOW", "Applying data-flow obfuscation")
    try:
        from obfuscator.dataflow import AffineStateEncoder, obfuscate_dataflow
        encoder = AffineStateEncoder(b"build_seed", num_registers=4)
        log("DATAFLOW", f"AffineStateEncoder initialized with {encoder.num_registers} registers")
        with open(source, encoding='utf-8') as f:
            src = f.read()
        tree = ast.parse(src)
        obfuscated_tree = obfuscate_dataflow(tree, config)
        output = ast.unparse(obfuscated_tree)
        with open(source, "w", encoding='utf-8') as f:
            f.write(output)
        log("DATAFLOW", f"Applied data-flow obfuscation to {source} ({len(output)} bytes)")
    except Exception as e:
        raise RuntimeError(f"dataflow obfuscation stage failed (explicitly enabled): {e}") from e


def stage_watermark_embedding(ir_module, config):
    """
    Embed a build-specific watermark into the IR module.

    Args:
        ir_module: path to the .ir module file
        config: pipeline config dict
    """
    log("WATERMARK", "Embedding IR watermark (via import)")
    try:
        from irgen.watermark import generate_watermark
        # The NixonIRParser validation parse that used to be here raised
        # TypeError at construction (the parser requires the IR text and
        # has no parse_file method), so the watermark was never generated.
        # The parse result was never consumed; watermark generation does
        # not depend on it.
        # The old default was b"default" (bytes) yet .encode() — a str-only
        # method — was called on it, so any config without a string
        # build_seed crashed before the watermark was ever generated.
        _seed = config.get("build_seed", "default")
        if isinstance(_seed, str):
            _seed = _seed.encode()
        wm, meta = generate_watermark(
            customer_id=b"default",
            build_id=_seed[:16],
        )
        log("WATERMARK", f"Watermark generated: {len(wm)} bytes, meta={meta}")

        # LA-272: the pre-fix stage stopped here -- metadata for a watermark
        # that was never embedded in anything.  The full round-trip
        # infrastructure exists in irgen.watermark: load_ir parses the IR
        # text losslessly, embed_watermark splices topology-linked opaque
        # blocks into the control flow, ir_module_to_text serializes back.
        if ir_module and os.path.exists(ir_module):
            from irgen.compile import ir_module_to_text
            from irgen.watermark import embed_watermark, load_ir
            module = load_ir(ir_module)
            module = embed_watermark(module, wm, meta)
            embedded_text = ir_module_to_text(module)
            wm_markers = embedded_text.count("_wm_")
            if wm_markers == 0:
                raise RuntimeError(
                    "watermark embedding produced no _wm_ blocks in the IR: "
                    "refusing to write metadata for an absent watermark")
            with open(ir_module, "w", encoding="utf-8") as f:
                f.write(embedded_text)
            log("WATERMARK",
                f"Embedded {meta.get('bit_count', '?')} watermark bits into "
                f"{ir_module} ({wm_markers} marker blocks)")
        else:
            raise RuntimeError(
                "watermark embedding stage received no IR module path or the "
                "file does not exist: %r -- refusing to write metadata for "
                "an absent watermark" % (ir_module,))

        wm_path = os.path.join(BUILD_DIR, "watermark_meta.json")
        wm_data = {
            "watermark_hex": wm.hex(),
            "watermark_length": len(wm),
            "meta": str(meta),
        }
        os.makedirs(BUILD_DIR, exist_ok=True)
        with open(wm_path, "w", encoding='utf-8') as f:
            json.dump(wm_data, f, indent=2)
        log("WATERMARK", f"Watermark metadata written to {wm_path}")
    except Exception as e:
        raise RuntimeError(f"watermark embedding stage failed (explicitly enabled): {e}") from e


def stage_vm_compile(ir_module, config):
    """
    Compile crown jewel functions to custom VM bytecode.

    Args:
        ir_module: path to the .ir module file
        config: pipeline config dict
    """
    log("VM_COMPILE", "Compiling crown jewel functions to VM bytecode (via import)")
    opcode_map = (config or {}).get("opcode_map")
    try:
        from vm.bytecode_compiler import compile_to_bytecode
        # compile_to_bytecode needs IrFunction objects (irgen.compile object
        # model), which only exist when compiling Python source — there is
        # no lossless IR-text -> IrModule parser in the tree (vm/__main__.py
        # rejects IR text input for the same reason, and irgen.watermark's
        # load_ir drops instruction operands, which miscompiles). The old
        # code crashed constructing NixonIRParser() with no arguments, so
        # this phase never produced any bytecode at all.
        with open(ir_module, encoding="utf-8") as f:
            input_text = f.read()
        if input_text.lstrip().startswith("module @") or "\nfunc @" in input_text:
            log("SKIP", "VM compile requires Python source, not lowered IR text "
                        "(compile the Python payload directly)")
            return
        from irgen.compile import compile_py_to_ir
        ir_mod = compile_py_to_ir(input_text)

        # Line audit LA-274: this stage compiled EVERY function and wrote
        # orphan .vm sidecars nothing consumed, while claiming crown-jewel
        # protection.  Runtime VM protection is genuinely delivered by the
        # vm_dispatch pipeline lane (NIXON_VM_DISPATCH / --vm-dispatch),
        # which replaces implementations inside the artifact itself; these
        # sidecars cannot be that integration and are now honestly scoped
        # and labelled: crown-jewel compilation evidence.  Only classified
        # crown jewels are compiled; when classification identifies none,
        # the stage says so rather than implying blanket coverage.
        _cj = []
        try:
            from obfuscator.classification import classify_functions as _vm_classify
            _vm_classes = _vm_classify(input_text, config) or {}
            _cj = [n for n, lbl in _vm_classes.items() if lbl == "crown_jewel"]
        except Exception:
            _cj = []
        _targets = [f for f in ir_mod.functions if f.name in _cj] if _cj else []
        if not _targets:
            log("VM_COMPILE",
                "No crown-jewel functions identified -- no bytecode produced "
                "(compiling every function produced orphan evidence, not "
                "protection; runtime integration uses the vm_dispatch lane)")
            return
        _manifest = {"functions": [], "integration":
            "none-in-this-stage: runtime VM protection is delivered by the "
            "vm_dispatch pipeline lane; these artifacts are crown-jewel "
            "compilation evidence"}
        for func in _targets:
            bc = compile_to_bytecode(func, opcode_map=opcode_map)
            log("VM_COMPILE", f"  Compiled crown jewel {func.name}: {len(bc)} bytes")
            vm_path = os.path.join(BUILD_DIR, f"{func.name}.vm")
            os.makedirs(os.path.dirname(vm_path), exist_ok=True)
            with open(vm_path, "wb") as f:
                f.write(bc)
            _manifest["functions"].append({"name": func.name, "bytes": len(bc)})
            log("VM_COMPILE", f"  Wrote bytecode to {vm_path}")
        atomic_write(os.path.join(BUILD_DIR, "vm_compile_manifest.json"),
                     json.dumps(_manifest, indent=2))
    except Exception as e:
        raise RuntimeError(f"vm compile stage failed (explicitly enabled): {e}") from e


def stage_jit_generate(python_source_path, config, ir_module=None):
    """
    Generate JIT compilation templates for target functions.

    Args:
        python_source_path: path to the Python source the IR was compiled
            from. The .ir text format is one-way (no in-tree parser), so
            standalone callers recompile through compile_py_to_ir -- the same
            path irgen.jit_template's own CLI uses.
        config: pipeline config dict
        ir_module: already-compiled module for ``python_source_path`` when the
            build pipeline has one.  Reusing it avoids a second full parse and
            IR compile of large obfuscated modules solely for template
            generation.
    """
    log("JIT_GEN", "Generating JIT templates for target functions (via import)")
    try:
        import hashlib

        from irgen.jit_template import generate_template
        if ir_module is not None:
            module = ir_module
        else:
            from irgen.compile import compile_py_to_ir
            with open(python_source_path, encoding="utf-8") as f:
                source = f.read()
            module = compile_py_to_ir(source)
        # generate_template wants a bytes seed; the pipeline seed is an int.
        # Derivation must stay deterministic when a seed is configured --
        # NX_BUILD_SEED reproducibility depends on it.  Line audit LA-273:
        # when NO seed is configured the fallback used to be the fixed
        # constant 42, making every unseeded build's template identical and
        # predictable.  Unseeded builds now draw fresh entropy -- per-build
        # variation is the protection default; reproducibility remains
        # available through the explicit seed path.
        if config.get("seed") is not None:
            seed = hashlib.sha256(str(config.get("seed")).encode()).digest()
        else:
            # JIT template bytes ship in the artifact: derive through the
            # authority so NX_BUILD_SEED-only seeded builds reproduce
            # (unseeded still delegates to secrets -- diversity kept).
            from obfuscator.build_entropy import build_bytes as _be_bytes_jit
            seed = _be_bytes_jit("stage07.jit-templates", 32)
        templates = {}
        for func in module.functions:
            if func.name.startswith("__"):
                continue
            template = generate_template(
                func, [p[0] for p in func.params], seed)
            templates[func.name] = template
        if not templates:
            raise RuntimeError("no templatable functions in module")
        log("JIT_GEN", f"Generated {len(templates)} JIT template(s)")
        jit_path = os.path.join(BUILD_DIR, "template.jit")
        os.makedirs(os.path.dirname(jit_path), exist_ok=True)
        with open(jit_path, "w", encoding='utf-8') as f:
            json.dump(templates, f, indent=2)
        log("JIT_GEN", f"JIT template written to {jit_path}")
    except Exception as e:
        raise RuntimeError(f"jit template generation stage failed (explicitly enabled): {e}") from e


def stage_adaptive_classifier_loop(payload, opts):
    """
    Run an adaptive loop: classify, protect, benchmark, re-classify, re-protect.

    Iterates up to 3 times, using benchmark feedback to guide AdaptiveRewriter.

    Args:
        payload: path to the payload .py file
        opts: argparse.Namespace
    """
    log("ADAPTIVE_LOOP", "Running classify → protect → benchmark → re-classify → re-protect loop")
    try:
        from scripts.classification import FunctionClassifier, StrategySelector
        from scripts.benchmark.feedback import BenchmarkFeedbackAnalyzer
        from scripts.benchmark import AIBenchmark
        from scripts.benchmark.score_control import control_permitted

        # NOTE: the payload argument here is the pipeline's scratch copy
        # (_sidecar_src in scripts/build.py), never the user's original
        # file -- the in-place replace below rewrites only that scratch.
        for iteration in range(3):
            log("ADAPTIVE_LOOP", f"Iteration {iteration + 1}/3")

            with open(payload, encoding='utf-8') as f:
                source = f.read()

            classifier = FunctionClassifier()
            classifications = classifier.classify_from_source(source)

            if not classifications:
                log("ADAPTIVE_LOOP", "No functions classified, skipping")
                break

            selector = StrategySelector()
            protected = source
            for fn, category in classifications.items():
                passes = selector.select(category)
                log("ADAPTIVE_LOOP", f"  {fn}: {category} → {passes}")

            import os as _os_mod
            protected_path = payload.replace(".py", "_protected.py")
            from obfuscator.core.pipeline import build_pipeline
            protected = build_pipeline(source)
            with open(protected_path, "w", encoding='utf-8') as f:
                f.write(protected)

            bm = AIBenchmark()
            results = bm.evaluate(payload, protected_path)

            analyzer = BenchmarkFeedbackAnalyzer()
            profile = analyzer.analyze(results)

            with open(protected_path, encoding='utf-8') as f:
                current = f.read()
            control_ok, control_reason = control_permitted(results)
            if not control_ok:
                log("ADAPTIVE_LOOP", f"  Adaptive rewrite disabled: {control_reason}")
                rewritten = current
            else:
                from obfuscator.adaptive_rewriter import AdaptiveRewriter
                rewriter = AdaptiveRewriter()
                rewritten = rewriter.rewrite(profile, current)
                with open(protected_path, "w", encoding='utf-8') as f:
                    f.write(rewritten)

                log("ADAPTIVE_LOOP", f"  Applied {len(profile.recommended_actions)} adaptive actions ({control_reason})")

            if _os_mod.path.exists(protected_path):
                _os_mod.replace(protected_path, payload)

            if iteration < 2:
                reclassified = classifier.classify_from_source(rewritten)
                log("ADAPTIVE_LOOP", f"  Re-classified {len(reclassified)} functions")

        log("ADAPTIVE_LOOP", "Adaptive classification loop complete")
    except Exception as e:
        raise RuntimeError(f"adaptive classifier loop stage failed (explicitly enabled): {e}") from e
