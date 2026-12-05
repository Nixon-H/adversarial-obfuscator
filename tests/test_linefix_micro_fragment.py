"""LA-553/LA-554: micro-fragment sandbox ineffective, fragments unexecutable.

LA-553: _SAFE_BUILTINS passed AS the exec globals -- Python injects the
real full builtins into any globals lacking __builtins__, so the
sandbox was decorative (open/__import__/eval fully available).
LA-554: byte-size line splitting broke syntax across indentation-
dependent blocks; fragmented real code could never execute.  Now:
statement-boundary splitting via ast, one shared namespace with the
safe set correctly nested.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_sandbox_blocks_dangerous_builtins():
    from scripts.fragment.micro_fragment import MicroFragmentExecutor
    ex = MicroFragmentExecutor(master_key=b"m" * 32)
    import pytest
    with pytest.raises(RuntimeError):
        ex.execute_all("secret = open('/etc/passwd').read()\n")


def test_sandbox_blocks_import():
    from scripts.fragment.micro_fragment import MicroFragmentExecutor
    ex = MicroFragmentExecutor(master_key=b"m" * 32)
    import pytest
    with pytest.raises(RuntimeError):
        ex.execute_all("os = __import__('os')\n")


def test_safe_builtins_positive_control():
    """No feature removal: legitimate fragments still execute."""
    from scripts.fragment.micro_fragment import MicroFragmentExecutor
    ex = MicroFragmentExecutor(master_key=b"m" * 32)
    ns = ex.execute_all("vals = sorted([3, 1, 2])\ntotal = sum(vals)\n")
    assert ns["total"] == 6


def test_multiblock_code_executes():
    """LA-554: indentation-dependent blocks fragment AND run correctly."""
    from scripts.fragment.micro_fragment import MicroFragmentExecutor
    code = ("def helper(x):\n    return x * 2\n\n"
            "output = helper(21)\n")
    ex = MicroFragmentExecutor(master_key=b"m" * 32, fragment_size=24)
    ns = ex.execute_all(code)
    assert ns["output"] == 42


def test_fragments_syntactically_valid():
    """Every fragment is independently compilable."""
    from scripts.fragment.micro_fragment import (
        MicroFragmentExecutor, _xor_encrypt, _derive_sequence_key)
    code = ("def f(x):\n    if x:\n        return 1\n    return 0\n\n"
            "y = f(1)\n")
    ex = MicroFragmentExecutor(master_key=b"m" * 32, fragment_size=16)
    ex.fragment_code(code)
    for frag in ex.fragments:
        key = _derive_sequence_key(ex.master_key, frag.index)
        plain = _xor_encrypt(frag.encrypted, key).decode("utf-8")
        compile(plain, "<frag>", "exec")  # raises SyntaxError if invalid
