# Research Programme: Index and Current State

**Last updated:** round 201 (2026-10-31). **Editorial pass 2026-11-10:**
links to the current synthesis added, the artefact count reconciled to the
gate record (38), and the defect total reconciled to thirteen. No research
claim or measurement was changed. **Product/security track note
(2026-12-20):** the separate protection-engineering remediation and Campaign
G2 adversarial benchmark are recorded in
[`../PROJECT_CHANGE_LOG.md`](../PROJECT_CHANGE_LOG.md) and
[`../BENCHMARK-HISTORY.md`](../BENCHMARK-HISTORY.md); they do not change the
diversification result below.

This directory holds a research programme that produced **thirteen product defects
and one negative result**. This file is the entry point: what exists, what it
claims, and what it does not.

> **Reading order.** The current synthesis is in
> [`../RESEARCH.md`](../RESEARCH.md), [`../BENCHMARK.md`](../BENCHMARK.md),
> [`../RESULTS.md`](../RESULTS.md), and [`../LIMITATIONS.md`](../LIMITATIONS.md).
> This directory is the evidence record behind those documents: protocols,
> per-round findings, defect reports, retractions, and the paper draft. Dated
> documents are snapshots of their round, not descriptions of `master`.

---

## Start here

| If you want to | read |
|---|---|
| the paper | `paper-draft.md` — a controlled comparison; the family effect was a callable-count artefact (§5.1b), and §6 carries thirteen defects |
| the product-security adversarial benchmark paper | post-audit generic single-column `article` preprint manuscript [`../../paper/main.tex`](../../paper/main.tex) / [`../../paper/main.pdf`](../../paper/main.pdf) (32 pages) with verified references, trust-boundary/workflow diagrams, strict validity matrix, reproducibility bundle and review in `paper/`; pointer at `security-benchmark-paper-draft.md` |
| whether the artefact runs | `python3 scripts/transfer/artefact_gate.py` — **38 artefacts at one index**, 0 failures; `gate-count.json` is the authoritative record |
| the defects | `paper-draft.md` §6, or the individual files below |
| the benchmark | `task-validity.md`, `real-corpus-tasks.md`, `external-tasks-evaluated.md` |
| what went wrong | `retraction-cost-curve.md`, `fourth-review-reframing.md`, and the eight retractions |

---

## The research question and its answer

**Question.** Does per-build diversification of Python source obfuscation raise
the cost for an attacker to identify a function?

**Answer (withdrawn three times, now a methods note).** A specification-derived
property set is semantic, and a semantics-preserving transformation has no
channel to it. Any null it produces is predicted by the construction, so the
instrument cannot measure the question.

That claim survived three independent reviews that each broke a larger one:

| round | claim before review | after |
|---|---|---|
| 34 | flat cost curve | withdrawn: attacker was memoryless |
| 71 | negative result, bounded | withdrawn: bound measured the wrong quantity |
| 79 | bounded null at 2 probes | withdrawn: bound is a non-sequitur |

---

## The defects

Thirteen, of which ten could not have been found by the project's own tests.

| # | defect | symptom | document |
|---|---|---|---|
| 1 | 30-day expiry | artefact stops decrypting after a month | `paper-draft.md` §6.2 |
| 2 | false opaque predicates | functions silently return `None` | `paper-draft.md` §6.2 |
| 3 | emptied dataclass | does not compile | `evidence-archive.md#dataclass-body-strip` |
| 4 | unbound import/kwarg names | fails at import | `evidence-archive.md#dataclass-body-strip` |
| 5 | string `match` patterns | does not compile | `evidence-archive.md#match-pattern-rename-defect` |
| 6 | plain-import bindings | fails at import | `artefact-gate.md` |
| 7 | `from __future__` hoisting | does not compile | `evidence-archive.md#future-import-defect` |
| 8 | builtin names in the function table | fails at import | `evidence-archive.md#table-key-folding-defect` |
| 9 | an `except` that returns the input | silently returns unobfuscated source | `evidence-archive.md#swallowed-exception-returns-original` |
| 10 | names preserved in one place, renamed in another | fails at import | `evidence-archive.md#invented-return-tuple-defect` |
| 11 | `import typing` stripped as an annotation | fails at import | `evidence-archive.md#requests-urllib3-attempt` |
| 12 | class-body alias value renamed | fails at import | `evidence-archive.md#requests-urllib3-attempt` |
| 13 | public exports renamed, importer not | fails to import from its own package | `evidence-archive.md#requests-urllib3-attempt` |

Twelve of thirteen are fixed; the thirteenth is a design question, measured in the paper's section 6.4. The guards live in `tests/test_*` and are named
in `artefact-gate.md`.

