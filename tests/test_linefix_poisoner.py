"""LA-780/781 regression pins: deterministic dead paths, docstring-safe inert imports."""
import ast
import sys

sys.path.insert(0, ".")
from scripts.provenance.poisoner import ProvenancePoisoner


def _make():
    import inspect
    sig = list(inspect.signature(ProvenancePoisoner.__init__).parameters)
    return ProvenancePoisoner(seed=42) if "seed" in sig else ProvenancePoisoner()


def test_la780_predicate_provably_dead():
    # the evenness opaque predicate must be false for every integer
    assert all(not ((x * (x + 1)) % 2 == 1) for x in range(-500, 500))


def test_la780_no_process_hash_in_injection():
    src = open("scripts/provenance/poisoner.py").read()
    region = src.split("_generate_believable_dead_paths")[1]
    assert "hash(str(" not in region.split("def ")[1]


def test_la780_deterministic_string_naming():
    src = open("scripts/provenance/poisoner.py").read()
    assert "hash(s) & 0xFFFFFFFF" not in src
    assert "sha256" in src


def test_la780_output_deterministic():
    src = "def work(x):\n    return x * 2\n"
    outs = []
    for _ in range(2):
        p = _make()
        tree = ast.parse(src)
        outs.append(ast.unparse(p.poison_with_storylines(tree, ["license"])))
    assert outs[0] == outs[1]


def test_la781_docstring_preserved():
    lines = ['"""module docstring"""', "def work(x):", "    return x"]
    src = "\n".join(lines) + "\n"
    p = _make()
    out = ast.unparse(p.poison_with_storylines(ast.parse(src), ["license"]))
    ns = {}
    exec(out, ns)
    assert ns.get("__doc__") == "module docstring"


def test_la781_imports_never_execute():
    src = open("scripts/provenance/poisoner.py").read()
    region = src.split("LA-781")[1].split("for s in storyline")[0] if "LA-781" in src else ""
    assert "ast.If(" in region, "imports must sit behind a never-true guard"


def test_la781_original_function_intact():
    src = "def work(x):\n    return x * 2\n"
    p = _make()
    out = ast.unparse(p.poison_with_storylines(ast.parse(src), ["license"]))
    ns = {}
    exec(out, ns)
    assert ns["work"](21) == 42
