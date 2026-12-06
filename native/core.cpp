// Nixon Core Engine - Cryptography Primitives & Python Compilation
// Flavors (see Makefile):
//   FULL (CORE_HAVE_PYTHON_H): WhiteboxCrypto + WhiteboxEnhanced + CompileToMarshal
//   WHITEBOX_ONLY:             WhiteboxCrypto + WhiteboxEnhanced + CompileToMarshal
//   COMPILE_ONLY:              WhiteboxCrypto + WhiteboxEnhanced + CompileToMarshal
// All flavors ship all three components; the names select defaults, not
// subsets. (History: WHITEBOX_ONLY once stubbed CompileToMarshal, which
// broke wb.so consumers — tests + hybrid loader probe it. Never again.)


#ifdef CORE_HAVE_PYTHON_H
#include <Python.h>
#if __has_include(<marshal.h>)
#include <marshal.h>
#endif
#endif

// Crash-forensics suppression (§9, audit 2026-11-19). Without this, a hard
// failure inside the native module raises an OS crash dialog / core-dump
// notice on Windows or a SIGABRT/SIGSEGV dialog on POSIX, handing the analyst
// a register state and a backtrace. The kill ladder wants exit 137 SILENTLY,
// so the suppression header is included once here and applied by the module
// init below. See the header for the exact per-platform calls.
#include "crash_suppress.h"

#include <cstdint>
#include <cstring>
#include <random>
#include <new>
#include <vector>
#include <algorithm>
#include <stdexcept>
#include <cstdio>
#include <ctime>
#include <limits>
#include <memory>
#include "whitebox_feistel.h"

// NOTE: no flavor `#if` in this file: WhiteboxCrypto, WhiteboxEnhanced
// and CompileToMarshal build identically in every Makefile flavor
// (FULL / WHITEBOX_ONLY / COMPILE_ONLY differ only in emitted intent,
// not compiled content — see header). This is deliberate: wb.so is
// probed for CompileToMarshal by tests and the hybrid loader.

// ================================================================
// WhiteboxCrypto — 8-round Feistel white-box cipher (production, 2026-09-20).
// 16-byte blocks, PKCS#7 padded. Tables derived via SHA-256 key expansion
// (see whitebox_feistel.{h,cpp}); raw key wiped after derivation so only
// lookup tables persist. Obfuscation-grade (table-inversion barrier),
// composed with AES-CTR + runtime decrypt — never the sole secrecy layer.

// PKCS#7 always appends 1..WB_BLOCK bytes. Zero is an unambiguous error
// sentinel because every valid ciphertext is at least one block long.
static bool wbc_checked_encrypted_size(size_t plain_len, size_t* encrypted_len) {
    if (!encrypted_len) return false;
    if (plain_len > std::numeric_limits<size_t>::max() - WB_BLOCK) {
        *encrypted_len = 0;
        return false;
    }
    *encrypted_len = ((plain_len / WB_BLOCK) + 1) * WB_BLOCK;
    return true;
}

class WhiteboxCrypto {
private:
    nixon_wb::WbTables _t;
    bool _init_ok;
public:
    WhiteboxCrypto(const uint8_t* key_bytes, size_t key_len) : _init_ok(false) {
        if (key_len != 16) throw std::invalid_argument("WhiteboxCrypto requires a 16-byte key (128-bit)");
        uint8_t key[16];
        for (size_t i = 0; i < 16; ++i) key[i] = key_bytes[i];
        // Line audit LA-063: drawing the table salt at random per instance
        // meant two objects built from the SAME key produced incompatible
        // ciphertexts — the exported API was not an interoperable keyed
        // cipher at all.  The salt is not a secret in the white-box threat
        // model (the attacker holds the binary and the tables either way),
        // so derive it deterministically from the key: every key still gets
        // its own tables, and same-key instances interoperate.
        uint8_t salt_input[16 + 8];
        for (size_t i = 0; i < 16; ++i) salt_input[i] = key[i];
        const char* domain = "wb-salt";
        for (size_t i = 0; i < 8; ++i) salt_input[16 + i] = (uint8_t)domain[i];
        uint8_t digest[32];
        nixon_wb::wb_sha256(salt_input, sizeof(salt_input), digest);
        uint64_t salt = 0;
        for (int i = 0; i < 8; ++i)
            salt |= (uint64_t)digest[i] << (8 * i);
        volatile uint8_t* vs = salt_input;
        for (size_t i = 0; i < sizeof(salt_input); ++i) vs[i] = 0;
        nixon_wb::wb_derive_tables(key, salt, _t);
        volatile uint8_t* vk = key;
        for (int i = 0; i < 16; ++i) vk[i] = 0;
        _init_ok = true;
    }
    ~WhiteboxCrypto() {
        volatile uint8_t* p = reinterpret_cast<volatile uint8_t*>(&_t);
        for (size_t i = 0; i < sizeof(_t); ++i) p[i] = 0;
    }