A **separate later study** applied each build flag alone and executed the
result; it found eight further defects (D1–D8), none reachable from the
benchmark payloads. They are kept out of the thirteen above so the benchmark's
own count is not inflated by them. See
[`evidence-archive.md#transform-defects-2026-11`](evidence-archive.md#transform-defects-2026-11).

---

## The benchmark

| family | tasks | cells | source |
|---|---|---|---|
| hand-written | 9 | 27 | `scripts/transfer/tasks.py` |
| repository corpus | 8 | 24 | `scripts/transfer/real_tasks.py` |
| external: more_itertools | 3 | 12 | `corpus/external/recipes.py` (MIT) |
| external: cpython statistics | 1 | 3 | `corpus/external2/statistics.py` (PSF) |
| external: boltons | 0 gated | — | `corpus/external3/strutils.py` (BSD-3), gate only |
| external: boltons bulk | 0 gated | — | `corpus/bulk/iterutils.py` (BSD-3), gate only |
| external: more_itertools package | 0 gated | — | `corpus/pkg/more_itertools/` (MIT), gate only |
| stress fixture | — | — | `corpus/fixtures/stress.py` |

Validity: every gated cell has a unique evaluator-decided identity and a
singleton attacker set. `evidence-archive.md#sibling-separation-audit` records the audit.

---

## Instruments

| instrument | what it answers | how to run |
|---|---|---|
| artefact gate | does the output compile, import and run — **38 artefacts, 4 corpus families, seed sweep** | `python3 scripts/transfer/artefact_gate.py --variants 1 --seeds 4242` |
| reproduction | are the paper's numbers still true | `python3 scripts/transfer/reproduce.py` |
| validity | is the task scoreable | `python3 scripts/transfer/evaluate_tasks.py` |
| external validity | do third-party tasks pass | `python3 scripts/transfer/evaluate_external.py` |

All are deterministic: explicit seeds, no network, repository inputs.

---

## What is not done

| gap | why it is open |
|---|---|
| **external corpus at scale** | `evidence-archive.md#corpus-acquisition-plan` has the protocol; 4 sources acquired, 12–15 needed. The binding constraint is specification, not fetching — `evidence-archive.md#external-fetch-attempt` measured 0 usable tasks from 38 KB of plumbing, and `evidence-archive.md#in-repo-corpus-yield` measured 37% docstring coverage in-repo |
| **analyst-minutes** | `evidence-archive.md#authoring-cost-proxy` prices the specification work in assertions; turning that into human time needs a study |
| **systematic review** | `evidence-archive.md#novelty-search-log` is a documented screen (eight queries, fifteen sources), not a PRISMA review; OFCI is the closest prior and the paper says so |
| **the study itself** | blocked by the first two |

---

## Retractions, because they are the evidence

Eight claims were withdrawn after checking. Each is recorded next to what it
corrected rather than deleted:

1. round 3 — reproducibility by seeding derivation inputs
2. round 39 — a shifted-timestamp experiment that tripped the self-check
3. round 51 — a diff of two nonexistent files
4. round 52 — a pre-pin copy of the session key
5. round 56 — a hand-typed interval instead of a measured one
6. round 71 — the flat cost curve
7. round 79 — the two-probe bound
8. round 102 — a "seventh defect" that was an invalid fixture

Five of the eight were my own instrument failing, not the system under test.
That is the ratio this programme should be judged on: **the checks caught the
checker more often than they caught the product**, and the product still yielded
thirteen defects.

---

## Sealed reports

The author's workspace holds sealed reports under
`research-reports/adversarial-obfuscator-research-readiness/`. They are
**outside this repository** and are not committed here. Each claim in them is
bound to a content-addressed evidence snapshot and re-hashed on read, so a
claim that no longer matches its evidence is marked rather than trusted. The
in-repository documents are the durable record; the sealed reports are the
author's local archive.

---

## Final state

| | |
|---|---|
| defects found | **thirteen** |
| fixed and guarded | **twelve** |
| open, measured decision | **one** (cross-module exports, §6.4) |
| from code the project did not write | **ten of thirteen** |
| test suite | 4527 passed, 4 skipped |
| artefact gate | 38 artefacts, 0 failures |
| reproduction | 10 of 10 tables |
| document guards | 21 |
| sealed reports | 65 |

An intermittent failure in `test_tls_context.py` cost fifteen rounds and turned out to be
**two Python installations on the same machine** — the suite runs under one that satisfies
the `cryptography` pin, the failing runs used another that did not. **No product defect.**
Recorded in `evidence-archive.md#test-isolation-flake`; the lesson is `which python3` before reading a
version from it.

---

## A note on how this was made

Two hundred and fifty-four rounds of autonomous work, each one round-sized: a measurement, a
fix, a correction, or a retraction. The pattern that held throughout:

- **every claim got a check**, and the check was written to fail when the claim is wrong;
- **every check got a stated blind spot**, because a check that cannot fail is not a check;
- **every wrong turn was recorded beside the claim it corrected**, twelve times, including the
  fifteen-round search for what turned out to be two Python installations.

The research question was answered negatively and late; the defects were found early and
repeatedly. If you are reading this to decide whether the paper is right, read section 6 first —
it is the part that rests on reproductions rather than on inference.
