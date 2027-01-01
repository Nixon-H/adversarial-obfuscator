"""``--section-split`` must work through the real command line.

The loader-level behaviour is covered by ``test_section_split_wiring.py``:
the pack is emitted, the sections are sealed, the artifact runs, and a
tampered section kills it.

What that file does NOT cover is the path a user actually takes: the
CLI flag -> the pipeline kwarg -> the pack.  A break anywhere in that
chain would leave the feature silently inert, which is exactly the
state the module was in before it was wired up.

The pack itself cannot be grepped out of the artifact -- it is a sealed
literal by then -- so the evidence here is behavioural: the flag must
change the artifact, and the artifact must still run.
"""
import os
import subprocess
import sys

import pytest

# LA-1322: the byte-comparison test performs two builds inside a 1200 s
# outer budget.  A 30-minute subprocess timeout made the outer bound a lie.
# 420 s leaves margin for artifact execution and diagnostics even in the
# serial worst case while still allowing legitimate layer=2 builds.
BUILD_TIMEOUT_SECONDS = 420

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

PAYLOAD = '''\
def main():
    print("SECTION-CLI-OK")


if __name__ == "__main__":
    main()
'''


def _build(source, cwd, extra=(), env_extra=None):
    # Section-split tests verify the section pack, stream walker and
    # moving decryption, NOT the recursive packaging depth.  layers=2
    # keeps the build under the test timeout while still exercising every
    # section-split feature.
    env = dict(os.environ)
    env["NIXON_LOG_REDIRECT"] = "0"
    env["PYTHONPATH"] = REPO_ROOT + os.pathsep + env.get("PYTHONPATH", "")
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, "-m", "obfuscator.core.pipeline", "build", source,
         "--in-place", "--package", "layers=2"] + list(extra),
        cwd=cwd, env=env, capture_output=True, text=True, timeout=BUILD_TIMEOUT_SECONDS)


def _prepare(tmp_path, name):
    src_dir = tmp_path / name
    run_dir = tmp_path / (name + "-run")
    src_dir.mkdir()
    run_dir.mkdir()
    source = src_dir / "payload.py"
    source.write_text(PAYLOAD, encoding="utf-8")
    return src_dir, run_dir, source


def _packed_artifact(src_dir):
    """The runnable artifact the build ships in the source tree's dist/.

    The pre-2026-11 layout this helper originally encoded -- a
    ``*_Packed.py`` onion beside the source -- was deliberately eliminated:
    that file was a copy of the payload with every key in it, leaking
    beside the source, and the build now stages artifacts into dist/ even
    under --in-place (the source directory is a different trust boundary).
    The shipped production artifact is ``<stem>_protected.py``; the debug
    variant is excluded.
    """
    dist = os.path.join(str(src_dir), "dist")
    listing = sorted(os.listdir(dist)) if os.path.isdir(dist) else []
    candidates = [n for n in listing
                  if n.endswith("_protected.py") and "_dbg" not in n]
    assert candidates, ("no shipped protected artifact in dist/: %r"
                        % (listing or sorted(os.listdir(str(src_dir)))))
    return os.path.join(dist, candidates[0])


def _run(path):
    """Run the artifact; on a hang, dump its stack instead of nothing.

    This run timed out after 300 s on the 3.13 runner while the same
    artifact finishes in under a second here.  A bare TimeoutExpired says
    nothing about where it sits, so the child runs under faulthandler and
    gets SIGABRT on timeout.
    """
    env = dict(os.environ, NIXON_LOG_REDIRECT="0", PYTHONFAULTHANDLER="1")
    proc = subprocess.Popen([sys.executable, path], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, env=env)
    try:
        out, err = proc.communicate(timeout=300)
    except subprocess.TimeoutExpired:
        try:
            import signal as _signal
            proc.send_signal(_signal.SIGABRT)
        except Exception:
            pass
        try:
            out, err = proc.communicate(timeout=30)
        except Exception:
            out, err = "", ""
        print("[!] artifact run timed out; child stack:")
        print((err or "")[-4000:])
        raise
    return subprocess.CompletedProcess([sys.executable, path], proc.returncode, out, err)


import re as _dre

_XZ_B64_RE = _dre.compile(rb'"(/Td6WFoAAA[A-Za-z0-9+/=]+)"')
_BIG_LIT_RE = _dre.compile(rb'="((?:[^"\\]|\\.){10000,})"')
# Stamped literals are pure functions of the file's other bytes -- they
# differ as a CONSEQUENCE of any real change and would shadow it in the
# first-diff report.  Mask the full stamped set (self-checksums and the
# CFI sequence stamp), not just the digest.
_STAMPED_RE = _dre.compile(
    rb'_NX_(SELF_DIGEST|SELF_CK|SELF_HM|SELF_HK|CFI_SEQ) = "[0-9a-f]+"')


