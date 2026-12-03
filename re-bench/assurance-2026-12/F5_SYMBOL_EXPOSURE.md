# F5 — shipped native blobs carried full internal symbol tables

## Evidence

`nixon_core.so` (45KB build artifact, ELF x86-64): `file` reports
**not stripped**; `nm` recovers 122 symbols including the internal
enforcement taxonomy — `WBC_encrypt/decrypt(_ex)`, `FHE_encrypt_batch`,
`ORAM_access`, `CompileToMarshal`, `nixon_fatal_handler` — plus
construction-revealing strings ("WhiteboxCrypto requires a 16-byte key").

Root cause: both blob producers relied on `-fvisibility=hidden`, and the
comment in compile_payload_to_cython even claimed it "removes the internal
symbol table from the .so". That claim is wrong: hidden visibility only
prunes `.dynsym`; `.symtab` — the full internal name table — ships intact.
Documented intent vs actual behaviour mismatch (Phase 2.1 item 5).

## Impact assessment

Not a key-material leak (no secrets in symbols), but free reverse-
engineering leverage in the malicious-customer threat model: function
boundaries, exact names, and the key-extraction target (WBC_decrypt)
pre-identified. Under the project's cost-raising philosophy this is a
real protection reduction; strip cost at runtime is zero.

## Remediation

`-s` added at link time in all three link sites (setuptools producer +
both direct-gcc invocations incl. retry). Verified: `.dynsym` exports
(PyInit_*, nx_apply_protections) unaffected — dlopen contract intact.
Cross-platform note: `-s` is a standard gcc/clang driver flag on ELF,
Mach-O and MinGW-PE links; the native matrix CI is the cross-platform
verification lane (flag is not MSVC — that path uses .pdb separation
inherently).

## Regression

tests/test_native_strip_f5.py — behavioral pin (gcc -s strips .symtab,
keeps exports) + structural pins on all three link sites + the corrected
comment. 3/3 pass fixed; 2/3 correctly fail unfixed (stash-verified).

## Status

REMEDIATED locally, preflight green. Artifact rebuild verification: the
next maximum-profile build produces stripped blobs; the native CI matrix
covers cross-platform link success.