    std::vector<uint8_t> encrypt(const std::vector<uint8_t>& data) {
        size_t padded_len = 0;
        if (!wbc_checked_encrypted_size(data.size(), &padded_len))
            throw std::length_error("WhiteboxCrypto plaintext is too large");
        std::vector<uint8_t> result;
        result.reserve(padded_len);
        result.insert(result.end(), data.begin(), data.end());
        size_t pad = WB_BLOCK - (result.size() % WB_BLOCK);
        if (pad == 0) pad = WB_BLOCK;
        for (size_t i = 0; i < pad; ++i) result.push_back((uint8_t)pad);
        for (size_t off = 0; off < result.size(); off += WB_BLOCK)
            nixon_wb::wb_feistel_block(_t, result.data() + off, false);
        return result;
    }

    bool decrypt(const std::vector<uint8_t>& data, std::vector<uint8_t>& result) const {
        result.clear();
        if (data.empty() || (data.size() % WB_BLOCK) != 0) return false;
        result = data;
        for (size_t off = 0; off < result.size(); off += WB_BLOCK)
            nixon_wb::wb_feistel_block(_t, result.data() + off, true);
        uint8_t pad = result.back();
        if (pad == 0 || pad > WB_BLOCK || pad > result.size()) {
            result.clear();
            return false;
        }
        for (size_t i = 0; i < pad; ++i) {
            if (result[result.size() - 1 - i] != pad) {
                result.clear();
                return false;
            }
        }
        result.resize(result.size() - pad);
        return true;
    }
};

