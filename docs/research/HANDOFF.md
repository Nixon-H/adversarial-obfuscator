# Handoff: What To Do Next, And What Not To Repeat

**Written:** round 168. Read this before touching anything in `docs/research/`.

> **Currency note (2026-12-01).** This handoff is a round-168 snapshot and its
> round-168 facts are preserved below unchanged, but three numbers have moved:
> the paper is now **626 lines** (not 581); the documentation tree was
> consolidated — the "69 research documents" are now **23 live files** with 53
> merged notes preserved in `evidence-archive.md`; benchmark-history and
> audit-history consolidated documents now exist at the top level of `docs/`.
> The substantive state below (defect counts, the open product decision, the
> cannot-do list) is unchanged as of this note.

---

## Where things stand

| | |
|---|---|
| defects found | **thirteen found, twelve fixed** |
| test suite | **4524 passed, 4 skipped, 1 failed** — the failure is a `cryptography` version pin, not code (round 234) |
| artefact gate | **38 artefacts at one index**, 0 failures (`gate-count.json` records it) |
| reproduction | **10 of 10 tables match** |
| paper | 581 lines; claim scoped to 11 load-bearing tasks, 2 independently specified |
| research documents | 69 |
| sealed reports | 64 |

Everything measurable is measured. Five instruments are green, and the suite's one failure is a deployment statement that explains itself. The three things
that matter most are outside this repository's reach — see "What cannot be done
from here" below.

---

## The one thing worth doing next

**Decide whether public exports may be renamed.** This is the only open defect and it
is a **product decision**, not a fix (round 212). `attr/_cmp.py` declares a public
function and no `__all__`; the renamer renames it correctly by its own rules, and
`attr/__init__.py`'s `from ._cmp import cmp_using` then fails.

Three exits, none of them local to a module:

1. **stop renaming public module-level functions** — safe, and gives up most of the
   identifier obfuscation the tool exists for;
2. **rewrite the importer too** — a whole-program pass over every module in a package,
   which is a redesign of `obfuscator/core/sources.py`;
3. **require `__all__`** and refuse to obfuscate without it — honest, unusable on most
   real packages.

The current behaviour picks none of them and silently produces a module its own package
cannot import. Whichever is chosen, it should be **documented as a contract** rather
than left implicit.

## After that

The gate still writes **one flat directory per package**, so `urllib3` (subpackages) and
`requests` (depends on `urllib3`) cannot be gated. `shutil.copytree` fixes the layout —
round 211 confirmed it — but only once the export question above is settled, because
copying trees makes each package's real `__init__.py` run and the re-export failure
appears immediately.

---

## What cannot be done from here

| gap | why not |
|---|---|
| **An independent specification** | All 38 properties are written by this programme's author. Someone else has to write specifications for the same functions without seeing them. The paper names this as the primary limitation. |
| **Analyst time** | Probes are a resolution unit. No human has been timed. A study needs people and a protocol, not a script. |
| **Comprehension** | Identification is not understanding. Nothing here tests whether an analyst could explain or repair a recovered function. |
| **A venue** | The paper is a draft. Submitting it is a decision, not a task. |
| **External review** | The goal asked for opinions from an advanced model. Four reviews happened, all by the same author. That is not the same thing and the record says so. |

---

## Resolved, and there was no defect: two interpreters

`tests/test_tls_context.py` failed in 2 of 8 full runs and passed in isolation every time.
Fifteen rounds went into an ordering hypothesis that six runs refuted, a recorder, and four
green runs.

Round 250 found the answer, and it is not a defect:

```
cryptography in the suite's python: 50.0.2, has DeprecatedIn50   <- satisfies the 50.0.0 pin
cryptography in another python:     46.0.7                      <- produced the tracebacks
```

**Two Python installations exist on this machine.** Rounds 231 and 238 ran under the old one;
rounds 241 onward under the new one. Rounds 234 and 247 read the version from a plain
`python3 -c` and concluded the environment was broken — reading the **wrong interpreter**.

