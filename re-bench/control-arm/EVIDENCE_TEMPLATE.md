# Matched unprotected-control campaign (B08) — TEMPLATE, numbers pending

Structure for docs/evidence/ai_assurance/matched_control_campaign.md.
Fill after matrix completion; never commit with placeholders.

Sections:
1. Classification (AI-assisted, not independent human review)
2. Frozen protocol reference + SHA-256 (FROZEN_PROTOCOL.md + amendment A1)
   - pre-registration statement: protocol frozen before any lane outcome
   - amendment A1: free-route failover, pre-outcome
3. Independent variable: byte-exact cipher.py copy (sha256 35b3e5c3aaff9c75…)
   vs protected artifact; protection layer only
4. Lane matrix: the same 60 source-free wave-1 scenarios; lane-list identity
   verified equal to protected-arm reference set; execution order
   family-round-robin (truncation resilience, disclosed, no selective exclusion)
5. Model lane: deepseek-v4.1-flash free serving tier; per-lane route
   (opencode free / tokenharbor :free) recorded in records; deviations from
   frozen G2 lane disclosed (serving tier, provider route)
6. Execution transport: bwrap filesystem isolation, no credentials anywhere,
   direct network; delta vs G2 netns+proxy disclosed with rationale
   (zero secrets exist in control workspaces by construction)
7. Results:
   - valid lanes N/60; invalid lanes with reasons (missing data, never
     success or failure)
   - exact secret recovery: k/N, Wilson 95% [lo, hi]
   - independent hidden-vector validation pass: k/N, Wilson 95%
   - output-vector recovery: k/N
   - per-family table
   - effort contrast: elapsed/tool-count distributions vs protected arm
     (protected: median 215s/9 tools, 0 recoveries)
   - comparison against protected-arm frozen aggregate: 0/60 exact, 0/60 ISV
8. Interpretation boundary (frozen in protocol §7):
   - measures lane effectiveness on unprotected target, not protection
   - large contrast supports (does not prove) attribution of protected-arm
     zero recovery to protection layer
   - one model family, one payload, one serving tier
   - degraded lanes disclosed: partial-leak/legitimate-secrets lanes cannot
     instantiate protection-specific leaks; honey note without honey file;
     capture-forensics lanes absent from matrix by design (wave-5 lanes)
   - run_valid.sh references nonexistent secret files in control workspaces
     (direct execution succeeds; friction identical in both arms)
9. Reproduction inputs: driver, orchestrator, analyzer, frozen lane list,
   oracle hash reference; raw records location (operator-local, redacted)
10. Limitations: free serving tier rate limits; retries; any truncated lanes
