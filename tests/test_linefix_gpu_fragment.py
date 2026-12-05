"""LA-604/LA-605: GPU fragment processing accounts for every input byte.

LA-604: lanes capped at MAX_THREADS=64 (512 bytes per pass) left later
words of longer inputs untransformed.  LA-605: transfer_to_gpu truncated
at the 64KiB buffer while the original length was requested back.  Now:
multi-pass chunked processing bounded by both constraints.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_output_length_matches_input_all_sizes():
    from scripts.gpu.gpu_execution import gpu_process_fragment
    for size in (1, 32, 512, 513, 2048, 65536, 70000):
        data = (bytes(range(256)) * (size // 256 + 1))[:size]
        out = gpu_process_fragment(data, "xor")
        assert len(out) == len(data), \
            f"size {size}: output {len(out)} != input -- truncation survives"


def test_transformation_applied_beyond_first_pass():
    from scripts.gpu.gpu_execution import gpu_process_fragment
    data = bytes(range(256)) * 4  # 1024 bytes -- two passes minimum
    out = gpu_process_fragment(data, "xor")
    assert out[512:] != data[512:], \
        "bytes past the first 512 must be transformed, not copied raw"


def test_empty_input_safe():
    from scripts.gpu.gpu_execution import gpu_process_fragment
    assert gpu_process_fragment(b"", "xor") == b""


def test_small_input_unchanged_semantics():
    """Positive control: single-pass inputs still transform correctly."""
    from scripts.gpu.gpu_execution import gpu_process_fragment
    data = b"0123456789abcdef"
    out = gpu_process_fragment(data, "xor")
    assert len(out) == len(data)
    assert out != data
