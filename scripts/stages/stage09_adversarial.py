"""
stage09_adversarial.py

Purpose:
Adversarial self-improvement loop and adversarial injection.  The
adversarial loop uses a DeobfuscationAgent to score the obfuscated IR
and evolves the compiler config if the deobfuscation score is below
threshold.  Adversarial injection adds dead-code and prompt-injection
payloads into the obfuscated source.

Architectural Role:
Runs after baseline obfuscation.  The loop improves obfuscation quality
iteratively; the injection phase poisons the final payload.

Execution Context:
Called from build.py during pipeline execution.

Dependencies:
json, os, time, ..common, scripts.deobfuscation_agent,
scripts.compiler_mutation, obfuscator.adversarial

Security Relevance:
Raises the effective obfuscation strength by adversarial training
and poisons the payload against LLM-based deobfuscation.
"""

import json
import os
import time

from ..common import log, atomic_write, BUILD_DIR, DEFAULT_CONFIG


def stage_adversarial_loop(ir_path, opts):
    """
    Run the adversarial self-improvement loop.

    Scores the obfuscated IR, evolves the compiler config if the
    deobfuscation threshold is not met, and saves evolution history.

    Args:
        ir_path: path to the .ir file to analyze
        opts: argparse.Namespace with deobfuscation_threshold, evolution_iterations
    """
    log("ADVERSARIAL", "Running adversarial self-improvement loop...")

    try:
        from scripts.deobfuscation_agent import DeobfuscationAgent
        from scripts.compiler_mutation import CompilerMutationEngine
    except ImportError:
        log("SKIP", "deobfuscation_agent or compiler_mutation not importable")
        return

    threshold = opts.deobfuscation_threshold
    evolution_iterations = opts.evolution_iterations

    ad_config = {}
    if os.path.exists(DEFAULT_CONFIG):
        with open(DEFAULT_CONFIG, "r", encoding='utf-8') as f:
            default = json.load(f)
        ad_config = default.get("shadow_compiler", {}).get("adversarial_loop", {})
        if not ad_config.get("enabled", False) and not opts.adversarial_loop:
            log("SKIP", "Adversarial loop not enabled")
            return

    agent = DeobfuscationAgent(ad_config)
    report = agent.analyze_obfuscated_ir(ir_path)
    feedback = agent.generate_feedback(report)

    score = report.deobfuscation_score
    log("ADVERSARIAL", f"Deobfuscation score: {score:.2f} (threshold: {threshold})")

    if score < threshold:
        log("ADVERSARIAL", f"Score below threshold — evolving compiler config ({evolution_iterations} iterations)")

        comp_cfg = {}
        if os.path.exists(DEFAULT_CONFIG):
            with open(DEFAULT_CONFIG, "r", encoding='utf-8') as f:
                comp_cfg = json.load(f).get("shadow_compiler", {})

        engine = CompilerMutationEngine(comp_cfg)
        evolved_config = comp_cfg

        for i in range(evolution_iterations):
            evolved_config = engine.evolve(evolved_config, feedback)
            log("ADVERSARIAL", f"  Evolution step {i+1}: weaknesses={feedback['weaknesses']}")

        history_path = ad_config.get("history_file", os.path.join(BUILD_DIR, "adversarial_evolution_history.json"))
        os.makedirs(os.path.dirname(history_path) if os.path.dirname(history_path) else ".", exist_ok=True)

        history = []
        if os.path.exists(history_path):
            try:
                with open(history_path, "r", encoding='utf-8') as f:
                    history = json.load(f)
            except (json.JSONDecodeError, IOError):
                history = []

        history.append({
            "timestamp": time.time(),
            "iteration": len(history),
            "score": score,
            "threshold": threshold,
            "feedback": feedback,
            "config_snapshot": evolved_config,
        })

        atomic_write(history_path, json.dumps(history, indent=2))

        log("ADVERSARIAL", f"Evolution history saved to {history_path}")
        # Line audit LA-277: the evolved config used to die here --
        # appended to history and never applied anywhere, so the
        # advertised self-improvement loop left the artifact unchanged.
        # The stage now returns it; the driver applies the obfuscator
        # feature portion as a strengthening re-obfuscation pass.
        return evolved_config
    else:
        log("ADVERSARIAL", "Score above threshold — no mutation needed")

    log("ADVERSARIAL", "Adversarial loop complete")
    return None




def stage_adversarial_injection(payload, output, opts):
    """
    Inject adversarial dead code and prompt-injection patterns into the payload.

    Args:
        payload: path to input .py file
        output: path for the modified output
        opts: argparse.Namespace with adversarial_level and advanced-protection config
    """
    log("ADVERSARIAL_INJ", "Running adversarial injection (dead code + prompt injection)...")

    protection_cfg = vars(opts).get("_advanced_protection_cfg", {})

    enabled = (protection_cfg.get("enabled", False) and protection_cfg.get("features", {}).get("adversarial", False)) or getattr(opts, "adversarial_injection", False)
    if not enabled:
        log("SKIP", "Adversarial injection not enabled (enable via --advanced-protection or --adversarial-injection)")
        return

    try:
        from obfuscator.adversarial import inject_adversarial_code
    except ImportError:
        log("SKIP", "obfuscator.adversarial not importable, skipping")
        return

    with open(payload, "r", encoding='utf-8') as f:
        source = f.read()

    level = getattr(opts, "adversarial_level", 3)
    # `hash()` of a str is randomised PER PROCESS (PYTHONHASHSEED), so this seed
    # changed on every build and two identical commands produced different
    # artefacts. That is why a failure seen in CI could never be rebuilt here.
    # With --seed the build is reproducible; without it, diversity is kept by
    # deriving from the process's own random source rather than a moving hash.
    _explicit = getattr(opts, "seed", None)
    if _explicit is not None:
        seed = int(_explicit) & 0xFFFFFFFF
    else:
        # The injected decoys ship in the artifact: honour NX_BUILD_SEED-only
        # seeding as well as --seed by drawing through the entropy authority
        # (unseeded still delegates to secrets -- diversity preserved).
        from obfuscator.build_entropy import build_seed_int as _be_seed_int
        seed = _be_seed_int("stage09.adversarial-injection", 32)

    modified = inject_adversarial_code(source, {
        "seed": seed,
        "level": level,
        "dead_code_types": ["all"],
        "prompt_injection": True,
    })

    atomic_write(output, modified)

    size = os.path.getsize(output)
    log("ADVERSARIAL_INJ", f"Done: {size/1024:.1f}KB (injected into obfuscated payload)")
