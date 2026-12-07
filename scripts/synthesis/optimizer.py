"""
optimizer.py

Purpose:
Multi-strategy protection optimizer providing greedy, knapsack (DP),
and genetic algorithm approaches to select optimal protection sets
under security, overhead, and size constraints.

Architectural Role:
Advanced optimizer for the synthesis engine. Offers three strategies:
- optimize_with_greedy: fast, prioritizes security gain per cost ratio
- optimize_with_knapsack: optimal under combined overhead+size budget
- optimize_with_genetic: explores non-convex solution spaces

Execution Context:
Instantiated with the PROTECTION_COSTS dict. Each strategy returns a
ProtectionPlan. The caller (e.g., build pipeline) chooses which
strategy to use based on the desired trade-off between speed and
optimality.

Dependencies:
- engine (ProtectionPlan, ProtectionCost)
- Standard library (copy, math, random, typing)

Security Relevance:
The knapsack optimizer provides the theoretical optimal protection
set for a given overhead+size budget (assuming cost independence).
The genetic algorithm explores solutions the greedy solver would
miss, potentially finding higher-security plans at similar cost.

Maintenance Notes:
- The knapsack DP uses discretized budgets (overhead * 10, size * 200).
  This quantization may cause small rounding errors.
- The genetic algorithm uses a simple crossover (union of two parents)
  and mutation (add/remove protections). For complex constraints,
  a more sophisticated GA with constraint-handling may be needed.
- Pareto frontier filtering in pareto_frontier() is O(n^2); for
  large populations, a sweep-line algorithm is more efficient.
"""

from __future__ import annotations

import copy  # noqa: F401 (this line binds a name used by an embedded template)
import math  # noqa: F401 (this line binds a name used by an embedded template)
import random
from typing import Dict, List, Tuple

from scripts.synthesis.engine import ProtectionPlan, ProtectionCost

