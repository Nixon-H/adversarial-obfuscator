"""Shared helpers for tests that execute emitted hybrid loaders.

Two distinct execution modes need different treatment:

* in-process namespace probes cannot satisfy the identity gate by design,
  so the tests that use them pass the generator's explicit
  ``identity_gate=False``/``self_check=False`` opt-outs locally;
* subprocess probes run the artifact as the interpreter's script, exactly
  like a user does, so they must stamp the hybrid self-check slots through
  the production stamper rather than execute the zero-slot build-time
  intermediate.
"""

from obfuscator.core.pipeline import _stamp_hybrid_selfcheck

_TEST_SELF_HMAC = "6a" * 32


def in_process_gate_kwargs(kwargs):
    """Add the explicit local opt-outs for an in-process namespace probe."""
    kwargs.setdefault("identity_gate", False)
    kwargs.setdefault("self_check", False)
    return kwargs


def stamp_loader_for_subprocess(src):
    """Stamp a loader probe with the production hybrid self-check stamper."""
    return _stamp_hybrid_selfcheck(src, _TEST_SELF_HMAC)