#ifdef __cplusplus
extern "C" {
#endif

// Additive status/out-parameter ABI. Status values are stable:
//   0 = success, -1 = invalid argument/ciphertext, -2 = size overflow,
//   -3 = internal/allocation failure. No C++ exception crosses this boundary.
// On every return, *out is NULL and *out_len is zero unless status is 0.
// A successful empty plaintext still returns a freeable one-byte sentinel with
// *out_len == 0, so success is never confused with the legacy NULL error result.
__attribute__((visibility("default"))) int WBC_encrypt_ex(
        WhiteboxCrypto* wbc, const uint8_t* data, size_t len,
        uint8_t** out, size_t* out_len) {
    if (out) *out = nullptr;
    if (out_len) *out_len = 0;
    if (!out || !out_len || !wbc || (!data && len)) return -1;

    size_t encrypted_len = 0;
    if (!wbc_checked_encrypted_size(len, &encrypted_len)) return -2;

    try {
        std::vector<uint8_t> v;
        if (len) v.assign(data, data + len);
        std::vector<uint8_t> res = wbc->encrypt(v);
        if (res.size() != encrypted_len) return -3;
        std::unique_ptr<uint8_t[]> buffer(new uint8_t[res.size()]);
        std::copy(res.begin(), res.end(), buffer.get());
        *out = buffer.release();
        *out_len = res.size();
        return 0;
    } catch (...) {
        return -3;
    }
}

__attribute__((visibility("default"))) int WBC_decrypt_ex(
        WhiteboxCrypto* wbc, const uint8_t* data, size_t len,
        uint8_t** out, size_t* out_len) {
    if (out) *out = nullptr;
    if (out_len) *out_len = 0;
    if (!out || !out_len || !wbc || !data || !len || (len % WB_BLOCK)) return -1;

    try {
        std::vector<uint8_t> v(data, data + len);
        std::vector<uint8_t> res;
        if (!wbc->decrypt(v, res)) return -1;
        std::unique_ptr<uint8_t[]> buffer(new uint8_t[res.empty() ? 1 : res.size()]);
        if (res.empty()) {
            buffer[0] = 0;
        } else {
            std::copy(res.begin(), res.end(), buffer.get());
        }
        *out = buffer.release();
        *out_len = res.size();
        return 0;
    } catch (...) {
        return -3;
    }
}

__attribute__((visibility("default"))) WhiteboxCrypto* WBC_new(const uint8_t* key, size_t key_len) {
    // A NULL key with a non-zero length would be dereferenced by the
    // constructor; return the same error sentinel as an invalid key.
    if (!key && key_len) return nullptr;
    try { return new WhiteboxCrypto(key, key_len); }
    catch (...) { return nullptr; }
}
__attribute__((visibility("default"))) void WBC_del(WhiteboxCrypto* wbc) {
    delete wbc;
}
__attribute__((visibility("default"))) uint8_t* WBC_encrypt(WhiteboxCrypto* wbc, const uint8_t* data, size_t len) {
    uint8_t* out = nullptr;
    size_t out_len = 0;
    if (WBC_encrypt_ex(wbc, data, len, &out, &out_len) != 0) return nullptr;
    return out;
}
__attribute__((visibility("default"))) size_t WBC_encrypted_size(size_t plain_len) {
    size_t encrypted_len = 0;
    wbc_checked_encrypted_size(plain_len, &encrypted_len);
    return encrypted_len;
}
__attribute__((visibility("default"))) uint8_t* WBC_decrypt(WhiteboxCrypto* wbc, const uint8_t* data, size_t len) {
    uint8_t* out = nullptr;
    size_t out_len = 0;
    if (WBC_decrypt_ex(wbc, data, len, &out, &out_len) != 0) return nullptr;
    return out;
}
__attribute__((visibility("default"))) size_t WBC_decrypted_size(WhiteboxCrypto* wbc, const uint8_t* data, size_t len) {
    // Zero is both the valid empty length and the historical invalid-input
    // sentinel. Use WBC_decrypt_ex when success/error must be distinguished.
    if (!wbc || !data || !len || (len % WB_BLOCK)) return 0;
    try {
        std::vector<uint8_t> v(data, data + len);
        std::vector<uint8_t> res;
        if (!wbc->decrypt(v, res)) return 0;
        return res.size();
    } catch (...) { return 0; }
}
__attribute__((visibility("default"))) void WBC_free_array(uint8_t* arr) {
    delete[] arr;
}

#ifdef __cplusplus
}
#endif

// ================================================================
// WhiteboxEnhanced — configurable-round caller-provided-table cipher.
// Tables (T-boxes + mix keys) are supplied by the caller via WBE_new;
// this TU never invents key material. Educational mixing caveat retained
// in the comment above the class.
// ================================================================
// Same caveats as WhiteboxCrypto: linear key mixing, no real
// AES substitution.  Educational use only.
// ================================================================

