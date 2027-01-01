# Controlled CPython Allocator Liveness/Residue Experiment (AI-assisted)

**Date:** 2026-12-22

**Status:** operator-side AI-assisted experiment; **not independent human
review or reproduction**.

**Machine-readable evidence:**
`docs/evidence/crypto_profile_v2/cpython_allocator_residue.json`

## Result in one paragraph

A controlled CPython 3.13.5 probe produced a clean allocator-liveness matrix
over 24 freeze captures (three repeats for each of eight phases, 491,356,160
captured bytes scanned). A synthetic 32-byte key was never present in the
negative-control captures, was present exactly once at the recorded live
object/buffer address in all live-object controls, and remained present in
all six freed-immutable-`bytes` captures after the object had been freed.
In the freed-object cases the header shape still matched the probe's `bytes`
type and length but the refcount field was zero: direct bounded evidence that
an exact key-sized byte sequence can persist as allocator residue rather than
as a live Python object. In all three intentional-reuse captures, allocating
and retaining 4,096 zeroed same-length `bytes` objects eliminated the exact
key hit. In all six wiped-`bytearray` captures, in-place zeroing eliminated
the exact key hit. These results calibrate interpretation of the artifact
memory scans; they do **not** prove liveness/free status for any particular
artifact capture hit and do not prove that wiping is complete in the real
loader.

## Method

The probe (`scripts/cpython_allocator_residue_probe.py`, SHA-256
`d9cce6c2590555ed390894387895c2a35a38be30c3790940493a47481da15950`)
constructs a synthetic public key at runtime as
`bytes((i * 31 + 17) mod 256 for i in range(32))`; the key bytes are not
embedded as a literal in the probe or published in the report. The probe
records the controlled object's payload address in operator-local scratch
state and is frozen with the existing `scripts/crypto_v2_memory_capture.py`
SIGSTOP/`/proc/pid/mem` capture harness.

The analyzer (`scripts/analyze_cpython_allocator_residue.py`, SHA-256
`4723bf0f0c673312c5295d07ce8958921a16c1c03e23ed42d98cfdb82f09b659`) scans
only for the exact synthetic key. It uses the operator-local object addresses
internally to decide whether a hit is the recorded payload, then redacts them
from the report. For inline immutable `bytes` hits it inspects the preceding
32-byte CPython object-header region for bounded shape facts: refcount zero
vs plausibly positive, type-pointer match, length match and initial hash
field. This is CPython-3.13-specific shape evidence, not a complete allocator
proof.

Phases:

| Phase | Meaning |
|---|---|
| `never_allocated` | key never constructed; negative control for script/bytecode/incidental copies |
| `live_bytes` | immutable `bytes` object kept live |
| `live_bytearray` | mutable `bytearray` buffer kept live |
| `freed_bytes_minimal` | immutable `bytes` object freed; state serialized before free; no GC; low-level marker write |
| `freed_bytes_gc` | same, followed by `gc.collect()` |
| `freed_bytes_reused` | freed, GC, then 4,096 zeroed same-length `bytes` objects allocated and kept live |
| `wiped_live_bytearray` | mutable buffer zeroed in place and kept live |
| `wiped_freed_bytearray` | mutable buffer zeroed in place, then freed and GC'ed |

## Results

| Phase | Captures | Captures with exact key hit | Hits at recorded payload | Dominant classification |
|---|---:|---:|---:|---|
| `never_allocated` | 3 | 0/3 | 0 | none |
| `live_bytes` | 3 | 3/3 | 1 per capture | `recorded_live_bytes_object_shape` |
| `live_bytearray` | 3 | 3/3 | 1 per capture | `recorded_bytearray_buffer_payload` |
| `freed_bytes_minimal` | 3 | 3/3 | 1 per capture | `recorded_freed_bytes_residue_shape` |
| `freed_bytes_gc` | 3 | 3/3 | 1 per capture | `recorded_freed_bytes_residue_shape` |
| `freed_bytes_reused` | 3 | 0/3 | 0 | none |
| `wiped_live_bytearray` | 3 | 0/3 | 0 | none |
| `wiped_freed_bytearray` | 3 | 0/3 | 0 | none |

Every exact hit in the live/freed immutable-`bytes` controls was at absolute
16-byte alignment. In live `bytes` captures the preceding inline header shape
had a plausibly positive refcount, matched the probe process's `bytes` type,
matched length 32 and had the initial hash value `-1`. In both freed-`bytes`
phases the same type/length/hash fields remained intact but the refcount
field was zero. That combination is direct bounded residue evidence in this
controlled build of CPython.

## Interpretation for the artifact memory scans

- Exact key bytes in a capture are not, by themselves, proof that a live
  Python reference exists. CPython/pymalloc can retain the payload after the
  object refcount reaches zero.
- Conversely, allocation reuse can overwrite residue. The intentional-reuse
  arm is only one workload, but it demonstrates that post-free residue is not
  permanent or guaranteed.
- The zero refcount/type/length shape is a useful signal in this controlled
  experiment. It must not be over-applied to arbitrary artifact hits: object
  headers may be partially overwritten, memory may belong to a different
  allocation, and the context scanner's object-shaped-header inference remains
  heuristic.
- The wiped-`bytearray` arms support the narrow statement that in-place
  zeroing worked for this controlled single allocation. They do not prove the
  real loader wipes every copy: immutable `bytes` copies, key-schedule state,
  interpreter temporaries, native-library copies and transformed copies are
  separate exposure paths.
- The experiment therefore strengthens the interpretation boundary in B13:
  scan hits and allocation-shaped context cannot be called liveness proof,
  and absence of hits cannot be called proof of no historical residue in
  unscanned memory.

## Artifact integrity and operator-local evidence

Raw capture trees are operator-local under
`<operator-local>/allocator-residue-captures-final/` because they contain
complete process memory. They contain only the synthetic public key and no
project secrets. Per-capture SHA-256/size records for
`memory/core.p0.gz`, `memory/core_index.json` and `scratch/probe_state.json`
(paths relative to each capture directory) are embedded in
`cpython_allocator_residue.json`. After finalization, all 72 recorded input
files across the 24 capture trees were rechecked against those embedded
hash/size records with zero errors. The report contains no key bytes, capture
bytes, absolute virtual addresses or operator-local absolute paths.

## Limitations

- One host, one CPython build/version (3.13.5), one object size (32-byte
  payload), one allocation workload and three repeats per phase.
- The probe measures CPython/pymalloc behavior, not the full artifact loader
  or native-module lifecycle.
- The reuse arm uses one particular zeroed same-length allocation pattern;
  other allocation sizes/rates may behave differently.
- The wipe arm covers a controlled `bytearray` only. It does not measure all
  intermediate copies created by HKDF, AEAD, loader unmarshalling or native
  execution.
- AI-assisted operator-side work; independent human reproduction remains
  required before B13 can close.

## Disposition

This is the first bounded allocator-liveness/residue experiment for B13. It
supports the existing cautious interpretation of the artifact memory scans,
but B13 remains **PARTIALLY_RESOLVED**: multi-host replication, full
production configuration, unexamined representations/key-schedule state,
finer timing and independent human reproduction remain open.
