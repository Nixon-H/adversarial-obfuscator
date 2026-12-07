import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

class TestEntropyFlatten:

    def _make_test_elf_binary(self, text_data: bytes = None) -> bytes:
        import struct
        from encrypt.elf import EHDR_FMT_64, SHDR_FMT_64

        if text_data is None:
            text_data = b'\x90' * 256 + b'\x55\x48\x89\xe5\x31\xc0\x5d\xc3' * 16

        e_ident = b'\x7fELF' + bytes([2, 1, 1, 0]) + b'\x00' * 8
        ehdr = struct.pack(EHDR_FMT_64,
            e_ident, 2, 0x3e, 1, 0x400000,
            0, 64, 0, 64, 0, 0,
            struct.calcsize(SHDR_FMT_64), 3, 2)

        shstrtab = b'\x00.text\x00.shstrtab\x00'
        shdr_size = struct.calcsize(SHDR_FMT_64)
        text_offset = 64 + 3 * shdr_size
        shstrtab_offset = text_offset + len(text_data)

        shdr_null = struct.pack(SHDR_FMT_64, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
        shdr_text = struct.pack(SHDR_FMT_64,
            1, 1, 6, 0x400000, text_offset, len(text_data), 0, 0, 16, 0)
        shdr_shstrtab = struct.pack(SHDR_FMT_64,
            7, 1, 0, 0, shstrtab_offset, len(shstrtab), 0, 0, 1, 0)

        data = bytearray()
        data.extend(ehdr)
        data.extend(shdr_null + shdr_text + shdr_shstrtab)
        if len(data) < text_offset:
            data.extend(b'\x00' * (text_offset - len(data)))
        data.extend(text_data)
        data.extend(shstrtab)
        return bytes(data)

    def test_shannon_entropy_random(self):
        from scripts.entropy_flatten import EntropyAnalyzer
        import os
        data = os.urandom(4096)
        entropy = EntropyAnalyzer.compute_shannon_entropy(data)
        assert 7.9 < entropy < 8.1, f"Expected ~8.0, got {entropy}"

    def test_shannon_entropy_zero(self):
        from scripts.entropy_flatten import EntropyAnalyzer
        data = b'\x00' * 4096
        entropy = EntropyAnalyzer.compute_shannon_entropy(data)
        assert entropy == 0.0, f"Expected 0.0, got {entropy}"

    def test_page_entropy_map_structure(self, tmp_path):
        from scripts.entropy_flatten import EntropyAnalyzer
        binpath = tmp_path / "test.elf"
        binpath.write_bytes(self._make_test_elf_binary())
        analyzer = EntropyAnalyzer()
        page_map = analyzer.page_entropy_map(str(binpath))
        assert isinstance(page_map, dict)
        for off, ent in page_map.items():
            assert off % 4096 == 0
            assert 0.0 <= ent <= 8.0

    def test_anomalous_page_detection(self, tmp_path):
        from scripts.entropy_flatten import EntropyAnalyzer
        high_ent = b'\x00' * 2048 + os.urandom(2048)
        text_data = b'\x90' * 4096 * 4 + high_ent + b'\x00' * 1024
        binpath = tmp_path / "test_anom.elf"
        binpath.write_bytes(self._make_test_elf_binary(text_data))
        analyzer = EntropyAnalyzer()
        anomalous = analyzer.find_anomalous_pages(str(binpath), threshold=0.5)
        assert isinstance(anomalous, list)

    def test_chaff_block_entropy_honest_coherent_contract(self):
        """LA-464/LA-1311: chaff is coherent NOP-equivalent instructions --
        arbitrary entropy targets are structurally unreachable, and the
        pre-LA-464 expectation (~target) dated from when chaff was random
        incoherent bytes in executable text. Measured honest behaviour:
        pure-NOP padding entropy is 0, low targets are tracked
        approximately (target 2.0 -> 0.92), and the composition plateaus
        at its structural ceiling (~2.46) for targets >= 4. Pin THAT
        contract: strictly above pure-NOP dilution, target-responsive at
        the low end, ceiling-bounded and never random-incoherent.
        """
        from scripts.entropy_flatten import EntropyAnalyzer, EntropyFlattener
        # strictly more entropic than pure-NOP padding at every target
        pure_nop = EntropyAnalyzer.compute_shannon_entropy(bytes([0x90]) * 1024)
        high = EntropyAnalyzer.compute_shannon_entropy(
            EntropyFlattener(6.0).generate_chaff_block(1024))
        assert high > pure_nop + 1.0, (
            "chaff is not meaningfully more entropic than pure-NOP "
            "padding: %.3f vs %.3f" % (high, pure_nop))
        # target-responsive at the low end: a smaller target must yield
        # strictly less entropic chaff than a larger one
        low = EntropyAnalyzer.compute_shannon_entropy(
            EntropyFlattener(2.0).generate_chaff_block(1024))
        assert low < high, (
            "chaff composition ignores its entropy target: "
            "target 2.0 -> %.3f vs target 6.0 -> %.3f" % (low, high))
        # the coherent ceiling is structural: raising the target past the
        # plateau must not fabricate entropy
        higher = EntropyAnalyzer.compute_shannon_entropy(
            EntropyFlattener(7.5).generate_chaff_block(1024))
        assert abs(higher - high) < 0.01, (
            "chaff entropy should plateau at the coherent-composition "
            "ceiling, got %.3f at target 6.0 vs %.3f at target 7.5"
            % (high, higher))

    def test_low_entropy_stub(self):
        from scripts.entropy_flatten import EntropyAnalyzer, generate_low_entropy_stub
        stub = generate_low_entropy_stub(256, seed=42)
        assert len(stub) == 256
        entropy = EntropyAnalyzer.compute_shannon_entropy(stub)
        assert entropy < 4.0, f"Expected low entropy, got {entropy}"

    def test_flatten_binary_no_crash(self, tmp_path):
        from scripts.entropy_flatten import EntropyAnalyzer, EntropyFlattener
        text_data = b'\x90' * 4096 + os.urandom(4096)
        binpath = tmp_path / "input.elf"
        outpath = tmp_path / "output.elf"
        binpath.write_bytes(self._make_test_elf_binary(text_data))
        target = EntropyAnalyzer().target_entropy(str(binpath))
        flattener = EntropyFlattener(target)
        flattener.flatten_binary(str(binpath), str(outpath), {
            "tolerance": 0.3, "chaff_per_page": 64,
        })
        assert outpath.exists()
        assert outpath.stat().st_size > 0

    def test_flattened_binary_more_uniform(self, tmp_path):
        from scripts.entropy_flatten import EntropyAnalyzer, EntropyFlattener
        import os
        mixed_data = os.urandom(4096) + b'\x90' * 4096 + os.urandom(4096)
        text_data = mixed_data + b'\x00' * (4096 - (len(mixed_data) % 4096))
        binpath = tmp_path / "pre.elf"
        outpath = tmp_path / "post.elf"
        binpath.write_bytes(self._make_test_elf_binary(text_data))
        target = EntropyAnalyzer().target_entropy(str(binpath))
        flattener = EntropyFlattener(target)
        flattener.flatten_binary(str(binpath), str(outpath), {
            "tolerance": 0.3, "chaff_per_page": 64,
        })

        orig_map = EntropyAnalyzer().page_entropy_map(str(binpath))
        flat_map = EntropyAnalyzer().page_entropy_map(str(outpath))

        def entropy_spread(emap):
            vals = list(emap.values())
            return max(vals) - min(vals) if vals else 0.0

        # LA-1311: the old bound tolerated the transform making pages LESS
        # uniform by nearly a full bit, which is the opposite of the
        # flattening property. Measured real behaviour across repeated
        # trials: spread strictly DECREASES by ~0.33 bits on this fixture
        # (7.35 -> 7.02). The honest contract is strict improvement.
        assert entropy_spread(flat_map) < entropy_spread(orig_map), (
            "flattening did not make page entropy MORE uniform: spread "
            "%.3f before vs %.3f after"
            % (entropy_spread(orig_map), entropy_spread(flat_map)))