| observation | explanation |
|---|---|
| TLS tests fail with missing `DeprecatedIn50` | that run used the 46 interpreter |
| the pin test reports 46.0.7 | same run, same interpreter |
| both pass later with no environment change | the **interpreter** changed, not the environment |

**Nothing in the product is wrong.** The pin is satisfied and the TLS tests pass.

**The lesson:** `which python3` before `import cryptography`. Five times in this programme an
instrument was not the instrument — a short grep range, a reducer that altered its input, a dict
read backwards, an AST read predicting a runtime count, and now a version read from the wrong
binary. Every one produced a confident, specific, wrong answer.

## The five rules this programme paid for

Each of these was learned by getting it wrong at least once. They are listed in the
order they cost the most.

### 1. A failing instrument is not evidence about the system

Three times an instrument produced an alarming, specific, wrong answer:

| round | instrument | how it lied |
|---|---|---|
| 102 | fixture | the input was not valid Python |
| 132 | grep | the range ended three lines short of the code |
| 135, 14a | reducers | pruning created the very failure they reported |

**Before trusting a failure: prove the instrument works.** Compile the fixture,
check the range, parse the reduced output.

### 2. Check the baseline before blaming your change

Rounds 123 and 124 reverted two possibly-correct fixes because the suite had
failures that predated them. The eleven failures had been there for fourteen rounds.

**Run the same test on a clean tree.** Four seconds.

### 3. Reproducibility before reduction

Round 139 spent a round bisecting a defect that was nondeterministic in its
**input-dependence**, so every edit changed the outcome. The bisect "found" 31 of
42 function bodies to be responsible — which is noise.

**First make the defect reproduce from a fixed input. Then bisect.** And when
bisecting prose or code, the reduction must be **structure-preserving** —
`ast.parse` after every step, not just "does it still fail".

### 4. Rename on lookup, not at visit time

Four defects in four subsystems were one rule: **a value must have one owner.**

| defect | two owners |
|---|---|
| 30-day expiry | pack-time window vs run-time window |
| `hexversion` | import binding vs renamed use |
| `_sumprod` | aliased import vs fallback assignment |
| builtin table names | table value vs renamed reference |

### 5. A revert is not complete until its call sites are gone

Round 123 reverted a file and left a call to the removed helper. The resulting
`TypeError` was swallowed by an `except` that returned the caller's own source, and
**eight rounds** were spent investigating symptoms of that one stale line.

**And:** an `except` that returns the input turns every future bug into silence.
`apply_ast_mutation` still does this — see below.

---

## Known open items, with severity

| item | severity | note |
|---|---|---|
| `apply_ast_mutation` returns `(source_code, {})` on any exception | **medium** (was high) | **Round 169: it now emits a `RuntimeWarning` naming the exception and saying the caller receives unobfuscated source.** The return is unchanged for compatibility with 34 test and 8 production call sites, but the failure is no longer silent, and `python -W error::RuntimeWarning` turns it into a raise. A full re-raise is still the correct end state. |
| one package un-gated | low | `requests`; mechanical, see above. |
| `MAX_PROFILES`/other `_511` ORs | none known | Lower bound only; nothing above it is claimed. |

---

## What not to do

- **Do not add test skips** to make the suite green. The programme's standing rule.
- **Do not widen a conservative guard** to accommodate a false positive. Change the
  text instead — rounds 152 and 155 both did this correctly.
- **Do not trust a bisect** without first confirming the defect reproduces from a
  fixed input.
- **Do not quote a green suite from an earlier round** as current. Round 111's
  result was quoted for fourteen rounds while the suite was red.
- **Do not claim an option works because it is accepted.** That was defect #9's
  shape; it took three rounds to find and it was wrong.

---

## The honest summary

The research question was answered **negatively**, and the answer is about the
**instrument** rather than the defence: a specification-derived property set is
semantic, so transform-family variation has no channel to it, and any null it
produces is predicted by its own construction.

What the work produced that outlives the question: **thirteen silent failure modes in
the obfuscator**, six of which the project's own tests could not have found, and
five instruments that fail in different directions.

The paper says all of this. Where it says something the evidence does not support,
it marks it `[unverified]` rather than deleting it.
