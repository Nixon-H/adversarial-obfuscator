#!/bin/sh
set -eu
export NIXON_LOG_REDIRECT=0
export NIXON_TRACEBACKS=1
export NX_SEAL_SHARD=$(cat nx_seal_shard.hex)
export NIXON_PROVENANCE_PUBKEY=$(cat provenance.public.hex)
export NIXON_LICENCE=$PWD/runtime.licence
exec python3 artifact.py
