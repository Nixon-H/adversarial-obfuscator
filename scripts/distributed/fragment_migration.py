import hashlib
import hmac
import os
import struct
from dataclasses import dataclass
from enum import IntEnum
from typing import Dict, List, Optional, Tuple


def _ctx():
    """The multiprocessing context this module spawns workers with.

    "spawn", not the platform default: forking a multi-threaded
    process is deprecated (Python 3.12+ warns) and may deadlock in the
    child, and Python 3.14 changes the default on Linux.
    """
    from .process_ctx import process_context
    return process_context()


class Platform(IntEnum):
    X86 = 0
    ARM = 1
    WASM = 2


@dataclass
class PlatformVariant:
    platform: Platform
    code: bytes
    entry_point: int
    checksum: bytes


@dataclass
class MigratingFragment:
    fragment_id: int
    variants: List[PlatformVariant]
    current_platform: Platform
    state: Optional[bytes] = None
    migration_count: int = 0

    # Length-word sentinel distinguishing state=None from state=b"".
    # LA-416: both used to serialize as length zero, so an empty state
    # round-tripped into None -- the migration format could not represent
    # a real, present, empty state.
    _NONE_STATE = 0xFFFFFFFF

    def serialize_state(self) -> bytes:
        buf = struct.pack(">II", self.fragment_id, self.migration_count)
        buf += struct.pack(">I", int(self.current_platform))
        if self.state is not None:
            buf += struct.pack(">I", len(self.state)) + self.state
        else:
            buf += struct.pack(">I", self._NONE_STATE)
        return buf

    @classmethod
    def deserialize_state(cls, data: bytes, fragment_id: int) -> "MigratingFragment":
        # LA-416: strict validation before any slicing -- short input
        # used to escape as a bare struct.error, and a length word larger
        # than the remaining bytes was silently short-sliced.
        header = 8 + 4 + 4
        if len(data) < header:
            raise ValueError(
                f"truncated fragment state header: need {header} bytes, got {len(data)}")
        offset = 0
        fid, mcount = struct.unpack(">II", data[offset:offset+8])
        offset += 8
        plat = Platform(struct.unpack(">I", data[offset:offset+4])[0])
        offset += 4
        slen = struct.unpack(">I", data[offset:offset+4])[0]
        offset += 4
        if slen == cls._NONE_STATE:
            state = None
            end = offset
        else:
            state = data[offset:offset+slen]
            end = offset + slen
        # LA-415: strict parsing.  Trailing bytes after the declared state
        # used to be silently ignored, so an attacker could append mutated
        # extension plaintext inside parser slack.  The blob must end
        # exactly at the declared state.
        if slen != cls._NONE_STATE and len(data) < offset + slen:
            raise ValueError(
                f"truncated state bytes: declared length {slen}, only "
                f"{len(data) - offset} bytes remain")
        if end != len(data):
            raise ValueError(
                f"trailing or truncated state bytes: declared end {end}, blob length {len(data)}")
        return cls(fid, [], plat, state, mcount)


