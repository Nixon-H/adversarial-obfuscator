# Payload reconstructability analysis — measured attack-path evidence (2026-12-04)

Method: ran the real full-defaults transformation pipeline
(`apply_ast_mutation` with the production default option set) on a
representative customer payload (proprietary key schedule + licensing
logic), then measured what survives in the output — the same surface an
attacker-with-customer-shard reaches after decrypting the NXS1 blob.

## What the protection already defeats

- **Docstrings**: stripped clean (strip_meta) — zero surviving in output
- **String literals**: encrypted — `enterprise`/`pro`/`bulk_export` all
  absent; machinery strings are encrypted blobs decrypted at runtime
- **Automated bytecode decompilers**: the marshal contains VM-dispatch
  machinery, not payload logic — uncompyle6/pycdc class tools recover
  dispatcher noise, never the algorithm

## Measured weaknesses (the fixable inventory)

### W1 — FIXED (commit 0ce1d608) — module-scope names captured into VM tables escape renaming
`proprietary_key_schedule`, `LicensingLogic`, `check_entitlement`,
`GLOBALCONST` survive verbatim in the transformed output. Measured root
cause: the renamer DOES rename module-scope names in isolation
(verified: `public_fn`/`PubClass`/`CONSTANT` all renamed), but names
referenced INSIDE virtualized functions become string data in the opcode
tables (`(40, 'sum')`-class operands) — invisible to the AST renamer.
The scope-analysis warning system then preserves them deliberately
because renaming the binding without the table strings would break
execution. Exposure: full taxonomy/navigation of the payload's
architecture — the highest-value fix target.

### W2 — FIXED (this commit series) — module-scope constants plaintext
`SECRET_ALGO_CONSTANT = 2654435769` survives plaintext at module scope
(while sibling constants inside function defaults DO get unfold-
treatment: `rounds=(16 << 1) + 0`). Key-material-class constants are
directly readable.

### W3 — VM opcode tables are plaintext Python literals
`_code = ((6, 0), (70, 2), ...)` — complete program logic in VM-encoded
form, directly parseable. Not independently fatal because the encoding
is per-build permuted, but see W4.

### W4 — VM dispatcher semantics ship in the artifact (STRUCTURAL)
The dispatcher implementation is plaintext Python in the same payload.
An analyst reads opcode semantics from the dispatch branches and
mechanically transcribes a lifter — cost is days-of-scripting, not
minutes-of-decompilation. **This is structural, not fixable**: the decode
key must ship with the cipher (Kerckhoffs-consistent with the documented
threat model). What is fixable is the UNIFORMITY — all dispatchers share
one static template, so a lifter written once works across payloads.

## What is structurally impossible (honest floor)

Consistent with GHIDRA_STATIC_ANALYSIS.md: no client-side transformation
makes payload logic truly unreconstructable — the artifact must contain
everything needed to execute, and a motivated analyst with the customer
shard can always trace execution. The honest programme goal is maximal
cost-raising: automated tools yield nothing, manual lifting costs
trace-and-simulate effort, and dynamic acquisition channels are closed
by the enforcement layer (measured: non-dumpable memory, gdb SIGTRAP
termination, ptrace refusal).

## Fix verification (2026-12-04, commits 0ce1d608 + constant-blinding)

Post-fix full-defaults measurement on the same customer-like payload:
`SECRET_ALGO_CONSTANT`, `proprietary_key_schedule`,
`proprietary_transform`, `LicensingLogic` — none survive in output.
Constant values absent; execution exactness verified (reconstructed
values identical, failure semantics preserved verbatim). Residual
exposures: `check_entitlement`-class METHOD names (LOAD_ATTR strings —
the internal_rename opt-in machinery is the existing designed control,
documented) and the structural W3/W4 items.

W1 mechanism: `obfuscator/vm_dispatch.py::VMDispatchTransformer` tracks
`referenced_const_strings`; `obfuscator/core/sources.py` narrows the
reservation to the overlap set and applies `_rewrite_vm_table_names`
after each renaming stage. W2 mechanism:
`obfuscator/core/sources.py::_blind_module_constants` XOR-folding,
gated on `unfold_constants`.
