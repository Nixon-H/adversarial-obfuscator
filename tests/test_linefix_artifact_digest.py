"""LA-238: the licence artifact digest must bind the chunked payload.

Pre-fix, both build and runtime derived the "artifact digest" only from
lines containing ``FALLBACK_BLOB = `` or ``_NX_SECTION_PACK = ``. In the
generic packed representation the payload is split across
``{PART_PREFIX}<i> = "<chunk>"`` lines, so the selected digest lines were
empty: build and runtime agreed on ``sha256(b"")`` and the issuer-signed
digest passed while binding none of the actual payload chunks. An
attacker could replace every chunk and verification still passed.

The fix extends both scans with the exact per-build random PART_PREFIX
(chunk lines always start at column 0 with it; no licence-material line
can share the random prefix, so circularity is not reintroduced). The
scans must stay byte-for-byte symmetric.
"""
import hashlib
from pathlib import Path as _Pth
_REPO_ROOT = _Pth(__file__).resolve().parents[1]

PIPELINE = None
SOURCES = None

EMPTY_DIGEST = hashlib.sha256(b"").hexdigest()


def _pipeline():
    global PIPELINE
    if PIPELINE is None:
        with open(str(_REPO_ROOT) + '/obfuscator/core/pipeline.py') as fh:
            PIPELINE = fh.read()
    return PIPELINE


def _sources():
    global SOURCES
    if SOURCES is None:
        with open(str(_REPO_ROOT) + '/obfuscator/core/sources.py') as fh:
            SOURCES = fh.read()
    return SOURCES


def test_both_scans_cover_chunk_lines():
    for name, text in (('pipeline', _pipeline()), ('sources', _sources())):
        i = text.find('if b"FALLBACK_BLOB = " in l or b"_NX_SECTION_PACK = " in l')
        assert i != -1, '%s scan not found' % name
        seg = text[i:i + 260]
        assert 'startswith' in seg, \
            '%s scan does not cover PART_PREFIX chunk lines' % name


def test_runtime_template_threads_part_prefix():
    assert '_nx_pp = "{PART_PREFIX}".encode()' in _sources(), \
        'runtime scan does not bind the build-time prefix'


def test_scans_are_symmetric():
    """Build and runtime must select lines by the same rule, else every
    legitimately signed artifact fails verification."""
    def rule(text, anchor):
        i = text.find(anchor)
        assert i != -1
        seg = text[i:i + 260]
        return 'FALLBACK_BLOB' in seg, '_NX_SECTION_PACK' in seg, 'startswith' in seg
    build = rule(_pipeline(), 'if b"FALLBACK_BLOB = " in l')
    runtime = rule(_sources(), 'if b"FALLBACK_BLOB = " in l')
    assert build == runtime == (True, True, True)


def test_digest_binds_chunks_and_detects_tampering():
    """Behavioral: the post-fix selection rule must produce a non-empty
    digest covering the chunks, exclude licence-material lines, and flip
    when any chunk byte changes."""
    import sys
    sys.path.insert(0, str(_REPO_ROOT))
    from obfuscator.core.sources import VARS
    prefix = VARS['PART_PREFIX'].encode()
    chunks = ['%s%d = "%s"\n' % (prefix.decode(), i, 'A' * 900 + '==')
              for i in range(4)]
    artifact = ('import sys\n' + ''.join(chunks)
                + '_tokpin_77aa = "ff00ee11"\n' + 'main()\n').encode()

    def scan(content):
        lines = [
            l for l in content.splitlines(keepends=True)
            if b"FALLBACK_BLOB = " in l or b"_NX_SECTION_PACK = " in l
            or (prefix and l.startswith(prefix))]
        return hashlib.sha256(b"".join(lines)).hexdigest(), b"".join(lines)

    digest, covered = scan(artifact)
    assert digest != EMPTY_DIGEST, 'digest binds nothing'
    assert b'_tokpin_77aa' not in covered, 'licence material covered — circular'
    tampered = artifact.replace(b'A' * 900, b'B' * 900, 1)
    assert scan(tampered)[0] != digest, 'chunk tampering invisible'

    # and the pre-fix rule really did bind nothing on this shape
    old = [l for l in artifact.splitlines(keepends=True)
           if b"FALLBACK_BLOB = " in l or b"_NX_SECTION_PACK = " in l]
    assert hashlib.sha256(b"".join(old)).hexdigest() == EMPTY_DIGEST
