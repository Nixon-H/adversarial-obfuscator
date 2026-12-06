from .tool_profiles import TOOL_PROFILES, profile_value


class ToolSimulator:
    """
    Produces realistic simulated scores based on public tool benchmarks.

    Maps metric thresholds to simulated scores:
    - CFG flattening > 50 blocks -> angr score 40/100
    - Opaque predicates > 20 -> rizin function recovery 35/100
    - MBA depth > 5 -> decompilation 25/100
    """

    def simulate(self, metrics: dict, tool: str) -> dict:
        # Fail-closed on unknown tools: silently scoring an unprofiled
        # tool as readelf (the old .get fallback) fabricates evidence.
        if tool not in TOOL_PROFILES:
            raise ValueError(
                "ToolSimulator.simulate: unknown tool %r (known: %s)"
                % (tool, sorted(TOOL_PROFILES))
            )
        profile = TOOL_PROFILES[tool]

        cfg_blocks = metrics.get('protected_blocks', 0)
        if isinstance(cfg_blocks, dict):
            cfg_blocks = cfg_blocks.get('protected_blocks', 0)
        for key in ('cfg_entropy',):
            entry = metrics.get(key, {})
            if isinstance(entry, dict):
                cfg_blocks = entry.get('protected_blocks', cfg_blocks)

        opaque_predicates = metrics.get('protected_opaque_predicates', 0)
        if isinstance(metrics.get('symbolic_resistance'), dict):
            opaque_predicates = metrics['symbolic_resistance'].get('protected_opaque_predicates', opaque_predicates)

        mba_depth = metrics.get('protected_mba_depth', 0)
        if isinstance(metrics.get('symbolic_resistance'), dict):
            mba_depth = metrics['symbolic_resistance'].get('protected_mba_depth', mba_depth)

        # LA-474: thresholds are structured records now -- unwrap the
        # numeric value; the record's evidence_class stays attached to
        # the result so aggregation can never present heuristic
        # estimation as a measured tool run.
        bb_acc = self._score_bb_accuracy(cfg_blocks, profile_value(tool, 'cfg_flatten_sensitivity'))
        fn_rec = self._score_function_recovery(opaque_predicates, profile_value(tool, 'opaque_predicate_limit'))
        decomp = self._score_decompilation(mba_depth, profile_value(tool, 'mba_depth_limit'))

        return {
            'bb_accuracy': bb_acc,
            'function_recovery': fn_rec,
            'decompilation': decomp,
            # Provenance tag: heuristic simulation from public
            # benchmarks, NOT a measured tool run. Aggregators must
            # surface this (cf. multi_tool tools_simulated).
            'simulated': True,
            'evidence_class': 'assumed',
        }

    @staticmethod
    def _score_bb_accuracy(blocks: int, sensitivity: int) -> int:
        # LA-503: monotone resistance estimate -- the pre-fix ladder was
        # doubly inverted (zero evidence -> 95, decreasing with protection).
        if blocks <= 0:
            return 5
        if blocks <= sensitivity // 4:
            return 25
        if blocks <= sensitivity // 2:
            return 45
        if blocks <= sensitivity:
            return 65
        ratio = blocks / sensitivity
        score = 65 + int(min(ratio - 1.0, 1.0) * 30)
        return min(95, score)

    @staticmethod
    def _score_function_recovery(opaque_count: int, limit: int) -> int:
        # LA-503: monotone resistance estimate (see _score_bb_accuracy).
        if opaque_count <= 0:
            return 5
        if opaque_count <= limit // 4:
            return 25
        if opaque_count <= limit // 2:
            return 45
        if opaque_count <= limit:
            return 65
        ratio = opaque_count / limit
        score = 65 + int(min(ratio - 1.0, 1.0) * 30)
        return min(95, score)

    @staticmethod
    def _score_decompilation(mba_depth: int, limit: int) -> int:
        # LA-503: monotone resistance estimate (see _score_bb_accuracy).
        if mba_depth <= 0:
            return 5
        if mba_depth <= limit // 4:
            return 25
        if mba_depth <= limit // 2:
            return 45
        if mba_depth <= limit:
            return 65
        ratio = mba_depth / limit
        score = 65 + int(min(ratio - 1.0, 1.0) * 30)
        return min(95, score)