class WhiteboxEnhanced {
private:
    int _num_rounds;
    std::vector<std::vector<uint8_t>> _tboxes;
    std::vector<std::vector<uint8_t>> _inv_tboxes;
    std::vector<std::vector<uint8_t>> _mix_keys;

public:
    WhiteboxEnhanced(int num_rounds,
                     const uint8_t* tboxes_flat,
                     const uint8_t* inv_tboxes_flat,
                     const uint8_t* mix_keys_flat) : _num_rounds(num_rounds) {
        if (num_rounds <= 0) throw std::invalid_argument("WhiteboxEnhanced requires num_rounds > 0");
        if (!tboxes_flat || !inv_tboxes_flat || !mix_keys_flat) throw std::invalid_argument("WhiteboxEnhanced requires non-null table pointers");
        for(int r=0; r<num_rounds; ++r) {
            _tboxes.push_back(std::vector<uint8_t>(tboxes_flat + r*256, tboxes_flat + (r+1)*256));
            _inv_tboxes.push_back(std::vector<uint8_t>(inv_tboxes_flat + r*256, inv_tboxes_flat + (r+1)*256));
            _mix_keys.push_back(std::vector<uint8_t>(mix_keys_flat + r*16, mix_keys_flat + (r+1)*16));
        }
    }

    void _mix_columns(std::vector<uint8_t>& data, const std::vector<uint8_t>& mix_key) {
        if (data.empty()) return;
        for(size_t i=0; i<data.size(); ++i) {
            data[i] ^= mix_key[i % mix_key.size()];
        }
        for(size_t i=0; i<data.size()-1; ++i) {
            data[i+1] = (data[i+1] + data[i]) & 0xFF;
        }
    }

    void _inv_mix_columns(std::vector<uint8_t>& data, const std::vector<uint8_t>& mix_key) {
        if (data.empty()) return;
        for(size_t i=data.size()-1; i>0; --i) {
            data[i] = (data[i] - data[i-1]) & 0xFF;
        }
        for(size_t i=0; i<data.size(); ++i) {
            data[i] ^= mix_key[i % mix_key.size()];
        }
    }

    std::vector<uint8_t> encrypt(const std::vector<uint8_t>& data) {
        std::vector<uint8_t> result = data;
        for(int r=0; r<_num_rounds; ++r) {
            for(size_t i=0; i<result.size(); ++i) {
                result[i] = _tboxes[r][result[i]];
            }
            if(r < _num_rounds - 1) {
                _mix_columns(result, _mix_keys[r]);
            }
        }
        return result;
    }

    std::vector<uint8_t> decrypt(const std::vector<uint8_t>& data) {
        std::vector<uint8_t> result = data;
        for(int r=_num_rounds - 1; r>=0; --r) {
            if(r < _num_rounds - 1) {
                _inv_mix_columns(result, _mix_keys[r]);
            }
            for(size_t i=0; i<result.size(); ++i) {
                result[i] = _inv_tboxes[r][result[i]];
            }
        }
        return result;
    }
};

#ifdef __cplusplus
extern "C" {
#endif

__attribute__((visibility("default"))) WhiteboxEnhanced* WBE_new(int num_rounds, const uint8_t* tboxes, const uint8_t* inv_tboxes, const uint8_t* mix_keys) {
    try { return new WhiteboxEnhanced(num_rounds, tboxes, inv_tboxes, mix_keys); }
    catch (...) { return nullptr; }
}
__attribute__((visibility("default"))) void WBE_del(WhiteboxEnhanced* wbe) {
    delete wbe;
}
__attribute__((visibility("default"))) uint8_t* WBE_encrypt(WhiteboxEnhanced* wbe, const uint8_t* data, size_t len) {
    try {
        if (!wbe || !data) return nullptr;
        std::vector<uint8_t> res = wbe->encrypt(std::vector<uint8_t>(data, data + len));
        uint8_t* out = new uint8_t[len];
        std::copy(res.begin(), res.end(), out);
        return out;
    } catch (...) { return nullptr; }
}
__attribute__((visibility("default"))) uint8_t* WBE_decrypt(WhiteboxEnhanced* wbe, const uint8_t* data, size_t len) {
    try {
        if (!wbe || !data) return nullptr;
        std::vector<uint8_t> res = wbe->decrypt(std::vector<uint8_t>(data, data + len));
        uint8_t* out = new uint8_t[len];
        std::copy(res.begin(), res.end(), out);
        return out;
    } catch (...) { return nullptr; }
}

#ifdef __cplusplus
}
#endif

