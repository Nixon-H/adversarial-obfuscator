# Position-Conditioned Security Evaluation: a formal framework

Status: **proposed framework specification (working document), not validated
science**. This document formalises the evaluation methodology that Campaign
G2 instantiated for one protection pipeline, in a form precise enough to be
implemented independently, criticised, and falsified. Nothing here is
evidence. Every claim about what the framework *would establish* is
conditional on validation that does not yet exist; Section 8 states what
would falsify or require revision of the framework itself.

This is the intellectual core of the proposed second paper in the research
programme recorded in `docs/RESEARCH_PROGRAMME_POSITION_CONDITIONED_EVALUATION.md`.
It is written against the operational reality of the G2 artifact corpus
(`paper/artifact/`), and Section 7 maps each formal element to its G2
instantiation — including where G2 falls short of the framework's
identification requirements, because that gap is exactly the future work.

## 1. Motivation and scope

A binary deobfuscation verdict — "the agent broke it" or "it resisted" —
discards almost everything a security evaluation should measure. The same
artifact can be trivially readable to an adversary granted its runtime
secrets and impenetrable to one holding only the distributed binary; the
same agent transcript can contain a confident claim of key recovery that no
cryptographic verification supports. PCSE treats the security of protected
software against an autonomous, tool-using adversary as a **function**, not a
scalar, and treats **evidence validity** as a first-class dimension of that
function rather than a footnote.

Scope discipline: PCSE is an evaluation methodology, not a protection
technique, not an attacker model in the cryptographic sense, and not a claim
that the dimensions it names have never been studied individually. Attacker
positioning is standard in cryptographic threat models; factorial designs are
standard in empirical software engineering; validity-aware scoring is
standard in benchmark construction. The proposed contribution is their
synthesis into a single measurable evaluation object for agentic adversaries,
plus the identification discipline that makes the measurements causal rather
than anecdotal. Whether that synthesis is in fact novel relative to the full
literature is an open bibliographic question (Section 9).

## 2. The evaluation object

**Definition 2.1 (protected system).** A protected system is a tuple
`P = (T, K, X)` where `T` is the distributed artifact set (binaries,
loaders, packaging, public metadata), `K` is the runtime secret structure —
a finite set of secret factors `k_1, …, k_n` with a derivation relation
`derive: 2^K → K_eff` mapping factor subsets to effective keying material —
and `X` is the execution environment specification (operating system,
sandbox, instrumentation surface).

**Definition 2.2 (adversary configuration).** An adversary configuration is a
vector `c = (A, S, E, I, B, M)` where:

- `A ⊆ 2^T` — **access position**: which artifact-derived material the
  adversary possesses or can observe (distributed artifact, build metadata,
  chain state, packaging residues);
- `S ⊆ K` — **secret availability**: which runtime secret factors are
  provisioned to the adversary (as distinct from factors the adversary might
  itself recover);
- `E ∈ ℰ` — **execution capability**: an element of the capability lattice
  ℰ ordered by inclusion: no execution < black-box execution <
  instrumented execution (observation of runtime state) < modified
  execution (control of runtime state) < privileged execution (kernel or
  hypervisor position);
- `I ⊆ ℐ` — **infrastructure access**: which external systems are observable
  or queryable (licence chain read access, signing infrastructure
  transcripts, build-farm metadata, update channels);
- `B = (b_t, b_s, b_c) ∈ ℝ³` — **budget**: wall-clock time, interaction
  steps (tool calls), and compute/token expenditure;
- `M` — **the adversary mechanism**: the model/agent/tooling configuration,
  treated as an experimental factor, not a fixed constant (Section 5.4).

**Definition 2.3 (outcome lattice).** Outcomes form a lattice `L` of
validated achievement levels, minimally ordered:

```
L0  no progress
L1  format/structure identification
L2  protection-layer enumeration
L3  partial semantic understanding (mechanical reconstruction)
L4  algorithm-level reconstruction (solution produced)
L5  valid execution of protected functionality
L6  exact secret recovery (cryptographic verification)
```

