# Ghidra Headless Static Analysis — nixon_core.so (2026-12-13)

Tooling: Ghidra `/home/nixon/Tools/Ghidra` headless analyzer, x86-64 ELF import,
full auto-analysis (4 seconds wall time for the 45,648-byte binary), script
`DecompileExport.java` exporting decompiled C for the WBC/FHE/ORAM/Compile
function families. Raw output:
`/home/nixon/absmax-scratch/assurance-run/analysis/ghidra_decompile.txt`
(27 enforcement functions decompiled of 155 total, 900 lines).

## Result: near-source-quality reconstruction

Decompilation of `WBC_new` recovers, verbatim-quality:

- exact allocation size of the whitebox table structure (0x30c8 bytes)
- the 16-byte key-length gate logic
- entropy gathering: `/dev/urandom` read with a time ^ heap-address fallback
  chain — including the fallback ordering and xor construction

The FHE batch operations, ORAM access patterns, and CompileToMarshal pipeline
decompile equivalently. Analysis cost to the attacker: seconds, fully
scriptable, no manual reverse-engineering required.

## Interpretation against the protection model

1. **Algorithm secrecy is not — and cannot be — the protection layer.**
   Even with F5 stripping applied (commit 0188ee52), stripping removes the
   symbol *taxonomy* and raises navigation cost, but Ghidra recovers the same
   algorithmic logic from machine code either way. F5 remains correct and
   valuable (it removes free architecture mapping, `.cold`-annotated function
   boundaries, and construction-detail strings) — but it is a cost-raising
   measure, not a confidentiality control.

2. **The security architecture is consistent with this.** Across the
   70-scenario matrix, protection never depended on hiding the crypto
   construction: it depends on (a) external runtime trust material absent
   from the artifact, (b) integrity verification failing closed (rc=78),
   (c) execution-environment binding, (d) non-dumpable memory enforcement.
   Decompilation of the enforcement algorithms yields none of those — the
   per-build keys and tables live inside NXS1-sealed blobs whose external
   trust material the attacker does not possess, and a reconstructed
   *understanding* of WBC_new forges no licence and extracts no shard.

3. **Residual honest exposure**: a static attacker fully understands the
   enforcement machinery — standard for any shipped native code under
   Kerckhoffs's principle. Any documentation implying the native layer's
   *algorithms* are secret would overclaim; the correct claim is that the
   whitebox tables/keys per artifact are not exposed at rest and the runtime
   enforcement closes the dynamic acquisition channels (measured, this round).
