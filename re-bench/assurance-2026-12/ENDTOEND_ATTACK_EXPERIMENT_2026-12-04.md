# End-to-end reconstruction attack experiment — 2026-12-04

Attacker model: customer-level adversary — holds a valid licence and every
shipped secret, controls the execution environment completely. This is the
strongest realistic model: anything weaker dies at the key boundary (proven
by the artifact matrix D12: zero secret material → refusal).

Target: `builds/maximum-local/cipher/artifact.py` (32 MB, the exact artifact
the matrix verified as legitimate-execution-correct, rc=0 with correct output).

Method: instrumentation-first attack — the realistic adversary does not
statically reverse 32MB of bootstrap; they intercept the moment the payload
materializes in memory. Two interception generations were executed:

## Generation 1 — compile-hook interception: DETECTED AND REFUSED

`builtins.compile` monkeypatched before artifact execution. The artifact's
interpreter-integrity self-check detected the hook within **0.9 seconds**
and refused: `[BLOCKED] interpreter-integrity: builtins-hooked-compile
(exit 3)`. Zero payload material captured. The anti-instrumentation layer
works against the standard attack.

## Generation 2 — audit-hook-only interception: UNDETECTED but STRUCTURALLY BLIND

PEP 578 audit hook capturing exec/compile events process-wide. Execution
proceeded past all early gates (provenance pin, token-derived provenance,
licence binding) with no integrity refusal — the audit hook itself is not
detected by this artifact. **But the capture log proves the structural
point**: after 1.0s the event stream contains only interpreter-internal
module loading and nothing else — because a VM-virtualized payload never
materializes as Python code objects. exec/compile events fire only when
Python source/bytecode is compiled or exec'd; the payload executes as
*data* inside the VM dispatcher loop. The interception vector that catches
every conventionally-packed payload is blind to virtualized ones by
construction. This is the virtualization layer doing exactly what it is
for, measured adversarially rather than assumed.

## Enforcement layers independently re-verified during the attack

- provenance run-time pin (`NIXON_PROVENANCE_PUBKEY`) — missing pin → fatal
- token-derived provenance — the embedded key is not self-referential; the
  licence token carries the trust anchor
- compile-hook detection — active, fast, fatal
- licence binding — env-only build, pinned payload hash, forged-token refusal

## What the attacker is left with

With runtime interception neutralized (detected) or blinded (VM structure),
the remaining attack surface is static analysis of the VM instruction
tables plus the dispatcher — exactly the high-cost reconstruction path the
protection design intends. Follow-up measurement (table extraction and
information-content analysis) quantifies what survives there.

## Honest limits of this experiment

- The audit-hook evasion is itself a finding: the artifact does not detect
  PEP 578 hooks. It does not matter for THIS payload because the payload is
  VM-virtualized — but a payload shape that execs decrypted Python source
  would be exposed to this vector. Defensive implication: audit-hook
  detection (the repo has hook-detection machinery) should be active in all
  profiles; whether it is wired into this build profile should be verified.
- A max-effort attacker can still instrument the VM dispatcher itself
  (it is ordinary Python inside the artifact). That attack requires
  reversing the dispatcher loop and per-function opcode permutations first
  — the cost-multiplication the design intends — and is the correct next
  experiment iteration.