def _deep_diff_layers(first, second, max_layers=4):
    """Descend the nested packaging and name the differing emitted element.

    The byte-level divergence map above can say "the sealed blob differs"
    but not WHICH plaintext element leaked: the artifact is nested (outer
    source -> xz+b64 inner source -> encoded zip -> __main__.py loader
    source), so a small plaintext difference surfaces only as compressed
    avalanche offsets.  The 2026-12-26 CI flake (py3.10 shard, run
    51867897361) needed exactly this: the offsets said "key-material
    avalanche" but could not name the literal.  Walk inward and report the
    first differing line of each layer's source plus the zip member that
    carries it.
    """
    import base64 as _b64, io as _io, lzma as _lz, zipfile as _zf

    def _unescape(s):
        return s.replace(b'\\\\', b'\x00').replace(b'\\"', b'"').replace(b'\x00', b'\\')

    def _decode_blob(raw):
        for cand in (raw, raw[::-1]):
            for dec in (_b64.b64decode, _b64.b85decode, _b64.a85decode):
                try:
                    data = dec(cand)
                    if data[:4] in (b'PK\x03\x04', b'\xfd7zX'):
                        return data
                except Exception:
                    pass
        return None

    def _first_diff(a, b):
        la = _STAMPED_RE.sub(b'STAMPED', a).splitlines()
        lb = _STAMPED_RE.sub(b'STAMPED', b).splitlines()
        for i in range(min(len(la), len(lb))):
            if la[i] != lb[i]:
                return i, la, lb
        if len(la) != len(lb):
            return min(len(la), len(lb)), la, lb
        return None, la, lb

    out = []
    a, b = first, second
    for depth in range(max_layers):
        i, la, lb = _first_diff(a, b)
        if i is None:
            out.append("  layer %d: identical plaintext" % depth)
            return out
        out.append("  layer %d: sources %d vs %d lines, first diff at line %d:"
                   % (depth, len(la), len(lb), i))
        out.append("    first : %r" % la[i][:200])
        out.append("    second: %r" % lb[i][:200])
        mx, mz = _XZ_B64_RE.search(la[i]), _XZ_B64_RE.search(lb[i])
        if mx and mz:
            try:
                a = _lz.decompress(_b64.b64decode(mx.group(1)))
                b = _lz.decompress(_b64.b64decode(mz.group(1)))
                continue
            except Exception as e:
                out.append("  xz descent failed: %s" % e)
                return out
        ga, gb = _BIG_LIT_RE.search(la[i]), _BIG_LIT_RE.search(lb[i])
        if ga and gb:
            da = _decode_blob(_unescape(ga.group(1)))
            db = _decode_blob(_unescape(gb.group(1)))
            if da is not None and db is not None \
                    and da[:4] == b'PK\x03\x04' and db[:4] == b'PK\x03\x04':
                try:
                    za = _zf.ZipFile(_io.BytesIO(da))
                    zb = _zf.ZipFile(_io.BytesIO(db))
                    out.append("  zip members: %s vs %s"
                               % (za.namelist(), zb.namelist()))
                    for n in za.namelist():
                        av = za.read(n)
                        bv = zb.read(n) if n in zb.namelist() else b''
                        if av != bv:
                            out.append("  member %r differs (%d vs %d bytes)"
                                       % (n, len(av), len(bv)))
                            if n.endswith('.py'):
                                a, b = av, bv
                                break
                            return out
                    else:
                        return out
                    continue
                except Exception as e:
                    out.append("  zip descent failed: %s" % e)
                    return out
            if da is not None and db is not None:
                a, b = da, db
                continue
        return out
    return out


@pytest.mark.nixon_timeout(600)
def test_section_split_produces_a_working_artifact(tmp_path):
    src_dir, run_dir, source = _prepare(tmp_path, "split")
    # No count control exists anymore: splitting is unconditional, so the
    # plain CLI invocation is the maximal one.
    proc = _build(str(source), str(run_dir), [])
    assert proc.returncode == 0, proc.stdout[-4000:] + proc.stderr[-2000:]

    artifact = _packed_artifact(src_dir)
    run = _run(artifact)
    assert run.returncode == 0, run.stderr[-3000:]
    assert "SECTION-CLI-OK" in run.stdout, run.stdout[-2000:]