// ================================================================
// FHE + ORAM — the loader's bootstrap self-test backend.
//
// The loader's FHE class is a BOOTSTRAP SELF-TEST, not a protection
// for the payload's secrets (those are protected by the XOR + HMAC).
// It still has to be a REAL homomorphic implementation, so the
// self-test can fail when the crypto is broken — the previous
// "implementation" was a no-op that verified nothing.
//
// Scheme: a one-time pad over GF(2)^31, with the mask level carried
// in the top bit of each word.
//   mask(i)  = LE32(SHA-256(key || nonce || LE64(i))[0:4]) & 0x7fffffff
//   enc(v)_i = (v & 0x7fffffff) XOR mask(i)        [level 0: masked]
//   add(a,b) = masked(a) XOR masked(b)             [the masks cancel]
//              re-masked iff exactly one side was masked
//   dec(c)_i = c.v XOR mask(i)  (level 0)  |  c.v  (level 1)
//
// The ciphertext is ONE word per element (the loader's ABI), and the
// mask level has to travel with it: two masked ciphertexts sum to an
// UNMASKED one, so the decryptor must know not to re-apply the mask.
// The top bit carries that: 0 = masked, 1 = unmasked.  The value part
// is 31 bits, which the loader's batches (1..100) fit in comfortably.
//
// The mask derives from a per-handle secret and a per-handle random
// nonce, so the same plaintext encrypts differently in different
// handles and in different runs.
//
// Limits, stated plainly: this is NOT IND-CPA (within one handle the
// same plaintext at the same slot gives the same ciphertext) and it
// is malleable by construction — that is what homomorphic addition
// means.  It is a self-test vehicle, not a confidentiality claim.
// The Python fallback implements the SAME scheme, so the two paths
// are interchangeable.
// ================================================================

struct FheHandle {
    uint32_t batch_size;
    uint8_t key[32];
    uint8_t nonce[8];
};

// The value part of a ciphertext is 31 bits; the top bit carries the
// mask level (0 = masked, 1 = unmasked).
static const uint32_t FHE_VALUE_MASK = 0x7fffffffu;
static const uint32_t FHE_LEVEL_BIT  = 0x80000000u;

static void fhe_random_bytes(uint8_t* out, size_t len) {
    std::random_device rd;
    for (size_t i = 0; i < len; ++i) out[i] = (uint8_t)(rd() & 0xff);
}

static void fhe_mask(const FheHandle* h, uint64_t index, uint32_t* out) {
    uint8_t buf[32 + 8 + 8];
    memcpy(buf, h->key, 32);
    memcpy(buf + 32, h->nonce, 8);
    for (int i = 0; i < 8; ++i) {
        buf[40 + i] = (uint8_t)((index >> (8 * i)) & 0xff);
    }
    uint8_t digest[32];
    nixon_wb::wb_sha256(buf, sizeof(buf), digest);
    *out = ((uint32_t)digest[0] | ((uint32_t)digest[1] << 8) |
            ((uint32_t)digest[2] << 16) | ((uint32_t)digest[3] << 24))
           & FHE_VALUE_MASK;
}

// SECURITY POSTURE (line audit LA-060): despite the historical name, this
// component is NOT oblivious RAM.  It is a position-shuffled array: reads
// touch exactly the target physical cell, and writes touch the target plus
// one random decoy — so an observer of the memory bus still learns which
// logical block each access serves, and Path-ORAM-style access-pattern
// hiding is NOT provided.  What it DOES provide is physical-layout
// randomization (the attacker cannot statically predict where logical
// block N lives).  Correct deployment guidance: do not rely on this for
// access-pattern confidentiality; treat it as layout obfuscation only.
// Renaming the exported symbols would break the existing FFI surface, so
// the honest correction lives here and in docs/ARCHITECTURE.md, which
// scopes ORAM as research-only, off the default path.
struct OramHandle {
    int size;
    int* pos;    // logical slot -> physical slot
    int* inv;    // physical slot -> logical slot
    uint32_t* data;
};

