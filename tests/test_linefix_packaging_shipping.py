"""LA-237: recursive packaging must ship the packed artefact, not the
pre-packaging file.

Pre-fix, the packaging loop consumed the staging variants pre-move but
generated_files_map was never updated, so the move step shipped the
UNWRAPPED artefact while the fully functional _Packed.py onion — a copy
of the payload with every key in it — leaked beside the source.  For
sectioned builds it was worse: packaging ran before the hybrid loader
even existed.  The packed bytes were also never behaviour-verified.

The fix moves packaging after finalization: it consumes the shipped
files in dist_dir (stamped hybrid loader or moved variant),
behaviour-verifies the packed bytes, and atomically replaces the
artefact, failing the build if packaging or verification fails.
"""
import pytest


@pytest.fixture(scope="module")
def pipeline_src():
    return open("obfuscator/core/pipeline.py").read()


def test_no_pre_move_packaging_of_staging_files(pipeline_src):
    assert 'packed_path = t.replace(".py", "_Packed.py")' not in pipeline_src, \
        "the pre-move packaging loop must be gone"


def test_packaging_consumes_dist_artefacts(pipeline_src):
    assert '_pk_final = os.path.join(dist_dir, _pk_name)' in pipeline_src
    assert 'recursive_package(_pk_final, _pk_tmp' in pipeline_src


def test_packaging_after_hybrid_write_before_manifest(pipeline_src):
    hybrid = pipeline_src.find('_hl_write_ok = True')
    packing = pipeline_src.find('recursive_package(_pk_final')
    manifest = pipeline_src.find('write_manifest')
    assert hybrid != -1 and packing != -1 and manifest != -1
    assert hybrid < packing, \
        "packaging must run after the hybrid-loader write so it consumes final bytes"
    assert packing < manifest, \
        "the signed manifest must cover the packed bytes, not pre-packaging ones"


def test_packed_bytes_verified_before_shipping(pipeline_src):
    i = pipeline_src.find('recursive_package(_pk_final')
    # The pinned property is ORDERING inside the packaging block, not byte
    # distance: verification gates the atomic swap, the swap precedes the
    # manifest. The block grew (verification error handling), so scanning
    # a fixed 1800-char window false-failed while production was correct.
    end = pipeline_src.find('Artifacts moved to', i)
    assert end != -1
    region = pipeline_src[i:end]
    assert 'test_command' in region, "packed bytes must be behaviour-verified"
    assert 'os.replace(_pk_tmp, _pk_final)' in region, \
        "the swap must be atomic so no unpacked intermediate survives"
    assert region.find('test_command') < region.find('os.replace(_pk_tmp, _pk_final)'), \
        "verification must gate the swap: unverified bytes never ship"


def test_packaging_failure_fails_build(pipeline_src):
    i = pipeline_src.find('recursive_package(_pk_final')
    region = pipeline_src[i:i + 1800]
    assert 'raise SystemExit' in region, \
        "packaging or verification failure must not silently ship the unwrapped artefact"


def test_generated_files_map_not_stale_readme(pipeline_src):
    # The specific defect: map never updated meant move ships pre-packaging.
    # Now the move step is irrelevant to packaging (dist-file consumption),
    # but the map must not be half-updated either.
    import re
    assert not re.search(r'generated_files_map\[suffix\]\s*=\s*packed_path',
                         pipeline_src), \
        "packaging no longer flows through generated_files_map at all"