@pytest.mark.nixon_timeout(1200)
def test_seeded_builds_are_byte_reproducible(tmp_path):
    """NX_BUILD_SEED must pin the whole maximal build end to end.

    This scaffolding used to measure the retired --section-count control.
    The control is gone (splitting is unconditional), so the two-build
    harness now pins a supply-chain invariant that still matters at the
    CLI level: two invocations under the same pinned seed emit
    byte-identical artifacts, and both execute.
    """
    # Both builds run in the SAME directory layout so no path variance can
    # masquerade as nondeterminism: build once, stash the artifact, build
    # again, compare bytes.
    src_dir, run_dir, source = _prepare(tmp_path, "seeded")

    seeded = {"NX_BUILD_SEED": "424242"}
    assert _build(str(source), str(run_dir),
                  [], env_extra=seeded).returncode == 0
    first = open(_packed_artifact(src_dir), "rb").read()

    def _core_so_bytes():
        # The native core is the prime software-external nondeterminism
        # suspect (toolchain probing/codegen): if two seeded builds diverge
        # while their cores are byte-identical the leak is software-side,
        # and if the cores differ the artifact divergence is downstream of
        # the native build, not the mutation pipeline.
        for cand in (src_dir / "nixon_core.so", run_dir / "nixon_core.so"):
            if cand.exists():
                return open(str(cand), "rb").read()
        return None

    first_core = _core_so_bytes()
    assert _build(str(source), str(run_dir),
                  [], env_extra=seeded).returncode == 0
    second = open(_packed_artifact(src_dir), "rb").read()
    second_core = _core_so_bytes()
    if first != second:
        # Divergence map: the bare equality failure used to say nothing but
        # "different", and the self-digest field sits at byte ~200, so every
        # content divergence anywhere downstream surfaces as a digest
        # mismatch first and the real defect stays invisible.  Report the
        # digest-masked comparison (digest bytes merely reflect content),
        # the exact differing offsets and context windows, so a CI failure
        # names the leaking pass instead of needing a local reproduction.
        import re as _re
        _pat = _re.compile(rb'_NX_SELF_DIGEST = "[0-9a-f]{64}"')
        fm = _pat.sub(b'Z' * 80, first, count=1)
        sm = _pat.sub(b'Z' * 80, second, count=1)
        lines = [
            "two seeded maximal builds of the same payload differ: the seed "
            "does not pin the whole pipeline",
            "len(first)=%d len(second)=%d" % (len(first), len(second)),
            "digest-masked equal: %s" % (fm == sm),
        ]
        comp_a, comp_b = (fm, sm) if fm != sm else (first, second)
        span = min(len(comp_a), len(comp_b))
        offs = [i for i in range(span) if comp_a[i] != comp_b[i]]
        if len(comp_a) != len(comp_b):
            offs.append(span)
        lines.append("differing offsets: %d%s" % (
            len(offs), " (first 4000 scanned)" if len(offs) > 4000 else ""))
        for i in offs[:6]:
            lo = max(0, i - 48)
            lines.append("offset %d:" % i)
            lines.append("  first : %r" % comp_a[lo:i + 72])
            lines.append("  second: %r" % comp_b[lo:i + 72])
        # Divergence-shape and native-core diagnosis (2026-12-18, replacing
        # the first regex-based extraction attempt, which could never fire:
        # the loader's blob variables are minted names, the blob is base85
        # of XOR ciphertext, and the inner loader is itself sealed inside
        # the recursive packaging).  Two signals that DO work on the raw
        # artifacts:
        #   * divergence sparsity — a handful of clustered differing regions
        #     means a small plaintext change amplified by compression; dense
        #     uniformly-distributed differences mean key-material avalanche;
        #   * the native-core comparison — names the native build as the
        #     leak source or clears it.
        try:
            if first_core is not None or second_core is not None:
                lines.append("nixon_core.so: first=%s second=%s identical=%s" % (
                    "none" if first_core is None else "%dB" % len(first_core),
                    "none" if second_core is None else "%dB" % len(second_core),
                    first_core == second_core))
            span2 = min(len(comp_a), len(comp_b))
            if offs:
                # cluster differing offsets into regions (gap > 256 bytes)
                regions = 1
                for _a, _b in zip(offs, offs[1:]):
                    if _b - _a > 256:
                        regions += 1
                density = len(offs) / float(span2) if span2 else 0.0
                lines.append(
                    "divergence shape: %d regions, density %.4f — %s" % (
                        regions, density,
                        "sparse (small plaintext change, compression-amplified)"
                        if density < 0.01 else
                        "dense (key-material avalanche: a key/seed input differs)"))
        except Exception as _diag_exc:
            lines.append("divergence-shape diagnosis unavailable: %s" % (_diag_exc,))
        # Layer descent: offsets inside a sealed blob name nothing; the
        # first differing LINE of each nested source names the emitted
        # element that leaked (a literal, a snippet, a stale value).
        try:
            lines.append("layer-descending diff (outer -> inner -> payload):")
            lines.extend(_deep_diff_layers(first, second))
        except Exception as _dd_exc:
            lines.append("layer-descending diff unavailable: %s" % (_dd_exc,))
        raise AssertionError("\n".join(lines))
    artifact = _packed_artifact(src_dir)
    for _ in range(2):
        run = _run(artifact)
        assert run.returncode == 0, run.stderr[-3000:]
        assert "SECTION-CLI-OK" in run.stdout, run.stdout[-2000:]


def test_unseeded_build_entropy_still_varies(monkeypatch):
    """The reproducibility authority must not make ordinary builds weak."""
    from obfuscator.build_entropy import build_bytes

    monkeypatch.delenv("NX_BUILD_SEED", raising=False)
    assert build_bytes("test.unseeded-live-entropy", 32) != \
        build_bytes("test.unseeded-live-entropy", 32)