class FragmentMigrator:
    def __init__(self, migration_secret: Optional[bytes] = None, mode: str = "simulation"):
        self.migration_secret = migration_secret or os.urandom(32)
        self.mode = mode

    def _derive_platform_key(self, fragment_id: int, from_platform: Platform, to_platform: Platform) -> bytes:
        data = (self.migration_secret + struct.pack(">III", fragment_id, int(from_platform), int(to_platform)))
        return hashlib.sha256(data).digest()

    def create_fragment(self, fragment_id: int, variants: Dict[Platform, bytes]) -> MigratingFragment:
        # LA-417: an empty variants mapping used to crash with a bare
        # IndexError at list(variants.keys())[0].  A fragment with no
        # platform variant is meaningless -- say so.
        if not variants:
            raise ValueError(
                "create_fragment requires at least one platform variant")
        platform_variants = []
        for platform, code in variants.items():
            checksum = hashlib.sha256(code).digest()
            pv = PlatformVariant(
                platform=platform,
                code=code,
                entry_point=0,
                checksum=checksum,
            )
            platform_variants.append(pv)
        return MigratingFragment(
            fragment_id=fragment_id,
            variants=platform_variants,
            current_platform=list(variants.keys())[0],
        )

    def serialize_state_for_migration(self, fragment: MigratingFragment, target_platform: Platform) -> Tuple[bytes, bytes]:
        state_data = fragment.serialize_state()
        from_plat = fragment.current_platform
        to_plat = target_platform
        key = self._derive_platform_key(fragment.fragment_id, from_plat, to_plat)
        blob, mac = _seal_state(key, state_data, int(from_plat), int(to_plat))
        return blob, mac

    def migrate(self, fragment: MigratingFragment, target_platform: Platform, encrypted_state: bytes, mac: bytes) -> Optional[MigratingFragment]:
        key = self._derive_platform_key(fragment.fragment_id, fragment.current_platform, target_platform)
        decrypted = _open_state(
            key, encrypted_state, mac,
            int(fragment.current_platform), int(target_platform))
        if decrypted is None:
            return None

        try:
            restored = MigratingFragment.deserialize_state(decrypted, fragment.fragment_id)
        except Exception:
            return None

        restored.variants = fragment.variants
        restored.current_platform = target_platform
        restored.migration_count += 1

        target_variant = None
        for v in restored.variants:
            if v.platform == target_platform:
                target_variant = v
                break

        if target_variant is None:
            return None

        expected_checksum = hashlib.sha256(target_variant.code).digest()
        if expected_checksum != target_variant.checksum:
            return None

        return restored

    def atomic_migrate(self, fragment: MigratingFragment, target_platform: Platform) -> Optional[MigratingFragment]:
        if self.mode == "multiprocess":
            return self._migrate_multiprocess(fragment, target_platform)
        encrypted_state, mac = self.serialize_state_for_migration(fragment, target_platform)
        result = self.migrate(fragment, target_platform, encrypted_state, mac)

        # LA-418: a failure used to return a truthy rollback COPY of the
        # input fragment -- indistinguishable from a successful migration
        # to callers that treat a returned fragment as success, even
        # though the copy carried no information the caller did not
        # already hold (atomicity never required it: the input fragment
        # object is never mutated).  Failure is None; use rollback()
        # explicitly when a reified original is wanted.
        return result

    def _migrate_multiprocess(self, fragment: MigratingFragment, target_platform: Platform) -> Optional[MigratingFragment]:
        # Delegate to the corrected platform-aware path. The previous
        # implementation ran the obsolete _src_migrate/_dst_migrate
        # workers, whose key/MAC derivation hardcoded the source
        # platform to 0 (X86): every migration originating on ARM or
        # WASM failed verification, and no target-variant validation
        # happened before reporting success.
        return self.migrate_multiprocess(fragment, target_platform)

    def _target_variant_valid(self, fragment: MigratingFragment, target_platform: Platform) -> bool:
        """Target variant must exist and match its recorded checksum.

        Mirrors the validation in :meth:`migrate`; without it the
        multiprocess path reported success for migrations onto missing
        or corrupted variants.
        """
        target_variant = None
        for v in fragment.variants:
            if v.platform == target_platform:
                target_variant = v
                break
        if target_variant is None:
            return False
        return hashlib.sha256(target_variant.code).digest() == target_variant.checksum

    def migrate_multiprocess(self, fragment: MigratingFragment, target_platform: Platform) -> Optional[MigratingFragment]:
        if not self._target_variant_valid(fragment, target_platform):
            return None  # LA-418: distinguishable failure
        encrypted_state, mac = self.serialize_state_for_migration(fragment, target_platform)

        req_queue = _ctx().Queue()
        resp_queue = _ctx().Queue()

        from_plat = int(fragment.current_platform)
        to_plat = int(target_platform)
        secret = self.migration_secret
        fid = fragment.fragment_id

        src = _ctx().Process(target=_platform_src_migrate, args=(fid, from_plat, to_plat, encrypted_state, mac, secret, req_queue))
        dst = _ctx().Process(target=_platform_dst_migrate, args=(fid, to_plat, secret, req_queue, resp_queue))
        src.start()
        dst.start()

        result = None
        try:
            result = resp_queue.get(timeout=10)
        except Exception:
            # Queue timeout/error is a migration failure, not an
            # exception the caller must catch: fall through to rollback.
            result = None

        src.join(timeout=2)
        dst.join(timeout=2)
        for proc in (src, dst):
            if proc.is_alive():
                # Workers are blocked on queue primitives; terminate so
                # a failed migration cannot leak processes.
                try:
                    proc.terminate()
                except Exception:
                    pass
                proc.join(timeout=2)
        if isinstance(result, dict) and result.get("success", False):
            restored = result.get("restored")
            if restored is not None:
                restored.variants = fragment.variants
                restored.current_platform = target_platform
                restored.migration_count = fragment.migration_count + 1
                return restored

        # LA-418: failure is None here too -- see atomic_migrate.
        return None

    def rollback(self, original: MigratingFragment) -> MigratingFragment:
        return MigratingFragment(
            fragment_id=original.fragment_id,
            variants=original.variants,
            current_platform=original.current_platform,
            state=original.state,
            migration_count=original.migration_count,
        )


