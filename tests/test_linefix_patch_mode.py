"""LA-249 regression pin: --mode patch must produce materially different
behaviour from --mode full — the prompt asks for a unified diff of the
deobfuscation edits and main() writes a patch artifact, not a pretend
full-file rewrite."""
import importlib.util
import os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_ai_obfuscator():
    spec = importlib.util.spec_from_file_location(
        "ai_obfuscator_mod", os.path.join(REPO, "ai-obfuscator.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_full_and_patch_prompts_differ():
    mod = _load_ai_obfuscator()
    src = "print('hi')\n"
    full = mod._build_llm_prompt(src, mode="full")
    patch = mod._build_llm_prompt(src, mode="patch")
    assert full != patch, "patch mode emitted the full-mode prompt verbatim"


def test_patch_prompt_asks_for_unified_diff():
    mod = _load_ai_obfuscator()
    patch = mod._build_llm_prompt("x = 1\n", mode="patch")
    assert "unified diff" in patch
    assert "@@" in patch or "patch format" in patch
    # the whole-file rewrite instruction belongs to full mode only
    full = mod._build_llm_prompt("x = 1\n", mode="full")
    assert "unified diff" not in full


def test_both_modes_embed_the_source():
    mod = _load_ai_obfuscator()
    src = "print('embed me')\n"
    for mode in ("full", "patch"):
        assert src.strip() in mod._build_llm_prompt(src, mode=mode)


def test_patch_output_artifact_naming():
    """main() must not save a patch under a name implying deobfuscated code."""
    src = open(os.path.join(REPO, "ai-obfuscator.py"), encoding="utf-8").read()
    patch_branch = src.split('if args.mode == "patch":', 1)[1]
    # the patch branch ends at its `return`; do not bleed into full mode
    patch_branch = patch_branch.split("return", 1)[0]
    assert ".patch" in patch_branch
    assert "deobfuscated_" not in patch_branch, (
        "patch output must not use the whole-file deobfuscated_ naming")