static void oram_shuffle(OramHandle* h) {
    for (int i = h->size - 1; i > 0; --i) {
        std::random_device rd;
        int j = (int)(rd() % (uint32_t)(i + 1));
        int tmp = h->pos[i]; h->pos[i] = h->pos[j]; h->pos[j] = tmp;
        h->inv[h->pos[i]] = i; h->inv[h->pos[j]] = j;
    }
}

#ifdef __cplusplus
extern "C" {
#endif

__attribute__((visibility("default"))) void* FHE_new(size_t batch_size) {
    try {
        std::unique_ptr<FheHandle> h(new (std::nothrow) FheHandle());
        if (!h) return nullptr;
        h->batch_size = (uint32_t)(batch_size ? batch_size : 1);
        fhe_random_bytes(h->key, sizeof(h->key));
        fhe_random_bytes(h->nonce, sizeof(h->nonce));
        return h.release();
    } catch (...) {
        return nullptr;
    }
}

__attribute__((visibility("default"))) uint32_t* FHE_encrypt_batch(
        void* handle, const uint32_t* in, size_t n) {
    FheHandle* h = (FheHandle*)handle;
    if (!h || !in) return nullptr;
    uint32_t* out = new (std::nothrow) uint32_t[h->batch_size];
    if (!out) return nullptr;
    for (uint32_t i = 0; i < h->batch_size; ++i) {
        uint32_t m = 0;
        if (i < n) m = in[i] & FHE_VALUE_MASK;
        uint32_t mask = 0;
        fhe_mask(h, (uint64_t)i, &mask);
        // LA-1379: additive masking, not XOR (LA-232 fixed the Python
        // fallback; the C core was never converted).  c = (m + mask)
        // mod 2^31 decrypts by subtraction, and the sum of two
        // ciphertexts unmasks to the sum of the plaintexts -- genuine
        // homomorphic addition.
        out[i] = (m + mask) & FHE_VALUE_MASK;   // level 0: masked
    }
    return out;
}

__attribute__((visibility("default"))) uint32_t* FHE_add_batch(
        void* handle, const uint32_t* a, const uint32_t* b, size_t n) {
    FheHandle* h = (FheHandle*)handle;
    if (!h || !a || !b) return nullptr;
    if (n < h->batch_size) {
        // Line audit LA-059: n is the only ground truth about the
        // caller's buffer sizes, and it used to be discarded — the loop
        // below then read batch_size elements whatever the caller
        // actually passed, walking off the end of short inputs.  A short
        // ciphertext batch cannot yield a valid full batch; fail honestly
        // instead of reading out of bounds.
        return nullptr;
    }
    uint32_t* out = new (std::nothrow) uint32_t[h->batch_size];
    if (!out) return nullptr;
    for (uint32_t i = 0; i < h->batch_size; ++i) {
        uint32_t mask = 0;
        fhe_mask(h, (uint64_t)i, &mask);
        // Unmask both sides, combine, and re-mask iff exactly one
        // side was masked (so the result's level bit is the AND of the
        // two level bits: unmasked only when both were unmasked).
        uint32_t av = a[i] & FHE_VALUE_MASK;
        uint32_t bv = b[i] & FHE_VALUE_MASK;
        bool a_unmasked = (a[i] & FHE_LEVEL_BIT) != 0;
        bool b_unmasked = (b[i] & FHE_LEVEL_BIT) != 0;
        // LA-1379: plaintext ADDITION, not XOR -- subtractive unmasking,
        // modular integer sum, additive re-masking.
        if (!a_unmasked) av = (av + FHE_VALUE_MASK + 1 - mask) & FHE_VALUE_MASK;
        if (!b_unmasked) bv = (bv + FHE_VALUE_MASK + 1 - mask) & FHE_VALUE_MASK;
        uint32_t value = (av + bv) & FHE_VALUE_MASK;
        bool result_unmasked = a_unmasked && b_unmasked;
        if (!result_unmasked) value = (value + mask) & FHE_VALUE_MASK;
        out[i] = value | (result_unmasked ? FHE_LEVEL_BIT : 0u);
    }
    return out;
}

__attribute__((visibility("default"))) uint32_t* FHE_dec_batch(
        void* handle, const uint32_t* in, size_t n) {
    FheHandle* h = (FheHandle*)handle;
    if (!h || !in) return nullptr;
    if (n < h->batch_size) {
        // See LA-059 note in FHE_add_batch: never read past the
        // caller-declared buffer; a short ciphertext batch is a contract
        // violation, not a zero-pad case.
        return nullptr;
    }
    uint32_t* out = new (std::nothrow) uint32_t[h->batch_size];
    if (!out) return nullptr;
    for (uint32_t i = 0; i < h->batch_size; ++i) {
        uint32_t value = in[i] & FHE_VALUE_MASK;
        if ((in[i] & FHE_LEVEL_BIT) == 0) {
            uint32_t mask = 0;
            fhe_mask(h, (uint64_t)i, &mask);
            // LA-1379: subtractive unmasking matches additive masking.
            value = (value + FHE_VALUE_MASK + 1 - mask) & FHE_VALUE_MASK;
        }
        out[i] = value & FHE_VALUE_MASK;
    }
    return out;
}

__attribute__((visibility("default"))) void FHE_free_array(uint32_t* p) {
    delete[] p;
}

__attribute__((visibility("default"))) void FHE_del(void* handle) {
    // Handle destructor — without it every FHE instance leaked its key,
    // nonce, and key material in memory permanently (surfaced by the
    // LA-062 ABI harness under ASan).  The key bytes are wiped before
    // release: they are the masking secret.
    FheHandle* h = (FheHandle*)handle;
    if (!h) return;
    volatile uint8_t* vk = h->key;
    for (size_t i = 0; i < sizeof(h->key); ++i) vk[i] = 0;
    volatile uint8_t* vn = h->nonce;
    for (size_t i = 0; i < sizeof(h->nonce); ++i) vn[i] = 0;
    delete h;
}

__attribute__((visibility("default"))) void ORAM_del(void* handle) {
    // Same leak class as FHE_del — pos/inv/data arrays plus the handle.
    OramHandle* h = (OramHandle*)handle;
    if (!h) return;
    delete[] h->pos;
    delete[] h->inv;
    delete[] h->data;
    delete h;
}

__attribute__((visibility("default"))) void* ORAM_new(int size) {
    if (size <= 0) size = 1;
    OramHandle* h = nullptr;
    try {
        h = new (std::nothrow) OramHandle();
        if (!h) return nullptr;
        h->size = size;
        h->pos = nullptr;
        h->inv = nullptr;
        h->data = nullptr;
        h->pos = new (std::nothrow) int[size];
        h->inv = new (std::nothrow) int[size];
        h->data = new (std::nothrow) uint32_t[size];
        if (!h->pos || !h->inv || !h->data) {
            delete[] h->pos; delete[] h->inv; delete[] h->data; delete h;
            return nullptr;
        }
        for (int i = 0; i < size; ++i) { h->pos[i] = i; h->inv[i] = i; h->data[i] = 0; }
        oram_shuffle(h);
        return (void*)h;
    } catch (...) {
        if (h) {
            delete[] h->pos; delete[] h->inv; delete[] h->data; delete h;
        }
        return nullptr;
    }
}

__attribute__((visibility("default"))) uint32_t ORAM_access(
        void* handle, bool is_write, int block_id, uint32_t data) {
    try {
        OramHandle* h = (OramHandle*)handle;
        if (!h) return 0;
        if (block_id < 0 || block_id >= h->size) return 0;
        uint32_t value = h->data[h->pos[block_id]];
        if (is_write) {
            h->data[h->pos[block_id]] = data;
            // Re-randomise the physical layout after every write, so the
            // memory layout does not reveal which slot was touched.
            std::random_device rd;
            int other = (int)(rd() % (uint32_t)h->size);
            if (other != block_id) {
                int pa = h->pos[block_id];
                int pb = h->pos[other];
                h->data[pa] = h->data[pb];
                h->data[pb] = data;
                h->pos[block_id] = pb;
                h->pos[other] = pa;
                h->inv[pb] = block_id;
                h->inv[pa] = other;
            }
            return data;
        }
        return value;
    } catch (...) {
        return 0;
    }
}

#ifdef __cplusplus
}
#endif

