# NOTE: base image pinned by digest for release reproducibility
# (resolved 2026-09-23; refresh with: docker pull ubuntu:24.04 &&
# docker inspect --format='{{index .RepoDigests 0}}' ubuntu:24.04).
FROM ubuntu@sha256:008173c23f95b170204355c12626cb5a965d779a7e1283b09e9cffbb1bf33ca3 AS builder

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    build-essential \
    g++ \
    gcc-mingw-w64-x86-64 \
    python3 \
    python3-dev \
    python3-pip \
    llvm-dev \
    clang \
    lld \
    libclang-dev \
    zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*

# Install Rust. The installer script is checksum-verified before execution:
# piping curl into sh blind is the supply-chain shape Pinned-Dependencies
# flags. A rustup update that changes the script fails this build loudly;
# refresh with: curl -sSf https://sh.rustup.rs | sha256sum
RUN curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs -o /tmp/rustup-init.sh \
    && echo "d890e2fef6fa991b19cde2e608199bc1dca4e37f41f884edf8849ff693048de6  /tmp/rustup-init.sh" | sha256sum -c - \
    && sh /tmp/rustup-init.sh -y --default-toolchain 1.83.0 \
    && rm /tmp/rustup-init.sh
# LA-1069: the toolchain itself is now pinned (1.83.0) -- the pre-fix
# checksummed the installer script but let it resolve a mutable default
# toolchain at build time, so identical Dockerfiles produced different
# compilers and the image was not release-reproducible.  Refresh
# deliberately: bump the version here, verify the relay build, commit.
ENV PATH="/root/.cargo/bin:${PATH}"

# Add cross-compilation targets
RUN rustup target add x86_64-pc-windows-gnu aarch64-unknown-linux-gnu

# Copy project. SOURCE_COMMIT is supplied by the outer build command because
# .git is deliberately excluded from the context; the tester-stage manifest
# acceptance test can then bind the exact source revision honestly.
ARG SOURCE_COMMIT=""
ENV NIXON_SOURCE_COMMIT=${SOURCE_COMMIT}
WORKDIR /build
COPY . .

# Install Python dependencies (failures propagate: a tester image must
# never look green while broken). ubuntu:24.04 ships the PEP 668
# EXTERNALLY-MANAGED marker, so a bare `pip3 install` into the system
# environment is refused; --break-system-packages is required in this
# disposable build image.
# --ignore-installed avoids trying to uninstall distro-managed packages whose
# RECORD files are absent (notably wheel on Ubuntu 24.04).
# requirements.lock carries the artefact hashes; installing the version-only
# requirements.txt here would accept a substituted artefact in the build image
# that CI itself refuses (--require-hashes).
RUN pip3 install --no-cache-dir --break-system-packages --ignore-installed --require-hashes -r requirements.lock

# Build
RUN make all

# Testing image. The suite's compatibility/lint gates call ruff directly.
# requirements-dev.lock carries ruff hash-pinned (the bare ruff==0.16.1 line
# here had drifted from the lock's 0.17.6 and pinned no artefact hash).
FROM builder AS tester
# Node is a test-time dependency of the Cloudflare-worker and JS-digest
# compatibility tests. Install it only in the tester stage so the builder
# toolchain layer remains reusable.
RUN apt-get update && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*
RUN pip3 install --no-cache-dir --break-system-packages --ignore-installed --require-hashes -r requirements-dev.lock
# The in-container filesystem is slower than the developer host; keep the
# per-test safety net but allow enough headroom for build-heavy tests.
ENV NIXON_TEST_TIMEOUT=180
RUN make test
