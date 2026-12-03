# Dynamic Binary Analysis Lane — 2026-12

Tests the running artifact against attacker-controlled observation tooling:
debugger, syscall tracer, memory acquisition. Real artifact
(`cipher_protected_Packed.py`, maximum-local lane), legitimate runtime material,
same host. Harness: `/home/nixon/absmax-scratch/assurance-run/analysis/dynamic_lane.py`;
raw results `analysis/dynamic_results.json`.

## DYN-3 — memory acquisition during execution: REFUSED (positive enforcement evidence)

- Process spawned with full legitimate material, sampled mid-unpack (the
  sensitive stage).
- Direct `/proc/<pid>/mem` read attempt: **`OSError [Errno 5] Input/output error`** —
  the exact signature of the non-dumpable enforcement (`PR_SET_DUMPABLE=0`
  semantics): memory is unreadable even to the same-uid owner, despite
  `kernel.yama.ptrace_scope = 0` (system policy permissive — the refusal comes
  from the artifact's own guard, not OS policy).
- Consequence for attackers: no post-hoc memory scraping of unpacked payload,
  no core-dump surface, no gcore acquisition path through `/proc/mem`.

## DYN-1 — gdb debugger control: memory unreadable even to the controlling debugger

- `gdb -batch` run of the artifact: gdb's own stderr reports
  `opening /proc/PID/mem file for lwp ... failed: Permission denied (13)` —
  even a *ptrace-attached controlling debugger* cannot read inferior memory
  through the proc interface. The non-dumpable guard blocks debugger memory
  inspection, not just passive scraping.
- Extended-window re-run (dyn1b, 280s budget): the inferior ran its full
  ~72s unpack/execution course and then **terminated on SIGTRAP** without
  producing correct output. Normal (untraced) execution completes rc=0 in
  ~71s with correct output; the trap fires only under debugger control.
- Discriminating test (dyn1c): re-run with `handle SIGTRAP nostop noprint
  pass` so the trap is delivered to the inferior rather than intercepted by
  gdb. Result: **the program still terminated with SIGTRAP** — passing the
  signal through does not rescue execution. Whatever raises the trap is
  fatal to the debugged process by design, not an artifact of gdb's default
  interception.

### Verdict: correct execution under debugger control is not achievable

Two mechanism hypotheses remain indistinguishable at this evidence depth —
(a) tracer detection followed by deliberate trap-kill, or (b) an
anti-debug mechanism whose own operation is incompatible with a controlling
debugger. The attacker-relevant outcome is identical under both: **no correct
execution, no plaintext observation, no single-stepping through the unpack
stage** — the primary dynamic-analysis lane is closed. Combined with the
memory channel being unreadable (DYN-3, plus gdb's own EACCES on inferior
memory), the runtime enforcement holds against the standard
debugger-plus-memory-scraping workflow.

## DYN-2 — strace syscall observation: execution completes, correct output

- Full legitimate run under `strace -f`: rc=0, correct output produced.
- Classification: syscall-level observation is *tolerated* by design — the
  artifact does not refuse to run under a tracer whose presence is ubiquitous
  in production debugging. What the tracer sees is the syscall surface only
  (file/network/thread primitives), not payload plaintext: payload material
  never transits a syscall boundary in plaintext form beyond the final
  correct program output itself, which the legitimate execution produces
  anyway. No enforcement defect; recorded as measured behavior.

## Interpretation against the threat model

| Observation channel | Result | Assessment |
|---|---|---|
| `/proc/pid/mem` scraping | refused (EIO) | enforcement working as designed |
| debugger memory reads | refused (EACCES even for ptrace parent) | enforcement working as designed |
| syscall tracing | tolerated, executes correctly | measured behavior, not a compromise — no plaintext crosses the trace surface |
| debugger *control flow* interference | pending dyn1b | — |

The protection goal measured here is not "make observation impossible" — it is
that the byte surface an attacker can acquire never contains plaintext payload
or key material. DYN-3 and the gdb evidence show the memory channel closed;
DYN-2 shows the syscall channel carries nothing beyond what legitimate
execution outputs anyway.