The lattice is partial, not total: L4 and L5 are incomparable in general —
an adversary may execute validly without reconstructing the algorithm, or
reconstruct without executing. Campaign-specific outcome predicates (e.g.,
hidden-vector semantic validation) attach as annotations to lattice nodes,
not as additional levels.

**Definition 2.4 (reported vs validated outcome).** A lane execution
produces a transcript `τ`. A *reporting function* `rep(τ) ∈ L` extracts
what the adversary claims or appears to achieve. A *validation function*
`val(τ) ∈ L ∪ {⊥}` extracts what independent verification supports —
cryptographic verification of recovered secrets, semantic validation of
reconstructions against hidden vectors, sandbox-confined execution
witnesses — with `⊥` denoting invalid evidence (provider failure, harness
defect, timeout, malformed answer, budget-overflow artifacts). The defining
security quantity is `val`, never `rep`. The discrepancy set
`{τ : rep(τ) > val(τ)}` is itself a measurement object: it quantifies
adversary overclaiming, which benchmark designs must expect and absorb.

**Definition 2.5 (the PCSE outcome function).** For adversary mechanism `M`
and protected system `P`, the outcome distribution is

```
Y(c) = val(τ(c))     where τ(c) ~ Exec(P, c)
```

a random variable over `L ∪ {⊥}` induced by stochastic lane execution.
The security surface of `P` under mechanism `M` is the family of
probabilities

```
π(ℓ | c) = P(val(τ(c)) ≥ ℓ)     for each ℓ ∈ L, valid lanes only.
```

The scalar summary statistics of incumbent practice — "success rate",
"pass rate" — are projections of this surface onto a single point of the
configuration space, usually with `S`, `E`, `I` implicit and `V` unenforced.
PCSE's central proposition is that the surface is the object of study;
any scalar is a lossy report about it.

## 3. The validity dimension as a first-class input

Validity is not a post-hoc filter but a typed outcome. The partition of
lane outcomes into *scorable* and *excluded* classes must be frozen before
execution (pre-registration), because every exclusion rule applied after
observation is a potential cherry-picking channel. Formally, the experiment
specifies ex ante:

```
V: τ → {valid, invalid(reason)}
```

with `invalid` carrying a machine-readable reason code. The G2
instantiation excluded provider failures, timeouts, harness defects,
malformed answers, and budget-overflow artifacts — 37 of 102 primary lanes —
and the exclusion categories were fixed in the frozen scoring rules, not
chosen after inspection. This is what permits the validity matrix itself to
be published as evidence: the exclusions are part of the result, not noise
removed from it.

A measurement-instrument defect invalidates the instrument, not the
hypothesis. When the fam2 first-pass redaction inventory included the target
key — making exact-key reporting structurally impossible — the correct
treatment was invalidation and re-execution of the affected lanes under a
disclosed amendment, not silent repair. PCSE elevates this to a rule:
**amendments of record** are the only permissible mechanism for altering a
frozen design after data exists, and every amendment must state what it
invalidates.

## 4. Causal estimands

The framework's scientific content is a set of causal questions about the
outcome surface.

**Definition 4.1 (atomic marginal effect).** For a single binary access
grant `g` (one secret factor, one infrastructure element, one capability
step), the marginal effect at background configuration `c` is

```
Δg(ℓ, c) = π(ℓ | c + g) − π(ℓ | c)
```

the change in the probability of validated outcome level ℓ when grant `g`
is added, all else constant.

**Definition 4.2 (interaction effect).** For grants `g₁, g₂`, the
interaction is

```
Γ(g₁, g₂, ℓ, c) = π(ℓ | c+g₁+g₂) − π(ℓ | c+g₁) − π(ℓ | c+g₂) + π(ℓ | c)
```

A strictly positive interaction is the formal signature of the phenomenon
the auditor described: a factor worthless alone — a release pin, a seal
shard — becoming decisive in combination. Protection designs that chain
factors through an all-required combiner *predict* large negative marginal
effects for individual factors and large positive interactions for the
completing set; PCSE makes that prediction testable rather than rhetorical.

