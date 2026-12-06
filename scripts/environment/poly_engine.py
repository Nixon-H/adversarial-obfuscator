"""Item 58: Environmental poly-engine.

Detects execution environment characteristics (OS, Python version, installed
modules, CPU features) and generates environment-specific code variants that
adapt to the detected platform.

TWIN: scripts/poly/poly_engine.py (PolyEngine) — that module emits
polymorphic decryptors bound to the environment; this module fingerprints
the platform to pick code variants. Different output; do not merge.
"""

import hashlib
import os
import platform
import sys
from typing import Any, Dict, List, Optional, Tuple


class EnvironmentalPolyEngine:
    """Detects environment characteristics and generates code variants
    adapted to the specific platform and runtime."""

    def __init__(self, seed: Optional[int] = None):
        self.seed = seed or int.from_bytes(os.urandom(4), "big")
        self._env_fingerprint: Optional[str] = None
        self._variants: Dict[str, str] = {}

    def detect_os(self) -> str:
        return platform.system().lower()

    def detect_python_version(self) -> str:
        return f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"

    def detect_architecture(self) -> str:
        return platform.machine().lower()

    def detect_hardware_features(self) -> List[str]:
        """CPU features verified from the processor's own flag reporting.

        LA-468: every x86-64 machine used to be reported as having aes_ni
        and ARM machines as NEON/CRC-capable from the machine NAME alone --
        downstream adaptation could select instructions the processor does
        not support.  Features are now claimed only when the CPU reports
        them (/proc/cpuinfo), with the single exception of architecturally
        mandatory baseline features (SSE2 is part of the x86-64 ABI;
        NEON is mandatory in AArch64).  Machines without readable cpuinfo
        report only mandatory baselines.
        """
        features = []
        machine = platform.machine().lower()
        cpuinfo_flags = set()
        try:
            with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as f:
                for line in f:
                    if line.lower().startswith(("flags", "features")):
                        cpuinfo_flags.update(line.split(":", 1)[1].split())
                        break
        except OSError:
            pass

        if machine in ("amd64", "x86_64"):
            features.append("sse2")  # architecturally mandatory in the x86-64 ABI
            for flag, name in (("aes", "aes_ni"), ("avx", "avx"), ("avx2", "avx2"),
                               ("sse4_1", "sse4_1"), ("sse4_2", "sse4_2"),
                               ("sha_ni", "sha_ni"), ("bmi2", "bmi2")):
                if flag in cpuinfo_flags:
                    features.append(name)
        elif machine.startswith("aarch"):
            features.append("neon")  # mandatory in AArch64
            if "crc32" in cpuinfo_flags:
                features.append("crc32")
        elif machine.startswith("arm"):
            if "neon" in cpuinfo_flags:
                features.append("neon")
        return features

    def detect_installed_modules(self) -> Dict[str, str]:
        modules = {}
        for name in ("cryptography", "numpy", "z3", "requests",
                      "llvmlite", "Cython", "psutil", "capstone"):
            try:
                mod = __import__(name)
                ver = getattr(mod, "__version__", "")
                modules[name] = ver
            except ImportError:
                modules[name] = ""
        return modules

    def get_environment_fingerprint(self) -> str:
        if self._env_fingerprint is not None:
            return self._env_fingerprint
        # LA-467: str(self.seed) used to be mixed in, so two engines in the
        # SAME unchanged environment fingerprinted differently whenever the
        # seed came from os.urandom -- the fingerprint measured object
        # instantiation randomness, not environment.  The fingerprint is
        # now purely a function of environment characteristics.
        parts = [
            self.detect_os(),
            self.detect_python_version(),
            self.detect_architecture(),
        ]
        parts.extend(sorted(self.detect_hardware_features()))
        raw = "|".join(parts)
        self._env_fingerprint = hashlib.sha256(raw.encode()).hexdigest()[:16]
        return self._env_fingerprint

    def get_environment_profile(self) -> Dict[str, Any]:
        return {
            "os": self.detect_os(),
            "python": self.detect_python_version(),
            "arch": self.detect_architecture(),
            "hardware_features": self.detect_hardware_features(),
            "installed_modules": self.detect_installed_modules(),
            "fingerprint": self.get_environment_fingerprint(),
            "platform_details": platform.platform(),
            "node": platform.node(),
            "processor": platform.processor(),
        }

    @staticmethod
    def _os_mba_parameters(os_name: str) -> Tuple[int, int, int]:
        """Return (multiplier, addend, xor mask) for the OS transform.

        Every multiplier is deliberately odd, making it invertible modulo
        2**32; that is what permits a real paired decoder instead of the
        former one-way adaptation theater.
        """
        if os_name == "linux":
            return 7, 11, 0xA5A5A5A5
        if os_name == "windows":
            return 3, 5, 0x5A5A5A5A
        if os_name == "darwin":
            return 13, 17, 0x3C3C3C3C
        return 5, 3, 0xF0F0F0F0

    def _os_specific_mba(self, value: int, os_name: str) -> int:
        multiplier, addend, xor_mask = self._os_mba_parameters(os_name)
        return ((value * multiplier + addend) & 0xFFFFFFFF) ^ xor_mask

    def generate_poly_variant(self, name: str, code: str) -> str:
        """Generate an environment-adapted variant of the given code."""
        profile = self.get_environment_profile()
        os_name = profile["os"]
        arch = profile["arch"]
        features = profile["hardware_features"]
        fingerprint = profile["fingerprint"]

        # LA-469: guards used to be embedded in a COMMENT line -- the
        # "environment-adapted variant" was the input code plus metadata
        # comments, with no executable adaptation at all.  The variant now
        # binds the build-time environment in real executable assignments
        # and re-detects the runtime environment, so downstream code can
        # consume genuine environment-binding state (and the embedded
        # constants genuinely differ across build environments).
        guard_assigns = "\n".join(
            f"__env_has_{feat} = True" for feat in features
        )
        variant = f"_env_build_fingerprint = {fingerprint!r}\n"
        variant += f"_env_build_os = {os_name!r}\n"
        variant += f"_env_build_arch = {arch!r}\n"
        if guard_assigns:
            variant += guard_assigns + "\n"
        variant += (
            "def _env_runtime_matches():\n"
            "    import platform as _p\n"
            f"    return (_p.system().lower() == {os_name!r}"
            f" and _p.machine().lower() == {arch!r})\n"
        )
        variant += "_env_runtime_match = _env_runtime_matches()\n"

        variant += code + "\n"
        self._variants[name] = variant
        return variant

    def adapt_value_to_environment(self, value: int) -> Tuple[int, Dict[str, Any]]:
        """Encode a uint32 with the environment transform.

        Returns ``(adapted, keying_metadata)``.  The metadata is sufficient
        for ``decode_environment_adapted_value`` in this or an independent
        decoder instance.  It is keying metadata for a reversible encoding,
        not secret key material: this transformation provides environment
        adaptation/obfuscation only, never encryption or authentication.
        """
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError("environment-adapted values must be integers")
        if not 0 <= value <= 0xFFFFFFFF:
            raise ValueError("environment adaptation is invertible only for uint32 inputs")

        profile = self.get_environment_profile()
        os_name = profile["os"]
        multiplier, addend, xor_mask = self._os_mba_parameters(os_name)
        adapted = self._os_specific_mba(value, os_name)
        # hash() of a str is randomized per process (PYTHONHASHSEED), so the
        # adaptation differed across runs even with the same seed and the
        # same environment -- useless for a reproducible encode/decode pair.
        # Derive the mixing value deterministically from the hex fingerprint.
        fp_mix = int(profile["fingerprint"], 16) & 0xFFFFFFFF
        adapted = (adapted ^ fp_mix) & 0xFFFFFFFF
        metadata = {
            "version": 1,
            "encoding": "environment-mba-xor-v1",
            "os": os_name,
            "fingerprint": profile["fingerprint"],
            "width_bits": 32,
            "input_domain": "uint32",
            "mba_multiplier": multiplier,
            "mba_addend": addend,
            "mba_xor_mask": xor_mask,
            "explanation": f"os={os_name} fingerprint={profile['fingerprint']}",
            "security_boundary": "reversible environment adaptation; not encryption or authentication",
        }
        return adapted, metadata

    @staticmethod
    def decode_environment_adapted_value(adapted: int, metadata: Dict[str, Any]) -> int:
        """Invert ``adapt_value_to_environment`` using its structured metadata.

        The transform is a bijection over uint32, so every uint32 input has a
        decoding; wrong metadata therefore yields wrong bytes rather than an
        authentication error.  That limitation is intentional and explicit:
        this is a reversible environment encoding, not a cryptographic
        integrity mechanism.
        """
        if isinstance(adapted, bool) or not isinstance(adapted, int):
            raise TypeError("adapted value must be an integer")
        if not 0 <= adapted <= 0xFFFFFFFF:
            raise ValueError("adapted value must be a uint32")
        if not isinstance(metadata, dict):
            raise TypeError("adaptation metadata must be a dictionary")
        if metadata.get("version") != 1 or metadata.get("encoding") != "environment-mba-xor-v1":
            raise ValueError("unsupported environment adaptation encoding")
        if metadata.get("width_bits") != 32 or metadata.get("input_domain") != "uint32":
            raise ValueError("unsupported environment adaptation width/domain")

        fingerprint = metadata.get("fingerprint")
        if (not isinstance(fingerprint, str) or len(fingerprint) != 16
                or not all(c in "0123456789abcdefABCDEF" for c in fingerprint)):
            raise ValueError("adaptation metadata has a malformed environment fingerprint")

        fields = {}
        for name in ("mba_multiplier", "mba_addend", "mba_xor_mask"):
            field = metadata.get(name)
            if isinstance(field, bool) or not isinstance(field, int) or not 0 <= field <= 0xFFFFFFFF:
                raise ValueError(f"adaptation metadata has malformed {name}")
            fields[name] = field
        multiplier = fields["mba_multiplier"]
        if multiplier % 2 == 0:
            raise ValueError("MBA multiplier must be odd to be invertible modulo 2**32")

        fp_mix = int(fingerprint, 16) & 0xFFFFFFFF
        os_mixed = adapted ^ fp_mix
        before_xor = os_mixed ^ fields["mba_xor_mask"]
        inverse_multiplier = pow(multiplier, -1, 1 << 32)
        return ((before_xor - fields["mba_addend"]) * inverse_multiplier) & 0xFFFFFFFF

    def get_variant(self, name: str) -> Optional[str]:
        return self._variants.get(name)

    def get_all_variants(self) -> Dict[str, str]:
        return dict(self._variants)
