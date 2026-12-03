# Phase 11 CI Reliability Finding — matrix completion gap

## Evidence

2026-12-03: 15 consecutive `All checks` runs on master ALL cancelled
(8cf98632 through 6132bdc6) — supersession chain, zero completed full
matrices today. Sampled job outcomes within partial runs: 15/15 and 7/7
completed jobs green, zero failures ever observed. OSSF Scorecard green on
every commit throughout.

## Root cause analysis

`all-checks.yml` lines 44-57: `cancel-in-progress: true` is a DELIBERATE,
documented operator decision with correct reasoning (superseded pushes need
not finish; with cancel-in-progress:false nothing ever started). NOT a
workflow defect.

## The residual verification gap

The design's premise — "the newer commit's run proves the same thing" —
holds only if SOME run completes. During active sessions pushes arrive faster
than the hours-scale ~250-job matrix finishes, so no commit receives
full-matrix verification. Additionally there is no path-filtering: doc-only
evidence commits trigger the full native cross-platform matrix, needlessly
restarting the clock.

## Classification

Infrastructure design tradeoff, correctly implemented, with a real residual
risk. NOT an implementation defect. Required compensation per Phase 11/12:
the programme's final closure must include ONE completed full-matrix run on
the terminal HEAD (achieved by a push-quiet window — cheap, no workflow
change needed). Optional future hardening, operator's call: path-filter
docs-only commits out of the native matrix triggers.

## Status

Open — closes when a full matrix completes green on the terminal HEAD.
