# Adversarial Security Regression Evaluation (ASRE): chain schema

Status: **proposed schema, demonstrated on one real chain**. Version
`asre-chain/1`. The schema makes the defect-remediation-rebenchmark loop a
machine-readable, verifiable object rather than a narrative. The
demonstration instance (`asre_f1_chain.json`) encodes the actual F-1/F-1b
chain from Campaign G2 with evidence paths that resolve inside the release
package; a chain whose paths do not resolve is invalid by definition.

## Design rules

1. **Everything is dated and frozen.** Nodes are immutable once created.
   Corrections are new nodes with `supersedes` edges — never edits. This is
   the same amendment-of-record discipline as the campaign layer, pushed
   down into the defect layer.
2. **Evidence paths must resolve.** Every `evidence` array contains
   package-relative paths. A chain validator must check resolution; the
   demonstration instance ships a check in its validation script.
3. **The security property is stated before the defect is accepted.** A
   defect is a violation of a *precisely specified property*, not a vague
   weakness. If the property cannot be stated, the finding is not yet a
   defect node — it is an observation.
4. **Negative controls are mandatory.** Every remediation must ship a
   control that *fails* the pre-remediation artifact and *passes* the
   post-remediation artifact (or explains precisely why it cannot). A
   remediation without a discriminating control is unverified by
   construction.
5. **Re-evaluation is adversarial, not nominal.** A unit test passing is
   not a re-evaluation. The chain requires a post-remediation adversarial
   measurement against the same boundary the defect compromised — or an
   explicit downgrade node explaining what was measured instead.
6. **Boundary comparison is quantitative where possible.** Old vs new
   security boundary stated in the outcome-lattice terms of the evaluation
   framework, with the measurement provenance cited.

## Node types

```
security_property   the precisely stated invariant the system must satisfy
defect              a demonstrated violation: reproducible failure condition,
                    threat position, lane/experiment evidence
remediation         the patch: commits, design change, affected derivation/
                    enforcement structure
negative_control    a test discriminating pre- vs post-remediation behaviour
regression_test     the permanent executable control pinning the fix
reevaluation        post-remediation adversarial measurement campaign
boundary_comparison old vs new boundary states in outcome-lattice terms
observation         a finding not yet promotable to defect (property unstated)
amendment           a post-hoc correction to any earlier node, with cause
```

## Edge types

```
violates            defect → security_property
demonstrated_by     defect → evidence (lane records, transcripts, validator output)
addressed_by        defect → remediation
discriminated_by    remediation → negative_control
pinned_by           remediation → regression_test
measured_by         remediation → reevaluation
compares            reevaluation → boundary_comparison
supersedes          any node → the node it corrects
informs             observation → security_property (property refined)
```

## Minimal valid chain

A chain is minimally valid when every defect node has: exactly one
`violates` edge, at least one `demonstrated_by` edge with resolving paths,
at least one `addressed_by` edge, and every remediation has `discriminated_by`,
`pinned_by`, and `measured_by` edges. `compares` is required before any
boundary-strengthening claim may cite the chain. Observations may remain
open-ended; defects may not.

## JSON structure

```json
{
  "schema": "asre-chain/1",
  "chain_id": "string",
  "created": "ISO-8601 date",
  "nodes": [ {"id": "...", "type": "...", "date": "...", "title": "...",
              "statement": "...", "evidence": ["paths..."], "refs": {...}} ],
  "edges": [ {"type": "...", "from": "node-id", "to": "node-id"} ]
}
```

## What this buys over narrative documentation

- A reviewer can trace any boundary claim backwards to lane-level evidence
  by following typed edges, and can *verify the trace mechanically*.
- Incomplete chains are machine-detectable: a defect with no regression
  test, or a remediation never adversarially re-measured, fails validation
  visibly instead of hiding in prose.
- The chain diff between two artifact versions is itself a publishable
  object: it is precisely "what changed in the security posture and what
  evidence supports each step".
