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
