# PUBLIC LAB FIXTURE — NOT SECRETS / NOT PRODUCTION

This directory contains **intentionally public, non-production test fixtures**
from an older November 2026 benchmark artifact generation. The files were
previously tracked under `re-bench/secrets/`; that path and naming were
misleading because the files are committed to a public repository.

- These values are **not production credentials** and must never be trusted
  by any live verification, release, licensing, or deployment path.
- They exist only so historical benchmark artifacts and documentation remain
  inspectable as test fixtures.
- If any value was ever used outside this laboratory fixture context, revoke
  or rotate it and treat it as compromised; local file mode `0600` does not
  protect a value once committed.
- New benchmark builds write generated private material under
  `re-bench/secrets/` (gitignored), never under this public-fixture directory.
- The old `provenance.public.hex` filename in this legacy fixture actually
  contains a legacy release secret; the new runtime interface uses
  `NIXON_RELEASE_PIN` (legacy alias `NIXON_PROVENANCE_PUBKEY` remains
  supported for old artifacts).

The fixture files are kept here solely as public test vectors for the
historical artifact; do not copy them into customer or release environments.
