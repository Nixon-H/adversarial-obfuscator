"""Native helper-name obscuring regression tests."""

import ast

from obfuscator.native_names import obscure_native_helper_names


def test_lowering_kernel_and_integrity_helpers_rename_consistently():
    src = (
        "def _nxk_len(x):\n"
        "    return len(x)\n"
        "def _nx_verify():\n"
        "    return True\n"
        "def _nx_baseline():\n"
        "    return _nx_verify()\n"
        "def use(x):\n"
        "    return _nxk_len(x)\n"
        "result = use([1, 2])\n"
    )
    out, mapping = obscure_native_helper_names(src, seed=b"n" * 32)
    assert set(mapping) == {"_nxk_len", "_nx_verify", "_nx_baseline"}
    assert "_nxk_len" not in out
    assert "_nx_verify" not in out
    assert "_nx_baseline" not in out
    for new in mapping.values():
        assert new.startswith("_nx") and new.isidentifier()
    ns = {}
    exec(compile(out, "<native-helper-names>", "exec"), ns)
    assert ns["result"] == 2


def test_public_and_user_private_names_are_not_rewritten():
    src = (
        "def _payload_private():\n"
        "    return 3\n"
        "def public_api():\n"
        "    return _payload_private()\n"
    )
    out, mapping = obscure_native_helper_names(src, seed=b"p" * 32)
    assert mapping == {}
    assert ast.unparse(ast.parse(out)) == ast.unparse(ast.parse(src))


def test_generated_names_do_not_collide_with_existing_bindings():
    src = (
        "_nx16e92a47dd5f6cd26e = 1\n"
        "def _nxk_print(x):\n"
        "    print(x)\n"
        "_nxk_print(_nx16e92a47dd5f6cd26e)\n"
    )
    out, mapping = obscure_native_helper_names(src, seed=b"n" * 32)
    assert mapping["_nxk_print"] != "_nx16e92a47dd5f6cd26e"
    exec(compile(out, "<native-helper-collision>", "exec"), {})


def test_lowering_kernel_rename_survives_vm_dispatch_serialization():
    """VM tables serialize global targets as strings.  The kernel rename must
    therefore happen before dispatch construction; otherwise only the AST
    definitions are renamed and the virtualized caller dies with NameError."""
    import contextlib
    import io

    from obfuscator.core.sources import apply_ast_mutation

    src = "def f(x):\n    return len(x)\nprint(f([1, 2, 3]))\n"
    opts = {
        "lowering": "all",
        "vm_dispatch": "a",
        "cfg_flatten": False,
        "opaque_predicates": False,
        "exception_flow": False,
        "fragment_strings": False,
        "mba_subs": False,
        "obf_calls": False,
        "bogus_exceptions": False,
        "split_vars": False,
        "unfold_constants": False,
        "strip_meta": False,
        "dynamic_code": False,
        "enhanced_junk": False,
        "break_decompiler": False,
        "code_checksums": False,
        "unicode_ids": False,
        "symbol_rename": True,
        "temporal_redundancy": False,
        "anti_rea": False,
        "_native_helper_seed": b"x" * 32,
    }
    out, _ = apply_ast_mutation(src, opts, strict=False)  # isolated unit-test composition seam: strict mode is the fail-closed production path
    assert "_nxk_len" not in out
    assert "_code = ((" in out
    ns = {"__name__": "__vm_lowering_rename_test__"}
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(out, "<vm-lowering-rename>", "exec"), ns)
    assert buf.getvalue() == "3\n"


def test_late_native_pass_can_skip_serialized_kernel_names():
    src = "def _nxk_len(x):\n    return len(x)\nresult = _nxk_len([1])\n"
    out, mapping = obscure_native_helper_names(
        src, seed=b"s" * 32, include_kernel=False)
    assert mapping == {}
    assert "_nxk_len" in out
