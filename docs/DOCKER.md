# Docker lane

The docker lane is the zero-host-setup path: no compiler, Python dev headers,
Rust, or pinned-dependency hunting on your machine — everything runs inside
the pinned, digest-verified image. It is optional: the native toolchain and
the CI-distribution matrix both work without docker.

## What you get

- `builder` stage: the complete cross-compile toolchain (gcc, mingw-w64,
  clang/lld, Rust with x86_64-windows-gnu + aarch64-linux-gnu targets,
  Python 3) on a digest-pinned ubuntu:24.04. Rustup itself is
  checksum-verified inside the build — supply-chain shape consistent with
  the rest of the project.
- `tester` stage: builder + node + dev dependencies, and it RUNS THE FULL
  TEST SUITE as part of the image build — a green tester image is itself a
  verification proof.

## Quickstart

```bash
# full verification image — builds toolchain AND runs the test suite
docker build -t obfuscator .

# just the toolchain, faster, no tests
docker build --target builder -t obfuscator-builder .

# compose lane (builder + tester; BUILD_ID is threaded, secret keys are
# deliberately NOT -- they are scoped to the exact signing invocation)
docker compose up --build
```

## Notes

- `.git` is deliberately excluded from the build context; provenance inside
  the image comes from the copied tree, not repository metadata.
- Build time is dominated by the toolchain + test suite — tens of minutes on
  first build, cached afterwards. The tester stage is the slow part.
- The docker lane is an isolation/reproducibility convenience. It is NOT a
  security boundary for the output artifacts — artifact protection comes
  from the pipeline itself, identical inside or outside docker.
- Env-var configuration inside containers uses the same NIXON_* surface as
  the host — see ENVIRONMENT_VARIABLES.md; pass with `docker run -e` or the
  compose `environment:` block.
