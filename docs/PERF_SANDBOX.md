# Performance and memory sandbox

Reproducible wall-time, CPU-time and peak-RSS measurements of this
repository, taken against a write-protected copy of the tree.

```
python3 scripts/perf_sandbox/run.py --list
python3 scripts/perf_sandbox/run.py --repeats 7
python3 scripts/perf_sandbox/run.py --workload obfuscate_payload --out results/perf
```

Each invocation writes `results.json` (the full record: every sample,
the snapshot identity, the host fingerprint) and `results.md` (the
summary table) into the output directory, and prints the table.

## Why a sandbox

A benchmark that runs in the checkout it is measuring can rewrite its
own inputs, inherit the operator's environment, and reuse whatever
bytecode cache the last build happened to leave behind. None of those
runs reproduce anywhere else. The sandbox removes all three:

| Confound | What the sandbox does |
| --- | --- |
| Measurement mutates the tree | Tracked code is copied into a snapshot whose write bits are cleared; `scripts/perf_sandbox/snapshot.py::assert_read_only` proves the freeze denies writes, and `verify_snapshot` re-digests the snapshot *and* the source after every run. A mutation fails the run instead of being averaged in. |
| Inherited environment | `scripts/perf_sandbox/run.py::_child_env` builds the child environment from nothing: pinned `PYTHONHASHSEED`, `TZ`, locale and `SOURCE_DATE_EPOCH`, no user site-packages, no inherited credentials. |
| Cold/warm bytecode cache | `scripts/perf_sandbox/snapshot.py::_precompile` compiles the snapshot once before freezing, so every run starts from the same warm cache. |
| Workload writes | The only writable path a workload sees is the scratch directory (its cwd, `HOME` and `TMPDIR`), which lives beside the results, not in the tree. |
| One noisy run | Warmup runs are discarded; the headline figure is the median of the repeats, reported next to the relative MAD. |

## Reading the numbers

- **Wall ms** is `CLOCK_MONOTONIC` around fork/exec to exit. **CPU ms**
  and **peak RSS** come from the kernel's `wait4` accounting for that
  one child and the descendants it reaped, so other processes are not
  counted. A busy host can still inflate CPU time through cache and
  frequency contention. Workloads are forked from a minimal launcher
  because Linux carries the forking process's memory into the child's
  peak; a program smaller than a bare Python interpreter would still
  read as that floor.
- **Wall rel. MAD** is the disagreement between repeats. A number with a
  large relative MAD is a property of the host, not of the code; raise
  `--repeats` or quiet the machine before quoting it.
- **Same output** compares the stdout of every repeat byte for byte. A
  `NO` means the workload did different work each run and its timings
  are not comparable; workloads whose stdout is their own timing report
  (`lowering_shims`) declare `deterministic_output=False` and show `n/a`.
- Absolute times do not transfer between hosts. The result document
  records the CPU model, kernel, interpreter, frequency governor and
  boost state so a reader can tell whether a comparison is meaningful,
  and `scripts/perf_sandbox/report.py::stability_notes` states the
  conditions that widen the spread.

## Workloads

Listed by `scripts/perf_sandbox/workloads.py::workload_names`; drivers live
in `scripts/perf_sandbox/drivers/`. `import_pipeline` is the fixed
import tax every build pays, `obfuscate_payload` and
`obfuscate_payload_large` are seeded AST transforms of the two examples,
`lowering_shims` is the per-call cost of the semantic-lowering kernels,
and `irgen_lower` is the SSA lowering stage.

Adding one means adding a `Workload` entry and, if it needs a body, a
driver that writes only into the scratch directory it is given.
`tests/test_perf_sandbox.py` pins that every declared workload resolves
to paths inside the snapshot or the scratch directory.

## Limits

- POSIX only: `scripts/perf_sandbox/launcher.py` forks, exec's and reaps
  each workload directly.
- `ru_maxrss` is the peak RSS of the largest single process in the
  workload, not the sum over its process tree and not an allocation
  profile. Use `scripts/crypto_v2_memory_capture.py` when the question
  is what is resident at a particular moment.
- The snapshot carries the tracked working tree, including uncommitted
  changes; the result document records the revision and a `dirty` flag,
  so a measurement of modified code is labelled as such rather than
  attributed to the commit.