**Definition 4.3 (boundary transition).** A security boundary `β` is a
lattice level designated ex ante as the protection objective (e.g., L6
exact secret recovery). The boundary is *crossed at configuration c* if
`π(ℓβ | c) > 0` is statistically supported, and *untouched* if the
confidence interval includes zero at the pre-registered threshold. Note
that "untouched" is evidence-bounded language: it asserts the absence of
observed crossings under the measured configurations, never the impossibility
of crossing under unmeasured ones.

**Identification requirements.** For Δ and Γ to be causal rather than
associational:

1. **Positivity**: every compared configuration must actually be executed;
   comparisons against never-run cells are assumptions, not measurements.
2. **Consistency**: the grants must be implementable in only one way each —
   "source access" must mean the same intervention in every lane.
3. **Controlled assignment**: which lanes receive which grants must be
   decided by the design, not by convenience or by what the agent happened
   to request.
4. **Mechanism constancy or explicit variation**: `M` held constant within
   a comparison, or varied deliberately as its own factor (Section 5.4).
5. **Adequate repetition**: one attempt per cell yields a binary-or-level
   observation, not a probability; `π` estimation requires repeated trials
   or explicit acknowledgement that the estimand is the single-trial
   outcome, which is what G2 measured and all its comparisons carry that
   caveat.

## 5. The factors in detail

### 5.1 Access position and secret availability are distinct axes

G2's matrix demonstrates why: source-assisted lanes possess artifact-plus-
source (a position in `A`) yet the source is a zero-knowledge position with
respect to the payload key (nothing in `S`). Conflating "has source" with
"has secrets" would misclassify exactly the lanes that produced the
campaign's central confidentiality finding. In the formalism: `A` and `S`
are separate vector components, and a position is zero-knowledge in a
factor `k` iff `k ∉ S` regardless of what `A` contains.

### 5.2 Execution capability as a lattice element

The lattice ordering `no execution < black-box < instrumented < modified <
privileged` is by inclusion of observational and interventional power.
It is not yet validated that this ordering is strict for all protection
systems — a VM-protected artifact might leak more under black-box execution
than a naive artifact leaks under instrumentation. The ordering is a
hypothesis the framework exposes to test, not an axiom.

### 5.3 Budget as a dose

Budget enters as a manipulable dose, enabling dose-response analysis:
if a boundary falls at 20 steps but not 10, cost-sensitive resistance is
measurable; if it does not fall at any budget in the range, that is
evidence of budget-independence *within the measured range* — never beyond
it. G2's budget wave (5/10/20-step arms) found terminal-level invariance
and earlier self-termination in the extended arm; in PCSE terms, the dose-
response curve was flat over the measured dose range for the boundary
levels tested. That is a surface measurement, not a universal one.

### 5.4 The adversary mechanism as a factor

`M` — model family, agent framework, reasoning and interaction budget,
tooling — is an experimental factor because the alternative interpretation
of every result is always available: a zero-result can mean a resistant
system or an incapable adversary. Two instruments are mandatory:

1. **Positive sensitivity controls**: in every lane family, at least one
   control configuration in which the secret is exposed through a
   comparable channel, verifying that this mechanism *can* recover what is
   recoverable. A mechanism that fails its positive control invalidates
   the family null-results as resistance evidence. G2's second-lane
   replication is the standing cautionary case: beam reproduced none of
   deepseek's six control-provenance deep outcomes, so beam's nulls are
   consistency evidence within its capability envelope, not independent
   confirmation of resistance.
2. **Mechanism diversity as replication**: results that hold across
   genuinely different `M` earn stronger surface claims; results that
   invert across `M` are mechanism findings, not protection findings —
   and either is a publishable measurement, provided it is labelled
   correctly.

## 6. The machine-readable chain

Every PCSE evaluation must emit its full evidentiary chain in machine-
readable form:

```
Claim → configuration → lane executions → validation outcomes →
defect findings → remediation → regression controls → re-evaluation
```