def _seal_state(key: bytes, state_data: bytes, from_plat: int, to_plat: int):
    """Seal fragment state for migration: nonce + counter-expanded XOR
    stream, HMAC over the wire blob and platform binding.  Single source
    of truth shared by the in-process path and the subprocess workers --
    the duplication of this logic across process boundaries is exactly
    how the multiprocess path drifted to the broken pre-fix crypto."""
    nonce = os.urandom(16)
    stream = bytearray()
    counter = 0
    while len(stream) < len(state_data):
        stream.extend(hashlib.sha256(
            key + nonce + struct.pack(">I", counter)).digest())
        counter += 1
    ciphertext = bytes(a ^ b for a, b in zip(state_data, stream))
    blob = nonce + ciphertext
    mac = hmac.new(
        key, blob + struct.pack(">II", from_plat, to_plat),
        hashlib.sha256).digest()
    return blob, mac


def _open_state(key: bytes, blob: bytes, mac: bytes, from_plat: int, to_plat: int):
    """Verify and open a sealed migration blob.  Returns the plaintext or
    None on any authentication/format failure."""
    expected_mac = hmac.new(
        key, blob + struct.pack(">II", from_plat, to_plat),
        hashlib.sha256).digest()
    if not hmac.compare_digest(mac, expected_mac):
        return None
    if len(blob) < 16:
        return None
    nonce, ciphertext = blob[:16], blob[16:]
    stream = bytearray()
    counter = 0
    while len(stream) < len(ciphertext):
        stream.extend(hashlib.sha256(
            key + nonce + struct.pack(">I", counter)).digest())
        counter += 1
    return bytes(a ^ b for a, b in zip(ciphertext, stream))



def _platform_src_migrate(fragment_id: int, from_platform: int, to_platform: int,
                           encrypted_state: bytes, mac: bytes,
                           migration_secret: bytes, out_queue):
    """Source side of the multi-process migration.

    The state is already sealed by
    :meth:`FragmentMigrator.serialize_state_for_migration`; this worker
    only carries the sealed blob, its MAC and the source platform to the
    destination process.
    """
    out_queue.put((encrypted_state, mac, int(from_platform)))


def _platform_dst_migrate(fragment_id: int, to_platform: int,
                          migration_secret: bytes, in_queue, out_queue):
    """Destination side: verify the sealed state and report the result.

    The MAC is recomputed with the same derivation as
    :meth:`FragmentMigrator.serialize_state_for_migration`, so a tampered
    or mis-routed blob fails closed.  On success the restored fragment
    is returned; the caller attaches the variants it already holds.
    """
    import hashlib
    import struct
    try:
        msg = in_queue.get(timeout=10)
    except Exception:
        msg = None
    if msg is None:
        out_queue.put({"success": False, "restored": None})
        return
    try:
        encrypted_state, mac, from_platform = msg
        key = hashlib.sha256(
            migration_secret
            + struct.pack(">III", fragment_id, int(from_platform), int(to_platform))
        ).digest()
        # LA-414/415: share the single seal/open implementation with the
        # in-process path -- this worker used to re-implement the broken
        # pre-fix crypto (prefix MAC, repeated-digest stream, no nonce),
        # so every post-fix sealed blob failed verification here and
        # multiprocess migration silently rolled back.
        decrypted = _open_state(
            key, encrypted_state, mac, int(from_platform), int(to_platform))
        if decrypted is None:
            out_queue.put({"success": False, "restored": None})
            return
        restored = MigratingFragment.deserialize_state(decrypted, fragment_id)
    except Exception:
        out_queue.put({"success": False, "restored": None})
        return
    out_queue.put({"success": True, "restored": restored})
