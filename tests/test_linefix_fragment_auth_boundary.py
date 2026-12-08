"""LA-552/LA-558 regression pins.

LA-552: FragmentCompiler is honestly scoped as a cryptographic byte-range
primitive rather than a fictitious execute-then-wipe ephemeral runtime.
LA-558: micro-fragments have real HMAC position/length/ciphertext
authentication and their persistent-master-key/no-forward-secrecy boundary
is explicit.
"""

import ast
import hashlib

import scripts.fragment as fragment_package
from scripts.fragment import FragmentCompiler, MicroFragmentExecutor
from scripts.fragment.micro_fragment import (
    MicroFragment,
    _derive_authentication_key,
    _derive_sequence_key,
    _xor_encrypt,
)


def test_compiler_capability_report_is_machine_readable_and_honest():
    report = FragmentCompiler.execution_capability_report()
    assert report["byte_range_encryption"] is True
    assert report["chain_bound_decryption"] is True
    for impossible in (
        "fragment_execution",
        "register_state_transfer",
        "plaintext_lifetime_control",
        "plaintext_or_key_wiping",
        "executable_validation",
    ):
        assert report[impossible] is False
    assert "architecturally unavailable" in report["boundary"]
    assert "MicroFragmentExecutor" in report["executable_alternative"]


def test_public_package_contract_scopes_compiler_and_executor():
    doc = fragment_package.__doc__ or ""
    assert "not an execute-then-wipe runtime" in doc
    assert "complete Python top-level statements" in doc
    assert "immutable bytes/str copies" in doc
    assert fragment_package.MicroFragmentExecutor is MicroFragmentExecutor
    compiler = FragmentCompiler(chain_key=b"c" * 32)
    assert not hasattr(compiler, "execute")
    assert not hasattr(compiler, "wipe")


def test_compiler_module_docstring_states_architectural_boundary():
    source = open("scripts/fragment/fragment_compiler.py", encoding="utf-8").read()
    module_doc = " ".join(ast.parse(source).body[0].value.value.split())
    assert "cryptographic fragmentation primitive only" in module_doc
    assert "does NOT implement an execute-then-wipe lifecycle" in module_doc
    assert "no ISA or runtime contract" in module_doc


def test_compiler_chain_bound_crypto_positive_control():
    # LA-551 hardened analysis fail-closed on bytes that do not parse under
    # the repository VM opcode encoding; arbitrary opaque text is the negative
    # control, not a valid compiler input.  Build a genuinely parseable stream
    # (opcode 1 = 3 bytes, opcode 0 = 1 byte, opcode 16 = 5-byte boundary op).
    stream = bytearray()
    for _ in range(24):
        stream += bytes([1, 0, 0, 0, 16, 0, 0, 0, 0])
    payload = bytes(stream)
    compiler = FragmentCompiler(chain_key=b"c" * 32, min_instructions=2, max_instructions=5)
    compiled = compiler.compile_all(payload)
    assert len(compiled) > 1

    previous = None
    reconstructed = bytearray()
    for frag in compiled:
        plain = compiler.decrypt_fragment(frag.encrypted_data, frag.id, previous)
        reconstructed.extend(plain)
        previous = hashlib.sha256(plain).digest()[:8]
    assert bytes(reconstructed) == payload, "the achievable cryptographic primitive still works"


def test_micro_fragments_have_valid_authentication_positive_control():
    ex = MicroFragmentExecutor(master_key=b"m" * 32, fragment_size=20)
    fragments = ex.fragment_code("alpha = 40\nbeta = alpha + 2\n")
    assert fragments
    assert all(len(f.auth_tag) == 32 for f in fragments)
    assert all(ex.verify_fragment(f) for f in fragments)
    namespace = ex.execute_all()
    assert namespace["beta"] == 42, "positive control: authenticated legitimate fragments still execute"


def test_ciphertext_tampering_fails_before_execution():
    ex = MicroFragmentExecutor(master_key=b"m" * 32, fragment_size=64)
    frag = ex.fragment_code("executed_marker = 1\n")[0]
    frag.encrypted[0] ^= 1
    assert not ex.verify_fragment(frag)
    namespace = {"__builtins__": {}}
    ok, err = ex.execute_fragment(frag, namespace, namespace)
    assert not ok
    assert "authentication failed" in err
    assert "executed_marker" not in namespace


def test_position_and_length_substitution_are_authenticated():
    ex = MicroFragmentExecutor(master_key=b"m" * 32, fragment_size=16)
    fragments = ex.fragment_code("a = 1\nb = 2\nc = 3\n")
    assert len(fragments) >= 2

    original_index = fragments[0].index
    fragments[0].index = fragments[1].index
    assert not ex.verify_fragment(fragments[0]), "fragment position must be authenticated"
    fragments[0].index = original_index

    original_len = fragments[0].plaintext_len
    fragments[0].plaintext_len += 1
    assert not ex.verify_fragment(fragments[0]), "plaintext length must be authenticated"
    fragments[0].plaintext_len = original_len
    assert ex.verify_fragment(fragments[0])


def test_wrong_master_key_and_missing_tag_fail_closed():
    ex = MicroFragmentExecutor(master_key=b"m" * 32, fragment_size=64)
    frag = ex.fragment_code("value = 7\n")[0]
    attacker = MicroFragmentExecutor(master_key=b"a" * 32, fragment_size=64)
    assert not attacker.verify_fragment(frag)

    key = _derive_sequence_key(ex.master_key, 0)
    plaintext = b"value = 7\n"
    legacy = MicroFragment(0, _xor_encrypt(plaintext, key), len(plaintext))
    assert len(legacy.auth_tag) == 0
    ok, err = ex.execute_fragment(legacy, {}, {})
    assert not ok
    assert "authentication failed" in err


def test_authentication_key_is_domain_separated_from_encryption_key():
    master = b"m" * 32
    assert _derive_authentication_key(master) != _derive_sequence_key(master, 0)


def test_key_and_cipher_contract_is_honestly_documented():
    module_source = open("scripts/fragment/micro_fragment.py", encoding="utf-8").read()
    module_doc = " ".join(ast.parse(module_source).body[0].value.value.split())
    assert "NOT forward secrecy" in module_doc
    assert "persistent master key" in module_doc
    assert "HMAC authenticates position/length/ciphertext" in module_doc

    class_doc = MicroFragment.__doc__ or ""
    assert "custom SHA-256-counter XOR" in class_doc
    assert "not AES-CTR" in class_doc

    derive_doc = " ".join((_derive_sequence_key.__doc__ or "").split())
    assert "not forward secrecy" in derive_doc
    assert "persistent master key" in derive_doc