class ProtectionOptimizer:
    def __init__(self, costs: Dict[str, ProtectionCost]):
        self._costs = dict(costs)
        self._base_protections = [
            "cfg_flatten", "opaque_predicates", "mba_subs",
            "bogus_exceptions", "fragment_strings", "unicode_ids",
        ]

    def unknown_entries(self, plan: ProtectionPlan) -> List[str]:
        """LA-896: plan entries with no cost-model knowledge.

        The pre-fix silently ignored unknown protections in scoring and
        conflict logic -- a misspelled plan entry produced plausible-
        looking but incomplete results.  Unknowns are now surfaced so
        consumers can reject or repair them instead of trusting a plan
        whose contents were never modeled.
        """
        return [p for p in plan.protections
                if p not in self._costs and p not in self._base_protections]

    def _validate(self, plan: ProtectionPlan) -> bool:
        if not plan.protections:
            return True
        # LA-896: unknown entries INVALIDATE the plan -- silent
        # acceptance hid misspellings inside plausible-looking output.
        if self.unknown_entries(plan):
            return False
        pset = set(plan.protections)
        for p in plan.protections:
            cost = self._costs.get(p)
            if cost is None:
                continue
            for c in cost.conflicts:
                if c in pset:
                    return False
            for prereq in cost.prerequisites:
                # A prerequisite must be PRESENT: the old check inverted
                # this and rejected every plan that satisfied its prereqs
                # (audit round 2). ``skip_*`` entries are legacy inverse
                # flags (see costs.py): violated only when the skip flag
                # itself is in the plan — never when it is merely absent,
                # which made every IR-dependent protection unselectable.
                if prereq.startswith("skip_"):
                    if prereq in pset:
                        return False
                elif prereq not in pset:
                    return False
        return True

    def _annotate_constraint_status(self, plan: ProtectionPlan, targets: Dict[str, float]) -> None:
        """Mark honest non-satisfaction on every optimizer strategy.

        LA-1447: hard-budget filtering can never repair a mandatory base
        composition that is already over budget, and fitting overhead/size
        does not imply the requested security target was reached.  A plan is
        retained for diagnosis, but its rationale must not leave callers to
        mistake either condition for a satisfied optimization.
        """
        max_overhead = targets.get("max_overhead", 50.0)
        max_size = targets.get("max_size", 3.0)
        target_security = targets.get("target_security", 50.0)
        base_names = [nm for nm in self._base_protections if nm in self._costs]
        base_overhead = self._compute_total_overhead(base_names)
        base_size = self._compute_total_size(base_names)
        statuses = []
        if base_overhead > max_overhead or base_size > max_size:
            statuses.append(
                "INFEASIBLE: mandatory base protections alone exceed the "
                "requested overhead/size budget -- no valid plan exists")
        elif (plan.expected_overhead > max_overhead
              or plan.expected_size_multiplier > max_size):
            statuses.append(
                "VIOLATED: final composition exceeds budget (optimizer defect)")
        if plan.expected_security_score < target_security:
            statuses.append(
                "TARGET_UNMET: expected security "
                f"{plan.expected_security_score} below target {target_security}")
        if statuses:
            plan.rationale["_constraint_status"] = "; ".join(statuses)

    def _score(self, plan: ProtectionPlan, targets: Dict[str, float]) -> float:
        max_overhead = targets.get("max_overhead", 50.0)
        max_size = targets.get("max_size", 3.0)

        # LA-895: the pre-fix accepted plans up to 1.5x budget through
        # soft scoring -- the optimizer "satisfied" targets it actually
        # violated.  Budgets are now HARD constraints: any overage makes
        # the plan infeasible rather than merely penalized.
        if plan.expected_overhead > max_overhead:
            return -1e9
        if plan.expected_size_multiplier > max_size:
            return -1e9

        security_score = plan.expected_security_score
        overhead_penalty = max(0, plan.expected_overhead - max_overhead) * 2.0
        size_penalty = max(0, plan.expected_size_multiplier - max_size) * 20.0

        return security_score - overhead_penalty - size_penalty

    def optimize_with_greedy(self, targets: Dict[str, float]) -> ProtectionPlan:
        plan = ProtectionPlan()
        plan.protections = list(self._base_protections)

        candidates = []
        for name, cost in self._costs.items():
            if name in self._base_protections:
                continue
            score_per_cost = cost.security_gain / max(cost.overhead_percent + cost.size_multiplier * 10, 0.1)
            candidates.append((score_per_cost, name, cost))

        candidates.sort(key=lambda x: x[0], reverse=True)

        max_overhead = targets.get("max_overhead", 50.0)
        max_size = targets.get("max_size", 3.0)

        added = set(self._base_protections)
        for _, name, cost in candidates:
            if name in added:
                continue

            trial_protections = plan.protections + [name]
            trial_overhead = self._compute_total_overhead(trial_protections)
            trial_size = self._compute_total_size(trial_protections)

            if trial_overhead > max_overhead:
                continue
            if trial_size > max_size:
                continue

            trial_plan = ProtectionPlan(protections=trial_protections)
            if not self._validate(trial_plan):
                continue

            plan.protections.append(name)
            added.add(name)
            plan.rationale[name] = f"Greedy: score/cost ratio {score_per_cost:.2f}"

        plan.expected_security_score = self._compute_total_security(plan.protections)
        plan.expected_overhead = self._compute_total_overhead(plan.protections)
        plan.expected_size_multiplier = self._compute_total_size(plan.protections)
        self._annotate_constraint_status(plan, targets)
        return plan

    def optimize_with_knapsack(self, targets: Dict[str, float]) -> ProtectionPlan:
        max_overhead = targets.get("max_overhead", 50.0)
        max_size = targets.get("max_size", 3.0)

        items: List[Tuple[str, float, float, float, float]] = []
        for name, cost in self._costs.items():
            if name in self._base_protections:
                continue
            overhead_cost = cost.overhead_percent
            # Budget below is discretized at (max_size - 1) * 200, so the
            # per-item size cost must use the same *200 scale. At *100 the
            # effective size budget was doubled and the DP could select
            # protections whose combined size cost is twice the limit.
            size_cost = (cost.size_multiplier - 1.0) * 200
            combined_cost = overhead_cost + size_cost
            if combined_cost <= 0:
                combined_cost = 0.1
            items.append((name, cost.security_gain, overhead_cost, size_cost, combined_cost))

        n = len(items)
        overhead_budget = int(max_overhead * 10)
        size_budget = int((max_size - 1.0) * 200)
        # LA-894: the pre-fix allocated a dense (n+1) x (overhead*10+1)
        # x (size*200+1) Python object lattice for BOTH dp and choice --
        # moderate user targets produced hundreds of MB or worse.  The
        # lattice size is now bounded: targets requiring more cells than
        # the ceiling are refused honestly rather than allocating
        # attacker-controlled memory.
        cells = (n + 1) * (overhead_budget + 1) * (size_budget + 1)
        MAX_DP_CELLS = 5_000_000  # ~ two dense lattices within tens of MB
        if cells > MAX_DP_CELLS:
            raise ValueError(
                f"knapsack lattice would allocate {cells:,} cells "
                f"(ceiling {MAX_DP_CELLS:,}); reduce max_overhead/"
                f"max_size targets or use the greedy/genetic solvers")
        dp = [[[0 for _ in range(size_budget + 1)] for _ in range(overhead_budget + 1)] for _ in range(n + 1)]
        choice = [[[None for _ in range(size_budget + 1)] for _ in range(overhead_budget + 1)] for _ in range(n + 1)]

        for i in range(1, n + 1):
            name, gain, ov_cost, sz_cost, _ = items[i - 1]
            # LA-893: ceiling, never floor -- flooring undercounted cost
            # and let the DP exceed the very budgets it was solving under.
            ov_cost_int = max(1, math.ceil(ov_cost * 10))
            sz_cost_int = max(1, math.ceil(sz_cost))
            for o in range(overhead_budget + 1):
                for s in range(size_budget + 1):
                    dp[i][o][s] = dp[i - 1][o][s]
                    choice[i][o][s] = None
                    if o >= ov_cost_int and s >= sz_cost_int:
                        val = dp[i - 1][o - ov_cost_int][s - sz_cost_int] + int(gain * 10)
                        if val > dp[i][o][s]:
                            dp[i][o][s] = val
                            choice[i][o][s] = True

        o, s = overhead_budget, size_budget
        selected = []
        for i in range(n, 0, -1):
            if choice[i][o][s]:
                name, _, ov_cost, sz_cost, _ = items[i - 1]
                selected.append(name)
                o -= max(1, math.ceil(ov_cost * 10))
                s -= max(1, math.ceil(sz_cost))

        # LA-893: post-reconstruction validation -- the DP optimizes a
        # discretized relaxation, so the reconstructed selection is checked
        # against REAL costs, conflicts, and prerequisites.  Violations are
        # repaired by dropping the lowest-gain-density offenders until the
        # plan satisfies every constraint it claims to satisfy.
        def _real_overhead(sel):
            return sum(self._costs[nm].overhead_percent for nm in sel if nm in self._costs)

        def _real_size(sel):
            mult = 1.0
            for nm in sel:
                if nm in self._costs:
                    mult *= self._costs[nm].size_multiplier
            return mult

        changed = True
        while changed and selected:
            changed = False
            # conflict pairs: drop the lower-gain member
            for a in list(selected):
                for b in list(selected):
                    if a >= b or a not in self._costs or b not in self._costs:
                        continue
                    ca, cb = self._costs[a], self._costs[b]
                    if b in getattr(ca, "conflicts", []) or a in getattr(cb, "conflicts", []):
                        drop = a if ca.security_gain <= cb.security_gain else b
                        selected.remove(drop)
                        changed = True
                        break
                if changed:
                    break
            # prerequisites: drop selections whose prerequisites are absent
            if not changed:
                for nm in list(selected):
                    if nm not in self._costs:
                        continue
                    for req in getattr(self._costs[nm], "prerequisites", []):
                        if req not in selected and req not in self._base_protections:
                            selected.remove(nm)
                            changed = True
                            break
                    if changed:
                        break
            # real-cost budget validation: the FULL composition including
            # mandatory base protections -- LA-893's excluded-cost defect.
            if not changed:
                full = [nm for nm in self._base_protections if nm in self._costs] + selected
                if _real_overhead(full) > max_overhead or _real_size(full) > max_size:
                    if selected:
                        # LA-1447: dropping the lowest gain-density item is not
                        # constraint repair -- it can discard the globally best
                        # feasible plan (e.g. keep cheap+weak while dropping
                        # costly+strong even though the strong item alone fits).
                        # Evaluate each single-item removal against the REAL
                        # full composition and keep the feasible remainder with
                        # the highest security gain.  If no single removal fits,
                        # fall back to the greatest cost reduction and iterate.
                        base_names = [nm for nm in self._base_protections if nm in self._costs]
                        feasible = []
                        for cand in list(selected):
                            trial = [nm for nm in selected if nm != cand]
                            trial_full = base_names + trial
                            if (_real_overhead(trial_full) <= max_overhead
                                    and _real_size(trial_full) <= max_size):
                                gain = sum(self._costs[nm].security_gain
                                           for nm in trial_full if nm in self._costs)
                                feasible.append((gain, cand))
                        if feasible:
                            _gain, drop = max(feasible, key=lambda item: (item[0], -selected.index(item[1])))
                        else:
                            drop = max(selected,
                                       key=lambda nm: (self._costs[nm].overhead_percent
                                                       + (self._costs[nm].size_multiplier - 1.0) * 100.0)
                                       if nm in self._costs else 0.0)
                        selected.remove(drop)
                        changed = True

        # LA-893: honest infeasibility -- if the mandatory base composition
        # alone exceeds the budget, no valid plan exists and claiming one
        # would fabricate constraint satisfaction.
        base_only = [nm for nm in self._base_protections if nm in self._costs]
        infeasible = (_real_overhead(base_only) > max_overhead
                      or _real_size(base_only) > max_size)

        plan = ProtectionPlan()
        plan.protections = list(self._base_protections) + selected
        if infeasible:
            plan.rationale["_constraint_status"] = (
                "INFEASIBLE: mandatory base protections alone exceed "
                "the requested overhead/size budget -- no valid plan exists"
            )
        elif _real_overhead([nm for nm in plan.protections if nm in self._costs]) > max_overhead or \
                _real_size([nm for nm in plan.protections if nm in self._costs]) > max_size:
            plan.rationale["_constraint_status"] = (
                "VIOLATED: final composition exceeds budget (optimizer defect)"
            )
        plan.expected_security_score = self._compute_total_security(plan.protections)
        plan.expected_overhead = self._compute_total_overhead(plan.protections)
        plan.expected_size_multiplier = self._compute_total_size(plan.protections)
        self._annotate_constraint_status(plan, targets)
        for s in selected:
            plan.rationale[s] = "Knapsack: optimal under combined overhead+size budget"
        return plan

    def optimize_with_genetic(
        self,
        targets: Dict[str, float],
        population: int = 50,
        generations: int = 100,
        seed: int = 0,
    ) -> ProtectionPlan:
        # LA-895: the pre-fix drew from process-global unseeded
        # randomness -- irreproducible plans and inter-thread
        # interference.  A local seeded generator makes optimization
        # deterministic and reproducible by default.
        rng = random.Random(seed)
        all_protections = [n for n in self._costs if n not in self._base_protections]
        pop: List[List[str]] = []
        for _ in range(population):
            extra = [p for p in all_protections if rng.random() < 0.3]
            pop.append(list(self._base_protections) + extra)

        def make_plan(prots: List[str]) -> ProtectionPlan:
            p = ProtectionPlan(protections=prots)
            p.expected_security_score = self._compute_total_security(prots)
            p.expected_overhead = self._compute_total_overhead(prots)
            p.expected_size_multiplier = self._compute_total_size(prots)
            return p

        best_plan = make_plan(list(self._base_protections))
        best_score = -1e9

        for gen in range(generations):
            scored: List[Tuple[float, List[str]]] = []
            for prots in pop:
                plan = make_plan(prots)
                score = self._score(plan, targets)
                if score > best_score and self._validate(plan):
                    best_score = score
                    best_plan = plan
                scored.append((score, prots))

            scored.sort(key=lambda x: x[0], reverse=True)
            keep = max(2, population // 5)
            parents = [s[1] for s in scored[:keep]]

            new_pop = list(parents)
            while len(new_pop) < population:
                p1 = rng.choice(parents)
                p2 = rng.choice(parents)
                split = rng.randint(0, min(len(p1), len(p2)))
                child = list(set(p1[:split] + p2[split:]))
                if rng.random() < 0.2:
                    removable = [c for c in child if c not in self._base_protections]
                    if removable and rng.random() < 0.5:
                        # LA-895: mutation may never drop mandatory
                        # base protections -- the pre-fix removed any
                        # entry including base entries the model says
                        # are always included.
                        child.remove(rng.choice(removable))
                    else:
                        extra = [p for p in all_protections if p not in child and rng.random() < 0.3]
                        child.extend(extra)
                # LA-895: base protections are ALWAYS present, whatever
                # crossover produced -- repair, don't just patch empty.
                for base in self._base_protections:
                    if base not in child:
                        child.insert(0, base)
                new_pop.append(child)
            pop = new_pop

        self._annotate_constraint_status(best_plan, targets)
        return best_plan

    def pareto_frontier(self, plans: List[ProtectionPlan]) -> List[ProtectionPlan]:
        points = [(i, p.expected_security_score, p.expected_overhead, p.expected_size_multiplier) for i, p in enumerate(plans)]
        pareto: List[int] = []
        for i in range(len(points)):
            dominated = False
            _, si, oi, mi = points[i]
            for j in range(len(points)):
                if i == j:
                    continue
                _, sj, oj, mj = points[j]
                if sj >= si and oj <= oi and mj <= mi and (sj > si or oj < oi or mj < mi):
                    dominated = True
                    break
            if not dominated:
                pareto.append(i)
        return [plans[i] for i in pareto]

    def score_plan(self, plan: ProtectionPlan, targets: Dict[str, float]) -> float:
        return self._score(plan, targets)

    def _compute_total_security(self, protections: List[str]) -> float:
        total = 0.0
        for p in protections:
            cost = self._costs.get(p)
            if cost is not None:
                total += cost.security_gain
        return min(total, 100.0)

    def _compute_total_overhead(self, protections: List[str]) -> float:
        total = 0.0
        for p in protections:
            cost = self._costs.get(p)
            if cost is not None:
                total += cost.overhead_percent
        return round(total, 2)

    def _compute_total_size(self, protections: List[str]) -> float:
        mult = 1.0
        for p in protections:
            cost = self._costs.get(p)
            if cost is not None:
                mult *= cost.size_multiplier
        return round(mult, 4)
