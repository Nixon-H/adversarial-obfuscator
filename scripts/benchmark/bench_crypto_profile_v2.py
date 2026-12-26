#!/usr/bin/env python3
"""Microbenchmark for the built-in nx-crypto-v2 native profile.

Measures the production build-side primitives (HKDF key schedule +
``cryptography`` ChaCha20-Poly1305 sealing), the emitted stdlib-only pure
Python runtime opening path, and the historical Campaign G2 NXS1 stream
envelope for comparison.  It also records environment identity and writes a
machine-readable JSON report.

This is a local engineering benchmark, not an AI-attacker resistance study.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import platform
import random
import statistics
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from obfuscator.core import crypto_profile_v2 as c  # noqa: E402
from obfuscator.core.utils import (  # noqa: E402
    stream_xor_envelope, stream_xor_open,
)


def _cpu_model():
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return platform.processor() or "unknown"


def _version_line(argv):
    try:
        out = subprocess.run(argv, capture_output=True, text=True,
                             timeout=10).stdout.strip().splitlines()
        return out[0] if out else ""
    except Exception:
        return ""


def _env_identity():
    try:
        import cryptography
        crypto_ver = cryptography.__version__
    except Exception:
        crypto_ver = "unavailable"
    try:
        import Cython
        cython_ver = Cython.__version__
    except Exception:
        cython_ver = "unavailable"
    return {
        "platform": platform.platform(),
        "system": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
        "cpu_model": _cpu_model(),
        "python": sys.version.split()[0],
        "python_implementation": platform.python_implementation(),
        "cryptography": crypto_ver,
        "cython": cython_ver,
        "gcc": _version_line(["gcc", "--version"]),
        "clang": _version_line(["clang", "--version"]),
        "linux": " ".join(platform.uname()),
    }


# Two-sided 95% Student's t critical values for small samples.  The normal
# 1.96 multiplier understates uncertainty at n=5/10; use the exact t value
# when df is tabulated, and a conservative normal/t approximation otherwise.
_T_CRIT_95 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447,
    7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179,
    13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101,
    19: 2.093, 20: 2.086, 21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064,
    25: 2.060, 26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042,
}


def _t_critical_95(df):
    if df <= 0:
        return 0.0
    if df in _T_CRIT_95:
        return _T_CRIT_95[df]
    # >30 df: Cornish-Fisher expansion around 1.96 is adequate for reporting.
    z = 1.959963984540054
    return z + (z ** 3 + z) / (4.0 * df)


def _percentile(samples, pct):
    """Nearest-rank percentile (no interpolation); returns seconds."""
    if not samples:
        return None
    ordered = sorted(samples)
    idx = max(0, min(len(ordered) - 1, int((pct / 100.0) * len(ordered) + 0.999999) - 1))
    return ordered[idx]


def _bootstrap_median_ci(samples, resamples=2000, seed=20261222):
    """Percentile bootstrap 95% CI for the median (deterministic resampling)."""
    if not samples:
        return None, None
    rng = random.Random(seed)
    n = len(samples)
    medians = []
    for _ in range(resamples):
        resample = [samples[rng.randrange(n)] for _ in range(n)]
        medians.append(statistics.median(resample))
    medians.sort()
    lo = medians[int(0.025 * (len(medians) - 1))]
    hi = medians[int(0.975 * (len(medians) - 1))]
    return lo, hi


def _measure(fn, repeats=5, warmup=1):
    """Time fn after unrecorded warm-up runs; report median/percentiles/spread."""
    result = None
    for _ in range(max(0, warmup)):
        result = fn()
    samples = []
    for _ in range(repeats):
        start = time.perf_counter()
        result = fn()
        samples.append(time.perf_counter() - start)
    stdev = statistics.stdev(samples) if len(samples) > 1 else 0.0
    df = len(samples) - 1
    tcrit = _t_critical_95(df)
    ci95_t = (tcrit * stdev / (len(samples) ** 0.5)) if len(samples) > 1 else 0.0
    ci95_normal = (1.96 * stdev / (len(samples) ** 0.5)) if len(samples) > 1 else 0.0
    boot_lo, boot_hi = _bootstrap_median_ci(samples)
    return {
        "repeats": repeats,
        "warmup_runs": max(0, warmup),
        "mean_s": statistics.mean(samples),
        "median_s": statistics.median(samples),
        "p95_s": _percentile(samples, 95),
        "p99_s": _percentile(samples, 99),
        "stdev_s": stdev,
        "ci95_mean_halfwidth_s": ci95_t,
        "ci95_estimand": "mean",
        "ci95_method": "student_t_two_sided_95_mean",
        "ci95_t_critical": tcrit,
        "ci95_t_lookup": "exact_table_df_le_30_cornish_fisher_approx_df_gt_30",
        "ci95_normal_approx_halfwidth_s": ci95_normal,
        "median_bootstrap_ci95_low_s": boot_lo,
        "median_bootstrap_ci95_high_s": boot_hi,
        "median_bootstrap_resamples": 2000,
        "percentiles_note": "nearest-rank sample statistics; with small n p95/p99 equal or approach the maximum and are not reliable tail-latency estimates",
        "min_s": min(samples),
        "max_s": max(samples),
        "samples_s": samples,
    }, result


def _payloads():
    return {
        "empty": b"",
        "1KiB": bytes((i * 31) & 0xFF for i in range(1024)),
        "64KiB": bytes((i * 31) & 0xFF for i in range(64 * 1024)),
        "256KiB": bytes((i * 31) & 0xFF for i in range(256 * 1024)),
        "1MiB": bytes((i * 31) & 0xFF for i in range(1024 * 1024)),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--repeats", type=int, default=5)
    args = ap.parse_args()

    root_key = bytes(range(32, 64))
    context = c.canonical_context(
        platform="linux", purpose=c.PURPOSE_NATIVE_PAYLOAD,
        build_id="perf-build-001", artifact_class="native-only")
    root_prk = c.root_prk(root_key, "perf-build-001")
    purpose_key = c.derive_purpose_key(
        root_prk, c.PURPOSE_NATIVE_PAYLOAD, context)
    payloads = _payloads()
    report = {
        "schema": "nx-crypto-v2-performance/v1",
        "date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "environment": _env_identity(),
        "notes": [
            "Build-time seal uses cryptography ChaCha20Poly1305.",
            "Runtime open uses the emitted stdlib-only pure-Python RFC 8439 source.",
            "Production nonces are fresh OS-random 96-bit values.",
            "NXS1 numbers are the historical unauthenticated Campaign G2 stream envelope for comparison only.",
            "Each timed cell uses one unrecorded warm-up call followed by recorded perf_counter samples within one process (repeated timings are not independent benchmark sessions); p95/p99 are descriptive nearest-rank sample statistics and with n<=10 effectively approach the maximum, not reliable tail-latency estimates.",
            "ci95_mean_halfwidth_s is a two-sided 95% Student's t confidence interval for the sample MEAN (ci95_estimand=mean), not for the median; t lookup is exact-table for df<=30 and a Cornish-Fisher approximation for df>30; ci95_normal_approx_halfwidth_s is retained only for comparison.",
            "median_bootstrap_ci95_low_s/high_s are separate percentile-bootstrap 95% intervals for the median (2000 deterministic resamples); within-process repeated timings may be correlated, so conventional intervals should be interpreted cautiously.",
        ],
    }

    kdf_stats, _ = _measure(
        lambda: (c.root_prk(root_key, "perf-build-001"),
                 c.derive_purpose_key(root_prk,
                                      c.PURPOSE_NATIVE_PAYLOAD, context)),
        repeats=args.repeats * 20)
    report["kdf_hkdf_sha256"] = {
        "operations_per_sample": 1,
        "samples": kdf_stats,
        "ops_per_second": 1.0 / kdf_stats["median_s"] if kdf_stats["median_s"] else None,
    }

    seal_results = {}
    open_results = {}
    nxs1_seal = {}
    nxs1_open = {}
    overhead = {}
    for name, pt in payloads.items():
        # Build-time v2 seal (fresh random nonce each call).
        reps = args.repeats if len(pt) <= 256 * 1024 else max(2, args.repeats - 2)
        stats, _ = _measure(
            lambda pt=pt: c.seal_envelope(purpose_key, pt, context),
            repeats=reps)
        seal_results[name] = stats
        # Produce one sample for runtime opens / size overhead.
        env = c.seal_envelope(purpose_key, pt, context)
        env2 = c.seal_envelope(purpose_key, pt, context)
        if env == env2:
            raise RuntimeError("v2 seal_envelope repeated a full envelope under fresh nonces")
        parsed = c.parse_envelope(env, context)
        if parsed["ciphertext_len"] != len(pt):
            raise RuntimeError("v2 envelope ciphertext length mismatch")
        # Pure runtime open (same envelope, deterministic content; nonce differs
        # in the envelope but cost is length-dominated).
        # Pure runtime open. 1 MiB is slow but still repeated to report spread.
        reps_open = args.repeats if len(pt) <= 256 * 1024 else max(3, args.repeats // 2)
        ostats, opened = _measure(
            lambda env=env: c.open_envelope_with_key(purpose_key, env, context),
            repeats=reps_open)
        if bytes(opened) != pt:
            raise RuntimeError("v2 open_envelope_with_key round-trip mismatch")
        open_results[name] = ostats
        # Historical NXS1 comparison (unauthenticated stream, deterministic nonce).
        nx_env = stream_xor_envelope(pt, purpose_key, context=context.encode())
        nreps = args.repeats if len(pt) <= 64 * 1024 else max(3, args.repeats // 2)
        nstats, _ = _measure(
            lambda pt=pt, nx_env=nx_env: stream_xor_open(nx_env, purpose_key),
            repeats=nreps)
        nxs1_open[name] = nstats
        n_s, _ = _measure(
            lambda pt=pt: stream_xor_envelope(pt, purpose_key,
                                              context=context.encode()),
            repeats=nreps)
        nxs1_seal[name] = n_s
        overhead[name] = {
            "plaintext_bytes": len(pt),
            "nxs1_envelope_bytes": len(nx_env),
            "nxs1_overhead_bytes": len(nx_env) - len(pt),
            "nxae2_envelope_bytes": len(env),
            "nxae2_overhead_bytes": len(env) - len(pt),
            "nxae2_context_bytes": len(context.encode()),
        }
    report["v2_build_seal"] = seal_results
    report["v2_runtime_open_pure"] = open_results
    report["nxs1_seal_comparison"] = nxs1_seal
    report["nxs1_runtime_open_comparison"] = nxs1_open
    report["envelope_size_overhead"] = overhead

    # Peak temporary Python memory (tracemalloc) for build seal / pure open 64 KiB.
    pt = payloads["64KiB"]
    tracemalloc.start()
    env = c.seal_envelope(purpose_key, pt, context)
    seal_peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    tracemalloc.start()
    opened = c.open_envelope_with_key(purpose_key, env, context)
    open_peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    report["peak_temporary_memory_64KiB"] = {
        "seal_bytes": seal_peak,
        "open_pure_bytes": open_peak,
        "payload_bytes": len(pt),
    }

    # Parallel build behavior: 8 threads x 16 seals, verify unique nonces.
    def _job(i):
        pt_i = ("parallel-%d-" % i).encode() * 32
        e, n = c.seal_with_root_random(
            root_prk, c.PURPOSE_NATIVE_PAYLOAD, context, pt_i)
        return n, len(e)

    start = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        out = list(ex.map(_job, range(128)))
    par_elapsed = time.perf_counter() - start
    report["parallel_build"] = {
        "workers": 8,
        "jobs": 128,
        "elapsed_s": par_elapsed,
        "unique_nonces": len({n for n, _ in out}),
        "all_sizes_ok": all(sz > 0 for _, sz in out),
    }

    # Artifact-size/startup comparison on the actual example artifacts from
    # the reproducible example build, when present (read-only, optional).
    candidates = {
        "v2": ROOT.parent / "crypto-v2-example-default" / "dist" / "crypto_v2_demo_protected.py",
        "v1": ROOT.parent / "crypto-v1-example" / "dist" / "crypto_v2_demo_protected.py",
    }
    existing = {k: p for k, p in candidates.items() if p.exists()}
    if existing:
        report["example_artifacts"] = {}
        for label, p in existing.items():
            rec = {
                "path": str(p),
                "bytes": p.stat().st_size,
                "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
            }
            # Subprocess startup+run wall time (includes all loader gates and
            # payload; 3 repeats, median).
            if label in ("v1", "v2"):
                times = []
                for _ in range(5):
                    env = dict(os.environ, NIXON_LOG_REDIRECT="0")
                    start = time.perf_counter()
                    r = subprocess.run([sys.executable, p.name],
                                       cwd=str(p.parent), env=env,
                                       capture_output=True, text=True,
                                       timeout=60)
                    times.append(time.perf_counter() - start)
                    rec["last_returncode"] = r.returncode
                    rec["last_stdout"] = r.stdout.strip().splitlines()[-3:]
                rec["startup_run_samples_s"] = times
                rec["startup_run_repeats"] = len(times)
                rec["startup_run_median_s"] = statistics.median(times)
                rec["startup_run_p95_s"] = _percentile(times, 95)
                rec["startup_run_stdev_s"] = statistics.stdev(times) if len(times) > 1 else 0.0
            report["example_artifacts"][label] = rec

    text = json.dumps(report, indent=2, sort_keys=True)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
