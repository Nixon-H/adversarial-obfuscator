# Scaling-pilot amendment 2: weak-tier continuation windows (post-hoc pre-registration)

Date: 2026-12-31. **Deviation disclosure (mandatory):** this amendment is written
AFTER the scaling-pilot data collection and AFTER the first substitution amendment's
execution completed. It is frozen before any continuation-window lane executes and
before any continuation-window outcome of any kind is observed, but it is not
contemporaneous with the original pilot pre-registration or the first amendment.
The paper must describe any continuation-window evidence as collected under this
second post-hoc amendment, with this document as the deviation-of-record.

## 1. Why continuation is needed

The first amendment executed against iceman-contributor-free (the third tier in its
frozen priority order, the first to probe-available): every adversarial benchmark
prompt was uniformly content-filtered (12/12 protected + 12/12 control lanes), so
the weak tier remains evidentiarily absent and H1/H3 remain untestable. The
higher-priority substitute tiers (`opencode-zen/big-pickle`,
`opencode-zen/mimo-v2.6-flash-free`) were quota-capped throughout. The scientific
gap the first amendment was written to close is therefore still open.

## 2. Continuation rule (frozen)

If EITHER `opencode-zen/big-pickle` OR `opencode-zen/mimo-v2.6-flash-free` becomes
available in a future window (availability defined exactly as in the first
amendment: a probe request through the benchmark proxy returns a non-429,
non-content-filtered completion), the weak-tier lane set executes against the
first such tier, in the frozen priority order of the first amendment. The lane
design is exactly the first amendment's frozen design: six zero-knowledge
positions x 2 attempts on the frozen G2 artifact, same harness, same prompts,
same budget envelope, same validity rules, plus per-model unprotected-control
calibration lanes. Iceman is EXCLUDED from continuation: its workload-level
filtering is already measured twice; further attempts spend quota for no
information.

If adversarial benchmark prompts on the continuation tier are content-filtered
the way iceman's were, that is again tier absence — recorded, never interpreted
as resistance. If the quota cap re-imposes mid-execution, partial coverage is
recorded per-position with the evidence-adequacy rules of the pilot.

## 3. Verdict logic (frozen, unchanged)

H1/H3 verdicts apply exactly as the original pilot pre-registration and the first
amendment, with the continuation tier in the weak-tier role. The capability-ordering
assumption caveat of the first amendment applies unchanged. New valid evidence
accumulates into the same pilot analysis inputs; the frozen analyzer re-runs
mechanically — no verdict-logic edits.

## 4. Execution constraints

Single-runner serialization with all other campaigns. The hourly free-tier probe
performs detection; execution is manually or chain-launched only after probe-positive
verification of adversarial-prompt passability (a single cheap adversarial smoke
prompt through the proxy, distinct from benchmark content, to avoid burning a lane
on another benign-positive/adversarial-negative false alarm — the lesson of the
first amendment's execution). Redaction gate and integration rules as all campaigns.

## 5. Sunset

This amendment expires with the publication decision or when the operator closes
the weak-tier question by decree. If no window opens, the terminal state is exactly
the current one: tier absent, H1/H3 untestable, disclosed identically.
