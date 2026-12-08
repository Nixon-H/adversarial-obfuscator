"""
__init__.py

Purpose:
Package initializer for the runtime security module. This initializer is
intentionally empty: ChallengeResponse and PythonORAM live in their concrete
submodules and are NOT re-exported here. Import them from
``scripts.runtime.challenge_response`` or ``scripts.runtime.oram_sim``
directly.

Architectural Role:
Serves as the namespace package for runtime-level security primitives
that execute alongside protected code. These modules provide
cryptographic attestation and access-pattern obfuscation that operate
at the Python/runtime layer.

Security Relevance:
Empty init — no security properties. Exists to enable importing from
the submodules. The submodules themselves provide challenge-response
authentication and ORAM-based access pattern hiding.

NOTE: data_protector codegen imports PythonORAM from
scripts.runtime.oram_sim (where PythonORAM = PathORAM alias). This
package does NOT re-export it (namespace package); import from the
submodule directly.
"""