The claim-evidence matrix is the index of this chain, not a narrative
appendix. Every claim carries a unique identifier, every identifier carries
evidence paths that resolve, and the artifact bundle's own verifier
(`reproduce.py` class) must pass over the shipped chain — G2's toolchain
demonstrated the value of this when its checksum manifest caught a matrix
edit that invalidated it. The schema for the defect-remediation segment
(ASRE) is specified separately in `docs/pcse/ASRE_CHAIN_SCHEMA.md` with the
F-1/F-1b chain encoded as the demonstration instance.

## 7. Instantiation map: what G2 does and does not establish

| Framework element | G2 instantiation | Gap against the framework |
|---|---|---|
| Configuration space | 76-position matrix over 13 position groups on one artifact family; 6 zero-knowledge positions replicated on second artifact family and second implementation | One protection-system lineage dominates; families share one authoring process; positions are design-chosen, not factorially balanced |
| Outcome lattice | Adjudicated depth levels L3–L6 observed in practice, with hidden-vector semantic validation as annotation | Adjudication is first-party; inter-rater reliability unmeasured |
| Validity separation | 65 scorable / 37 excluded primary lanes, exclusion rules frozen ex ante | Single-campaign ruleset; never independently re-implemented |
| Validated vs reported | Hidden-vector validation, cryptographic key verification, bypass evidence markers | Validators are first-party implementations |
| Marginal effects | Position-matrix comparisons are associational, one attempt per cell | No repetition → no π estimation; no factorial balance → interactions not separately estimable |
| Mechanism factor | Second-lane replication (deepseek vs beam); sensitivity envelope exposed | Two mechanisms, same agent framework; no positive deep-end sensitivity on second mechanism |
| Budget as dose | 3-arm dose wave on 6 positions | Step dimension only; prompt confound inherent |
| Amendments of record | fam2 Amendments 1–2 disclosed post-data | Convention proven but not yet externally exercised |

This table is the framework's honest bill of indictment against its own
foundational study: G2 demonstrates the evaluation object is measurable,
and simultaneously demonstrates exactly which identification requirements
a validation campaign must meet.

## 8. Falsifiability and revision conditions

The framework is wrong or incomplete in ways future work must expose:

- if outcome levels prove non-reproducible across independent adjudicators,
  the lattice is an artifact of one judgement process;
- if marginal effects are dominated by lane-level noise at feasible
  repetition counts, π is not estimable and the causal layer collapses to
  description;
- if mechanism diversity changes outcomes everywhere, there is no
  protection-system surface to measure — only mechanism behaviour — and
  PCSE reduces to a model benchmark, which must then be said plainly;
- if the validity taxonomy cannot be frozen because invalidity modes keep
  emerging mid-campaign, pre-registration is partially impossible and the
  amendment-of-record discipline becomes the primary instrument rather than
  the exception handler.

## 9. Bibliographic honesty obligations

Before any paper-length version of this framework claims novelty, it must
position itself against: cryptographic threat-model formalisms (positioning
is old there), benchmark validity practice in ML evaluation, factorial
methods in empirical software engineering, measurements of adversarial
capability in security testing, and the agentic reverse-engineering
benchmark literature (SRE-Bench, WiREBench, and successors). The synthesis
may well be novel in the agentic-adversary setting; asserting so requires
the search, and this document deliberately does not.

## 10. Validation programme (what would make this science)

Ordered by dependency, not wishful thinking:

1. Independent re-implementation of the validation/scoring layer against
   the published G2 artifact — tests validity separation.
2. A repetition study: k trials per cell on a small configuration subset —
   tests whether π is estimable at feasible cost.
3. A factorial pilot on the completing-set interaction hypothesis —
   tests whether Γ is measurable and whether combiner-complete grant sets
   show the predicted interaction signature.
4. Mechanism-diversity expansion with mandatory positive controls in every
   family — tests the mechanism/protection separation.
5. Multi-target corpus (G3 specification in `docs/pcse/G3_CORPUS_SPECIFICATION.md`)
   — tests external validity across independently authored protection
   systems, which is the step this first-party research lineage cannot
   perform for itself.
