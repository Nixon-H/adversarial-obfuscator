"""LA-182 regression pins: misleading imports must be statically present
but must never execute third-party import-time code."""
import ast
import sys


def _transformed(source="x = 1\n"):
    from obfuscator.adaptive_rewriter import AdaptiveRewriter
    return AdaptiveRewriter()._inject_misleading_imports(ast.parse(source))


def test_imports_statically_present():
    # the deception value is static analysis surface: import machinery
    # referencing plausible security/networking libraries must survive
    # in the compiled code objects.
    tree = _transformed()
    ns = {}
    exec(compile(tree, "<t>", "exec"), ns)
    fn = ns["_nixon_misleading_imports"]
    names = fn.__code__.co_names
    for lib in ("cryptography", "requests", "ssl", "nacl"):
        assert lib in names


def test_no_third_party_code_executes():
    # LA-182: when the packages are installed, real import-time init used
    # to run at module scope. Execution of the transformed module must
    # import nothing at all.
    tree = _transformed()
    before = set(sys.modules)
    exec(compile(tree, "<t>", "exec"), {})
    leaked = [m for m in (set(sys.modules) - before)
              if m.split(".")[0] in ("cryptography", "requests", "ssl", "nacl")]
    assert leaked == []


def test_behavior_environment_independent():
    # the old swallowed-ImportError shape made behavior depend on what the
    # host happened to have installed; the never-called function shape is
    # identical on every host -- the module body carries no import opcode
    # for the misleading libraries.
    tree = _transformed()
    modcode = compile(tree, "<t>", "exec")
    import dis
    ops = [i.opname for i in dis.get_instructions(modcode)]
    assert "IMPORT_NAME" not in ops
