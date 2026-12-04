
## Round 6 (2026-12-04, head `25eb180e`) — measurement-chain repair + for-target shapes

### Compiler increment

- **for-target attribute/subscript shapes** (`25eb180e`): `for c.v in xs` /
  `for d[k] in xs` compile through the same value-first ordering as the
  assignment statement — the iteration-produced value inherently precedes
  object evaluation, so the item occupies the value position and object/
  slice compile after it. Verified exact both families/seeds: simple/nested
  attribute targets, computed-key subscripts, loop-body use, empty-iteration
  non-binding, mutating-iterable interaction. 4 regression pins; battery 66/66.

### Measurement-chain incident — root causes and repair

The postfix-v3 lane silently never ran in the original chain. Two independent
defects, both repaired:

1. **Malformed lane invocation** (both v2/v3 watchdog scripts): trailing
   bare `--parallel` with no argument — argparse exits instantly
   (`--parallel` is `type=int`). The v2 lane's 95 results came from the
   direct in-session launch, not its watchdog. Corrected relaunch uses
   `--parallel 6` explicitly.
2. **Wedged refresh build**: the first native-only refresh (started during
   the heavyweight absolute rebuild) blocked on `.builder.lock` flock while
   holding it — the parent wedged in `poll_schedule_timeout` on child pipes
   for 45+ minutes at 0% CPU. Killing the parent orphaned its compile child
   (still burning a core). Both killed; clean rebuild relaunched without
   contention. Lesson: check for orphaned `pipeline build` children after
   killing wedged builds (`ps -C python3 -o ppid,cmd`).

### Corrected autonomous chain (now live)

`postfix-v3-relaunch.sh` (logged to `postfix-v3-relaunch.log`): waits for the
native-only refresh build to exit, verifies artifact completeness
(cipher.py + dist), then launches the lane with the corrected invocation —
model `tokenharbor/deepseek-v4.1-flash-1017` matching the postfix-v2 measured
results for series comparability, variant `absolute-native-only`,
`--parallel 6`, suffix `_postfix_v3`.

### Frontier state

Coverage tail after round 6: nested try/finally (21), ClassDef-in-function
(17), non-name unpack targets (13 — machinery analysis done: needs
temp-drained left-to-right target stores after UNPACK for ordering
exactness), dict-unpack displays (genuine gap — needs piecewise merge loops
in expression emission; mapping-check semantics without string-key or
duplicate restrictions differ from call-kwargs merge).