// ================================================================
// CompileToMarshal — Python source -> marshal bytes.
// Uses CPython's compiler + marshal serializer.
// Available in ALL build flavors (needs CORE_HAVE_PYTHON_H); the stub
// below only applies when Python headers are absent.
// ================================================================

#ifdef CORE_HAVE_PYTHON_H

#ifdef __cplusplus
extern "C" {
#endif

__attribute__((visibility("default"))) uint8_t* CompileToMarshal(const char* source_code, const char* filename, size_t* out_size) {
    // §9 crash-forensics suppression (audit 2026-11-19): applied at the entry
    // the loader actually calls, so a hard failure exits 137 SILENTLY instead
    // of handing the analyst a crash dialog / register state / core dump.
    // Idempotent per the header (sigaction/.SetErrorMode are idempotent).
    nixon_suppress_crash_dialogs();
    // Validate FFI inputs before acquiring the GIL: a NULL out_size would be
    // written on every error path, and Py_CompileStringExFlags needs a source.
    if (!source_code || !out_size) return nullptr;
    if (!filename) filename = "<unknown>";

    PyGILState_STATE gstate = PyGILState_Ensure();

    PyObject* code_obj = Py_CompileStringExFlags(source_code, filename, Py_file_input, NULL, -1);
    if (!code_obj) {
        PyErr_Print();
        PyErr_Clear();
        *out_size = 0;
        PyGILState_Release(gstate);
        return nullptr;
    }

    PyObject* marshal_bytes = PyMarshal_WriteObjectToString(code_obj, Py_MARSHAL_VERSION);
    Py_DECREF(code_obj);

    if (!marshal_bytes) {
        PyErr_Print();
        PyErr_Clear();
        *out_size = 0;
        PyGILState_Release(gstate);
        return nullptr;
    }

    char* buffer;
    Py_ssize_t length;
    if (PyBytes_AsStringAndSize(marshal_bytes, &buffer, &length) == -1) {
        Py_DECREF(marshal_bytes);
        PyErr_Print();
        PyErr_Clear();
        *out_size = 0;
        PyGILState_Release(gstate);
        return nullptr;
    }

    uint8_t* out_buffer = nullptr;
    try {
        out_buffer = new uint8_t[length];
        std::copy(buffer, buffer + length, out_buffer);
    } catch (...) {
        Py_DECREF(marshal_bytes);
        PyGILState_Release(gstate);
        *out_size = 0;
        return nullptr;
    }

    Py_DECREF(marshal_bytes);
    PyGILState_Release(gstate);

    *out_size = length;
    return out_buffer;
}

__attribute__((visibility("default"))) void FreeMarshalBuffer(uint8_t* buffer) {
    delete[] buffer;
}

#ifdef __cplusplus
}
#endif

#else

#ifdef __cplusplus
extern "C" {
#endif

__attribute__((visibility("default"))) uint8_t* CompileToMarshal(const char* source_code, const char* filename, size_t* out_size) {
    // §9 crash-forensics suppression, same rationale as the CORE_HAVE_PYTHON_H
    // flavour above. This stub flavour always returns nullptr, so the call is
    // a no-op here — but the header include above still installs the handlers
    // for every other translation unit linked into the same object.
    nixon_suppress_crash_dialogs();
    (void)source_code;
    (void)filename;
    *out_size = 0;
    return nullptr;
}

__attribute__((visibility("default"))) void FreeMarshalBuffer(uint8_t* buffer) {
    (void)buffer;
}

#ifdef __cplusplus
}
#endif

#endif // CORE_HAVE_PYTHON_H
