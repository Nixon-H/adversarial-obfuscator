# F4 — native-compilation fallback path (pipeline.py 6648-6664)

## Evidence

```
if args.native or getattr(args, 'native_only', False):
    ...
    native_blob = any(native_blobs.values())
    if native_blob: ... FORCE_NATIVE_EXEC = True
    else:
        UI.fail("Native compilation failed, using Python mode")  # does NOT exit
        native_blob = ""
        VARS["FORCE_NATIVE_EXEC"] = False
```

`UI.fail` prints but does not terminate the build (verified: the output-
generation stage below continues unconditionally).

## Analysis

Two distinct cases sharing one branch:

1. **plain `--native`**: compilation failure → build continues → artifact
   ships WITH the Python fallback path armed. The customer-visible artifact
   runs correctly and is indistinguishable at runtime from a native-armed
   build. The operator-requested protection layer is absent; the only signal
   is stdout text during the build — not a control in unattended/CI builds.
   Classification: **architectural inconsistency, silent-downgrade class**
   (Phase 2.3). Severity moderate: the Python layers still protect, but the
   requested native layer's absence is not enforced anywhere downstream.
2. **`--native-only`**: FALLBACK_BLOB is "DISABLED" in the loader, so no
   Python artifact can ship — compilation failure yields a build that
   "succeeds" producing an artifact which always refuses at runtime.
   Fail-closed but useless: availability/quality defect, NOT a security
   downgrade. Same remediation covers both.

## Why existing tests missed it (Phase 11.1)

The build-time verification (`test_protected_file`) compares behavioral
output equality — a Python-mode artifact passes it identically. No test
asserts that a requested native layer is present in the shipped artifact;
the invariant "requested protection actually shipped" is untested.

## Remediation (smallest safe)

When `--native` or `--native-only` was explicitly requested and compilation
produces no blob: hard-fail the build (SystemExit non-zero) instead of
continuing. The fallback remains available to operators who want it by
simply not requesting native — best-effort is the default already, so no
legitimate workflow loses anything.

## Status

OPEN — awaiting implementation + regression test asserting build failure
when native compilation is forced to fail in a controlled repro.
