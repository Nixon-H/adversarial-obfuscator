"""Custom C transformation layer: between Cython's .c and gcc.

This is the "beyond standard Cython" layer: it takes the Cython-generated C
source and transforms it before the compiler sees it.  Each transform is
polymorphic -- the choice, order and parameters are randomized per build --
so the same payload produces a structurally different native artefact every
time.

Transforms (each one is a test):

1. **String-literal encryption** -- Cython stores every Python string as a
   `static char __pyx_k_NAME[] = "..."` C literal.  Those survive `strings`
   on the binary and give an analyst every identifier, every route name and
   every message.  This transform XOR-encrypts each array with a key derived
   from the build seed and the array index, and emits a decrypt loop that
   runs before Cython's `__Pyx_InitStrings`.

2. **Opaque predicates** -- wraps selected `if (...)` conditions with an
   always-true arithmetic expression that is hard to prove constant.  The
   analyst cannot tell which branch is dead without symbolic execution.

3. **Junk function injection** -- adds static C functions that look real
   (plausible names, plausible bodies, real arithmetic) but are never
   called.  Ghidra/IDA will list them alongside the real code.

4. **Identifier shuffling** -- renames local variable declarations to
   per-build random names, so a pattern match against a previous build fails.

Safety: every transform is line- or regex-based on patterns that are
unambiguous in Cython-generated C (which has a stable structure).  A
transform that cannot apply cleanly is skipped with a warning, never
silently misapplied.
"""
from __future__ import annotations

import hashlib
import random
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


def _derive_key(seed: bytes, tag: str, index: int = 0) -> bytes:
    """Deterministic per-transform key from the build seed."""
    return hashlib.sha256(seed + tag.encode() + index.to_bytes(4, "big")).digest()


# ── 1. string-literal encryption ─────────────────────────────────────────

_CYX_STRING_DEF = re.compile(
    r'static\s+char\s+(__pyx_k_[A-Za-z0-9_]+)\[\s*\]\s*=\s*"((?:[^"\\]|\\.)*)"\s*;')
_CYX_STRING_TAB_INIT = "__Pyx_InitStrings"


def _c_escape(data: bytes) -> str:
    """Emit a C string literal from raw bytes (octal escapes for non-print).

    '?' is always emitted as ``\\?``: the payload translation unit compiles
    with ``-std=c99``, where gcc/clang substitute the nine trigraphs
    (``??/`` -> ``\\`` -- which then eats the following escape -- plus
    ``??(``, ``??)``, ``??'``, ``??<``, ``??>``, ``??!``, ``??-``, ``??=``)
    BEFORE string parsing.  Sealed wire bytes are random, so a raw '?' pair
    occasionally rewrote the compiled literal; the AEAD tag then failed at
    module init as "string KEK unavailable" (flaky CI lane, 2026-12-12).
    """
    out = []
    for b in data:
        if b == 0x3f:
            out.append("\\?")
        elif 0x20 <= b < 0x7f and b not in (0x22, 0x5c):
            out.append(chr(b))
        else:
            out.append("\\%03o" % b)
    return '"%s"' % "".join(out)


_C_SIMPLE_ESCAPES = {
    "n": 10, "t": 9, "r": 13, "\\": 92, '"': 34, "'": 39,
    "?": 63, "a": 7, "b": 8, "f": 12, "v": 11,
}

_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")
_OCTAL_DIGITS = frozenset("01234567")


def _unescape_c(literal: str) -> bytes:
    """Decode a C string literal body (the part between the quotes) to bytes.

    Line audit LA-343: the old decoder knew only a small mapping plus
    fixed-width hex/octal forms, so standard escapes like \\a \\b \\f \\v
    \\? survived as literal letters and one/two-digit octal escapes as
    literal digits -- the encrypt/decrypt round trip then preserved the
    WRONG bytes while the transform reported success.  This implements
    the C standard forms: simple escapes, greedy 1-3 digit octal, and
    greedy variable-length hex (truncated to a byte, matching gcc/clang
    char semantics).  Unknown escapes follow compiler practice: the
    backslash is dropped and the character kept."""
    out = bytearray()
    i = 0
    n = len(literal)
    while i < n:
        ch = literal[i]
        if ch == "\\" and i + 1 < n:
            nxt = literal[i + 1]
            if nxt == "x":
                # Variable-length hex escape: greedy hex digits.
                j = i + 2
                while j < n and literal[j] in _HEX_DIGITS:
                    j += 1
                if j > i + 2:
                    out.append(int(literal[i + 2:j], 16) & 0xFF)
                    i = j
                    continue
            elif nxt in _OCTAL_DIGITS:
                # Octal escape: 1-3 greedy octal digits (\0 included).
                j = i + 1
                end = min(i + 4, n)
                while j < end and literal[j] in _OCTAL_DIGITS:
                    j += 1
                out.append(int(literal[i + 1:j], 8) & 0xFF)
                i = j
                continue
            elif nxt in _C_SIMPLE_ESCAPES:
                out.append(_C_SIMPLE_ESCAPES[nxt])
                i += 2
                continue
            else:
                # Unknown escape (e.g. \8, \d): gcc/clang drop the
                # backslash and keep the character.
                out.extend(nxt.encode("utf-8", errors="replace"))
                i += 2
                continue
        out.extend(ch.encode("utf-8", errors="replace"))
        i += 1
    return bytes(out)


# ── 1b. Cython concatenated string-table sealing ─────────────────────────
# Cython 3.3 concatenates interned strings into in-function tables named
# ``bytes`` (uncompressed) or ``cstring`` (compressed).  The bytes are a
# byte-exact reversible encoding of the string table.  Seal them with the
# same wire format as the Python string seals: nonce || ChaCha20 ciphertext
# || truncated HMAC-SHA256 tag.  Shard-bound builds use the same effective
# key composition as the string seals: build key XOR SHA256(operator shard).
_CYTHON_CONCAT_TABLE = re.compile(
    r'(?m)^(?P<indent>\s*)static\s+const\s+char\s+'
    r'(?P<name>cstring|bytes)\[\]\s*=\s*'
    r'(?P<body>"(?:[^"\\]|\\.)*"(?:\s*"(?:[^"\\]|\\.)*")*)\s*;')
_C_LITERAL_SEGMENT = re.compile(r'"((?:[^"\\]|\\.)*)"', re.S)


def _unescape_c_concat(segmented_literal: str) -> bytes:
    """Decode one or more adjacent C string-literal segments."""
    return b''.join(_unescape_c(m.group(1))
                    for m in _C_LITERAL_SEGMENT.finditer(segmented_literal))


def _c_int_array(data: bytes) -> str:
    return "{" + ", ".join(str(b) for b in data) + "}"


def _encoded_lit_def(symbol: str, text: bytes, lit_key: int, nul=False) -> str:
    raw = bytes(text) + (b"\0" if nul else b"")
    enc = bytes(b ^ lit_key for b in raw)
    return "static const unsigned char %s[%d] = %s;\n" % (
        symbol, len(enc), _c_int_array(enc))


def _cython_table_helper_c(build_key: bytes, kek_env, seed: bytes) -> str:
    if len(build_key) != 32:
        raise ValueError("cython table build key must be exactly 32 bytes")
    env_name = str(kek_env or "NX_SEAL_SHARD")
    lit_key = 1 + (hashlib.sha256(seed + b"/lit-key").digest()[0] % 255)
    lit_defs = "".join([
        _encoded_lit_def("__nx_lit_env_file", (env_name + "_FILE").encode(), lit_key, True),
        _encoded_lit_def("__nx_lit_env", env_name.encode(), lit_key, True),
        _encoded_lit_def("__nx_lit_file", (env_name.lower() + ".hex").encode(), lit_key, True),
        _encoded_lit_def("__nx_lit_mac", b"NX-CHACHA20-MAC-v1", lit_key, False),
    ])
    replacements = {
        "USE_KEK": "1" if kek_env else "0",
        "LITKEY": "%02x" % lit_key,
        "KEY_ARRAY": _c_int_array(bytes(build_key)),
        "LIT_DEFS": lit_defs,
    }
    helper = r'''
/* Cython concatenated string-table AEAD unsealing.  Wire format and key
 * composition match the Python string seals.  The shard is resolved through
 * <NAME>_FILE, then the cwd lowercase .hex spelling, then legacy env. */
#ifndef _WIN32
#include <fcntl.h>
#include <unistd.h>
#include <sys/stat.h>
#ifndef O_NOFOLLOW
#define O_NOFOLLOW 0
#endif
#ifndef O_CLOEXEC
#define O_CLOEXEC 0
#endif
#endif
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#define __NX_CYSTR_USE_KEK @USE_KEK@
#define __NX_CYSTR_LIT_KEY 0x@LITKEY@
static const unsigned char __nx_cystr_build_key[32] = @KEY_ARRAY@;
@LIT_DEFS@
static void __nx_cystr_lit(char *dst, const unsigned char *src, size_t len) {
    size_t i;
    for (i = 0; i < len; i++) dst[i] = (char)(src[i] ^ __NX_CYSTR_LIT_KEY);
}

static int __nx_cystr_read_file(const char *path, char *buf, size_t cap) {
    if (!path || !path[0] || cap < 2) return -1;
#ifdef _WIN32
    FILE *f = fopen(path, "rb");
    size_t n;
    if (!f) return -1;
    n = fread(buf, 1, cap - 1, f);
    fclose(f);
    if (!n || n >= cap - 1) return -1;
    buf[n] = 0;
    return 0;
#else
    int fd = open(path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    struct stat st;
    ssize_t n;
    if (fd < 0) return -1;
    if (fstat(fd, &st) != 0 || !S_ISREG(st.st_mode) || st.st_size <= 0 || st.st_size > 4096) {
        close(fd);
        return -1;
    }
    n = read(fd, buf, cap - 1);
    close(fd);
    if (n <= 0 || n >= (ssize_t)cap - 1) return -1;
    buf[n] = 0;
    return 0;
#endif
}

static int __nx_cystr_hexval(unsigned char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return 10 + c - 'a';
    if (c >= 'A' && c <= 'F') return 10 + c - 'A';
    return -1;
}

static int __nx_cystr_load_shard(unsigned char *out, size_t *outlen) {
#if __NX_CYSTR_USE_KEK
    char env_file[sizeof(__nx_lit_env_file)], env_name[sizeof(__nx_lit_env)];
    char file_name[sizeof(__nx_lit_file)], text[4097];
    const char *p;
    size_t start = 0, end, hexlen, i, nout = 0;
    int have = 0;
    __nx_cystr_lit(env_file, __nx_lit_env_file, sizeof(__nx_lit_env_file));
    __nx_cystr_lit(env_name, __nx_lit_env, sizeof(__nx_lit_env));
    __nx_cystr_lit(file_name, __nx_lit_file, sizeof(__nx_lit_file));
    p = getenv(env_file);
    if (p && __nx_cystr_read_file(p, text, sizeof(text)) == 0) have = 1;
    if (!have && __nx_cystr_read_file(file_name, text, sizeof(text)) == 0) have = 1;
    if (!have) {
        const char *legacy = getenv(env_name);
        size_t ln = legacy ? strlen(legacy) : 0;
        if (!legacy || !ln || ln >= sizeof(text)) return -1;
        memcpy(text, legacy, ln + 1);
    }
    end = strlen(text);
    while (start < end && (text[start] == ' ' || text[start] == '\t' || text[start] == '\r' || text[start] == '\n')) start++;
    while (end > start && (text[end - 1] == ' ' || text[end - 1] == '\t' || text[end - 1] == '\r' || text[end - 1] == '\n')) end--;
    hexlen = end - start;
    if (!hexlen || (hexlen & 1) || hexlen > 4096) return -1;
    for (i = 0; i < hexlen; i += 2) {
        int hi = __nx_cystr_hexval((unsigned char)text[start + i]);
        int lo = __nx_cystr_hexval((unsigned char)text[start + i + 1]);
        if (hi < 0 || lo < 0 || nout >= 2048) return -1;
        out[nout++] = (unsigned char)((hi << 4) | lo);
    }
    if (nout < 16) return -1;
    *outlen = nout;
    memset(text, 0, sizeof(text));
    return 0;
#else
    (void)out; (void)outlen;
    return -1;
#endif
}

typedef struct {
    uint32_t state[8];
    uint64_t bitlen;
    unsigned char data[64];
    size_t datalen;
} __nx_sha256_ctx;

static const uint32_t __nx_sha256_k[64] = {
    0x428a2f98U,0x71374491U,0xb5c0fbcfU,0xe9b5dba5U,0x3956c25bU,0x59f111f1U,0x923f82a4U,0xab1c5ed5U,
    0xd807aa98U,0x12835b01U,0x243185beU,0x550c7dc3U,0x72be5d74U,0x80deb1feU,0x9bdc06a7U,0xc19bf174U,
    0xe49b69c1U,0xefbe4786U,0x0fc19dc6U,0x240ca1ccU,0x2de92c6fU,0x4a7484aaU,0x5cb0a9dcU,0x76f988daU,
    0x983e5152U,0xa831c66dU,0xb00327c8U,0xbf597fc7U,0xc6e00bf3U,0xd5a79147U,0x06ca6351U,0x14292967U,
    0x27b70a85U,0x2e1b2138U,0x4d2c6dfcU,0x53380d13U,0x650a7354U,0x766a0abbU,0x81c2c92eU,0x92722c85U,
    0xa2bfe8a1U,0xa81a664bU,0xc24b8b70U,0xc76c51a3U,0xd192e819U,0xd6990624U,0xf40e3585U,0x106aa070U,
    0x19a4c116U,0x1e376c08U,0x2748774cU,0x34b0bcb5U,0x391c0cb3U,0x4ed8aa4aU,0x5b9cca4fU,0x682e6ff3U,
    0x748f82eeU,0x78a5636fU,0x84c87814U,0x8cc70208U,0x90befffaU,0xa4506cebU,0xbef9a3f7U,0xc67178f2U
};

static uint32_t __nx_rotr32(uint32_t x, unsigned int n) { return (x >> n) | (x << (32 - n)); }

static void __nx_sha256_transform(__nx_sha256_ctx *ctx, const unsigned char *data) {
    uint32_t m[64], a, b, c, d, e, f, g, h;
    int i;
    for (i = 0; i < 16; i++)
        m[i] = ((uint32_t)data[4*i] << 24) | ((uint32_t)data[4*i+1] << 16) |
               ((uint32_t)data[4*i+2] << 8) | (uint32_t)data[4*i+3];
    for (i = 16; i < 64; i++) {
        uint32_t s0 = __nx_rotr32(m[i-15], 7) ^ __nx_rotr32(m[i-15], 18) ^ (m[i-15] >> 3);
        uint32_t s1 = __nx_rotr32(m[i-2], 17) ^ __nx_rotr32(m[i-2], 19) ^ (m[i-2] >> 10);
        m[i] = m[i-16] + s0 + m[i-7] + s1;
    }
    a=ctx->state[0]; b=ctx->state[1]; c=ctx->state[2]; d=ctx->state[3];
    e=ctx->state[4]; f=ctx->state[5]; g=ctx->state[6]; h=ctx->state[7];
    for (i = 0; i < 64; i++) {
        uint32_t S1 = __nx_rotr32(e, 6) ^ __nx_rotr32(e, 11) ^ __nx_rotr32(e, 25);
        uint32_t ch = (e & f) ^ ((~e) & g);
        uint32_t t1 = h + S1 + ch + __nx_sha256_k[i] + m[i];
        uint32_t S0 = __nx_rotr32(a, 2) ^ __nx_rotr32(a, 13) ^ __nx_rotr32(a, 22);
        uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
        uint32_t t2 = S0 + maj;
        h=g; g=f; f=e; e=d+t1; d=c; c=b; b=a; a=t1+t2;
    }
    ctx->state[0]+=a; ctx->state[1]+=b; ctx->state[2]+=c; ctx->state[3]+=d;
    ctx->state[4]+=e; ctx->state[5]+=f; ctx->state[6]+=g; ctx->state[7]+=h;
    memset(m, 0, sizeof(m));
}

static void __nx_sha256_init(__nx_sha256_ctx *ctx) {
    static const uint32_t iv[8] = {0x6a09e667U,0xbb67ae85U,0x3c6ef372U,0xa54ff53aU,
                                   0x510e527fU,0x9b05688cU,0x1f83d9abU,0x5be0cd19U};
    memcpy(ctx->state, iv, sizeof(iv));
    ctx->bitlen = 0;
    ctx->datalen = 0;
}

static void __nx_sha256_update(__nx_sha256_ctx *ctx, const unsigned char *data, size_t len) {
    size_t i;
    for (i = 0; i < len; i++) {
        ctx->data[ctx->datalen++] = data[i];
        if (ctx->datalen == 64) {
            __nx_sha256_transform(ctx, ctx->data);
            ctx->bitlen += 512;
            ctx->datalen = 0;
        }
    }
}

static void __nx_sha256_final(__nx_sha256_ctx *ctx, unsigned char out[32]) {
    size_t i = ctx->datalen;
    int j;
    ctx->data[i++] = 0x80;
    if (i > 56) {
        while (i < 64) ctx->data[i++] = 0;
        __nx_sha256_transform(ctx, ctx->data);
        i = 0;
    }
    while (i < 56) ctx->data[i++] = 0;
    ctx->bitlen += (uint64_t)ctx->datalen * 8U;
    for (j = 0; j < 8; j++) ctx->data[63-j] = (unsigned char)(ctx->bitlen >> (8*j));
    __nx_sha256_transform(ctx, ctx->data);
    for (j = 0; j < 8; j++) {
        out[4*j] = (unsigned char)(ctx->state[j] >> 24);
        out[4*j+1] = (unsigned char)(ctx->state[j] >> 16);
        out[4*j+2] = (unsigned char)(ctx->state[j] >> 8);
        out[4*j+3] = (unsigned char)ctx->state[j];
    }
    memset(ctx, 0, sizeof(*ctx));
}

static void __nx_sha256_once(const unsigned char *data, size_t len, unsigned char out[32]) {
    __nx_sha256_ctx ctx;
    __nx_sha256_init(&ctx);
    __nx_sha256_update(&ctx, data, len);
    __nx_sha256_final(&ctx, out);
}

static void __nx_hmac_sha256(const unsigned char key[32], const unsigned char *data,
                             size_t len, unsigned char out[32]) {
    unsigned char ipad[64], opad[64], innerhash[32];
    unsigned char *inner;
    unsigned char outer[96];
    size_t i;
    __nx_sha256_ctx ctx;
    for (i = 0; i < 64; i++) {
        unsigned char kb = i < 32 ? key[i] : 0;
        ipad[i] = (unsigned char)(kb ^ 0x36);
        opad[i] = (unsigned char)(kb ^ 0x5c);
    }
    inner = (unsigned char *)malloc(64 + len);
    if (!inner) {
        memset(out, 0, 32);
        return;
    }
    memcpy(inner, ipad, 64);
    memcpy(inner + 64, data, len);
    __nx_sha256_once(inner, 64 + len, innerhash);
    free(inner);
    memcpy(outer, opad, 64);
    memcpy(outer + 64, innerhash, 32);
    __nx_sha256_init(&ctx);
    __nx_sha256_update(&ctx, outer, sizeof(outer));
    __nx_sha256_final(&ctx, out);
    memset(ipad, 0, sizeof(ipad)); memset(opad, 0, sizeof(opad));
    memset(innerhash, 0, sizeof(innerhash)); memset(outer, 0, sizeof(outer));
}

static int __nx_cystr_key(unsigned char key[32]) {
    static int state = 0;
    static unsigned char cached[32];
    if (state == 1) { memcpy(key, cached, 32); return 0; }
    if (state < 0) return -1;
#if __NX_CYSTR_USE_KEK
    {
        unsigned char shard[2048], digest[32];
        size_t shardlen = 0, i;
        if (__nx_cystr_load_shard(shard, &shardlen) != 0) { state = -1; return -1; }
        __nx_sha256_once(shard, shardlen, digest);
        for (i = 0; i < 32; i++) cached[i] = __nx_cystr_build_key[i] ^ digest[i];
        memset(shard, 0, sizeof(shard)); memset(digest, 0, sizeof(digest));
    }
#else
    memcpy(cached, __nx_cystr_build_key, 32);
#endif
    memcpy(key, cached, 32);
    state = 1;
    return 0;
}

static uint32_t __nx_ld32le(const unsigned char *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}
static uint32_t __nx_rotl32(uint32_t v, unsigned int n) { return (v << n) | (v >> (32 - n)); }
#define __NX_QR(x,a,b,c,d) do { \
    x[a]+=x[b]; x[d]^=x[a]; x[d]=__nx_rotl32(x[d],16); \
    x[c]+=x[d]; x[b]^=x[c]; x[b]=__nx_rotl32(x[b],12); \
    x[a]+=x[b]; x[d]^=x[a]; x[d]=__nx_rotl32(x[d],8); \
    x[c]+=x[d]; x[b]^=x[c]; x[b]=__nx_rotl32(x[b],7); \
} while (0)

static void __nx_chacha_block(const unsigned char key[32], const unsigned char nonce[12],
                              uint32_t counter, unsigned char out[64]) {
    static const uint32_t sigma[4] = {0x61707865U,0x3320646eU,0x79622d32U,0x6b206574U};
    uint32_t st[16], w[16];
    int i, r;
    for (i=0;i<4;i++) st[i]=sigma[i];
    for (i=0;i<8;i++) st[4+i]=__nx_ld32le(key+4*i);
    st[12]=counter;
    st[13]=__nx_ld32le(nonce); st[14]=__nx_ld32le(nonce+4); st[15]=__nx_ld32le(nonce+8);
    memcpy(w,st,sizeof(st));
    for (r=0;r<10;r++) {
        __NX_QR(w,0,4,8,12); __NX_QR(w,1,5,9,13); __NX_QR(w,2,6,10,14); __NX_QR(w,3,7,11,15);
        __NX_QR(w,0,5,10,15); __NX_QR(w,1,6,11,12); __NX_QR(w,2,7,8,13); __NX_QR(w,3,4,9,14);
    }
    for (i=0;i<16;i++) {
        uint32_t v=w[i]+st[i];
        out[4*i]=(unsigned char)v; out[4*i+1]=(unsigned char)(v>>8);
        out[4*i+2]=(unsigned char)(v>>16); out[4*i+3]=(unsigned char)(v>>24);
    }
    memset(w,0,sizeof(w));
}

static void __nx_chacha_xor_overlap(const unsigned char key[32], const unsigned char nonce[12],
                                    unsigned char *dst, const unsigned char *src, size_t len) {
    unsigned char stream[64], tmp[64], nonce_copy[12];
    uint32_t counter = 1;
    size_t off = 0;
    /* In-place unsealing writes plaintext over the wire buffer, whose first
     * twelve bytes ARE the nonce.  Copy it before the first output byte or
     * every keystream block after the first is generated from corrupted
     * nonce bytes (measured: exactly the first 64 bytes decrypted correctly). */
    memcpy(nonce_copy, nonce, 12);
    while (off < len) {
        size_t n = len - off < 64 ? len - off : 64, i;
        __nx_chacha_block(key, nonce_copy, counter++, stream);
        memcpy(tmp, src + off, n);
        for (i = 0; i < n; i++) dst[off + i] = (unsigned char)(tmp[i] ^ stream[i]);
        off += n;
    }
    memset(stream,0,sizeof(stream)); memset(tmp,0,sizeof(tmp));
}

static int __nx_cystr_decrypt_inplace(unsigned char *wire, size_t plainlen) {
    unsigned char key[32], mackey[32], mac[32], msg[sizeof(__nx_lit_mac) + 32];
    unsigned char domain[sizeof(__nx_lit_mac)];
    const unsigned char *tag;
    unsigned char diff = 0;
    size_t i;
    int ok = -1;
    if (__nx_cystr_key(key) != 0) return -1;
    __nx_cystr_lit((char *)domain, __nx_lit_mac, sizeof(__nx_lit_mac));
    memcpy(msg, domain, sizeof(__nx_lit_mac));
    memcpy(msg + sizeof(__nx_lit_mac), key, 32);
    __nx_sha256_once(msg, sizeof(msg), mackey);
    __nx_hmac_sha256(mackey, wire, 12 + plainlen, mac);
    tag = wire + 12 + plainlen;
    for (i = 0; i < 16; i++) diff |= (unsigned char)(mac[i] ^ tag[i]);
    if (!diff) {
        __nx_chacha_xor_overlap(key, wire, wire, wire + 12, plainlen);
        ok = 0;
    }
    memset(key,0,sizeof(key)); memset(mackey,0,sizeof(mackey)); memset(mac,0,sizeof(mac));
    memset(msg,0,sizeof(msg)); memset(domain,0,sizeof(domain));
    return ok;
}
'''
    for key, value in replacements.items():
        helper = helper.replace("@" + key + "@", value)
    return helper


def encrypt_cython_concat_tables(source: str, seed: bytes,
                                 rng: random.Random,
                                 *, build_key: bytes = None,
                                 kek_env=None) -> Tuple[str, int]:
    """Seal every Cython concatenated string table with AEAD."""
    del rng  # table nonces are deterministic per seed+plaintext; no RNG-order coupling
    matches = list(_CYTHON_CONCAT_TABLE.finditer(source))
    if not matches:
        return source, 0
    try:
        from obfuscator.chacha20 import aead_encrypt
    except ImportError:  # pragma: no cover
        from chacha20 import aead_encrypt  # type: ignore
    if build_key is None:
        build_key = _derive_key(seed, "cython-concat-table")
    build_key = bytes(build_key)
    if len(build_key) != 32:
        raise ValueError("cython table build key must be exactly 32 bytes")
    eff_key = build_key
    if kek_env:
        from obfuscator.string_crypto import _kek_derive, _read_env_shard
        eff_key = _kek_derive(build_key, _read_env_shard(str(kek_env)))
    replacements = []
    for index, m in enumerate(matches):
        raw = _unescape_c_concat(m.group('body'))
        if not raw:
            continue
        nonce = hashlib.sha256(
            bytes(seed) + b"/cython-table-nonce/" + index.to_bytes(4, "big")
            + hashlib.sha256(raw).digest()).digest()[:12]
        wire = aead_encrypt(eff_key, raw, nonce=nonce)
        indent = m.group('indent')
        name = m.group('name')
        replacement = (
            "%sstatic char %s[] = %s;\n"
            "%sif (__nx_cystr_decrypt_inplace((unsigned char *)%s, %d) != 0) {\n"
            "%s    PyErr_SetString(PyExc_ValueError, \"string KEK unavailable: this artefact requires the string-seal shard\");\n"
            "%s    return -1;\n"
            "%s}" % (
                indent, name, _c_escape(wire), indent, name, len(raw),
                indent, indent, indent))
        replacements.append((m.start(), m.end(), replacement))
    if not replacements:
        return source, 0
    new_source = source
    for start, end, replacement in reversed(replacements):
        new_source = new_source[:start] + replacement + new_source[end:]
    # The helper needs Python.h types and must not precede Python.h: system
    # headers included before it can change feature-test macro state (measured
    # with glibc/Python 3.13, where SSIZE_MAX disappeared under -std=c99).
    # Splice immediately after Python.h when present; the generic declaration
    # anchor is only a fallback for non-Cython fixtures.
    helper = _cython_table_helper_c(build_key, kek_env, seed)
    pyh = new_source.find('#include "Python.h"')
    if pyh >= 0:
        anchor = new_source.find('\n', pyh)
        anchor = len(new_source) if anchor < 0 else anchor + 1
    else:
        anchor = _declaration_anchor(new_source)
    return new_source[:anchor] + helper + "\n" + new_source[anchor:], len(replacements)


def encrypt_strings(source: str, seed: bytes,
                    rng: random.Random) -> Tuple[str, int]:
    """XOR-encrypt every `__pyx_k_*` array; emit a decrypt loop.

    Returns (new_source, count).  Count is 0 when the source has no
    Cython string table (e.g. it is not a Cython-generated file) -- the
    transform is skipped rather than misapplied.
    """
    matches = list(_CYX_STRING_DEF.finditer(source))
    if not matches:
        return source, 0
    key = _derive_key(seed, "c-string-enc")
    new_source = source
    count = 0
    entries = []  # (array_name, decrypted_len, encrypted_literal)
    for m in matches:
        name = m.group(1)
        raw = _unescape_c(m.group(2))
        if not raw:
            continue
        enc = bytes(b ^ key[i % len(key)] for i, b in enumerate(raw))
        entries.append((name, len(raw), _c_escape(enc), m.start(), m.end()))
        count += 1
    if count == 0:
        return source, 0
    # Replace each definition (bottom-up so offsets stay valid).
    for _name, _ln, literal, start, end in reversed(entries):
        new_source = new_source[:start] + (
            "static char %s[] = %s;" % (_name, literal)
        ) + new_source[end:]
    # Emit a decrypt function and call it before __Pyx_InitStrings.
    mkey = _c_escape(key)
    decrypt_fn = (
        "\n/* Build-time encrypted string literals (polymorphic, per-build key). */\n"
        "static const unsigned char __nx_str_key[] = %s;\n"
        "static void __nx_decrypt_strings(void) {\n" % mkey
    )
    for name, ln, _lit, _s, _e in entries:
        # The keystream index MUST match the encryption side exactly:
        # encryption XORs byte i with key[i % len(key)]. The decrypt loop
        # used to add a per-entry offset ((idx * 7) % len(key)) that
        # encryption never applied, so every array after the first
        # decrypted to garbage and the payload's strings were corrupted
        # at run time.
        decrypt_fn += (
            "    { for (int _i = 0; _i < %d; _i++) %s[_i] ^= "
            "__nx_str_key[_i %% %d]; }\n"
            % (ln, name, len(key))
        )
    decrypt_fn += "}\n"
    # Insert the decrypt function AFTER all __pyx_k definitions (it
    # references them by name, so the definitions must come first), and the
    # call right before __Pyx_InitStrings.  Find the last definition in the
    # NEW source (the offsets above are stale after the replacements).
    _last_arr = 0
    for m2 in _CYX_STRING_DEF.finditer(new_source):
        _last_arr = m2.end()
    new_source = new_source[:_last_arr] + "\n" + decrypt_fn + new_source[_last_arr:]
    call = "    __nx_decrypt_strings();\n"
    # The call must go INSIDE __Pyx_InitStrings' body, not before its
    # definition.  At file scope, `name();` is parsed as a DECLARATION
    # (implicit int), not a call -- gcc reported
    #   conflicting types for '__nx_decrypt_strings'; have 'int()'
    # because the call was at module level.
    # LA-338: bare-name find() hits the forward declaration
    # `static int __Pyx_InitStrings(void);` when one exists, and the
    # first later `{` then belongs to some unrelated function -- the
    # decrypt call landed in the wrong body while the real InitStrings
    # never ran it, leaving payload strings encrypted (or multiply-XORed
    # if the wrong body runs repeatedly).  Match the DEFINITION: the
    # name, its parameter list, then the opening brace -- a prototype
    # ends in ';' and can never match this shape.
    defm = re.search(
        re.escape(_CYX_STRING_TAB_INIT) + r"\s*\([^)]*\)\s*\{",
        new_source)
    if defm:
        brace = defm.end() - 1
        insert_at = brace + 1
        newline = "\n" if new_source[insert_at - 1] != "\n" else ""
        new_source = (new_source[:insert_at] + newline + call
                      + new_source[insert_at:])
    return new_source, count


# ── 2. opaque predicates ─────────────────────────────────────────────────

#: Match simple `if (cond)` lines in generated C.  Cython emits these with
#: consistent indentation; the match is deliberately narrow to avoid
#: wrapping something the transform cannot reason about.
_IF_LINE = re.compile(r"^(\s*)if\s*\((.+)\)\s*\{\s*$")


def _declaration_anchor(source: str) -> int:
    """Offset at which the generated declarations should be spliced in.

    ONE implementation for every pass that needs it, because the same bug was
    written three times::

        first_static = source.find("\\nstatic ")
        if first_static < 0:
            return source, 0        # <-- silent no-op

    ``str.find("\\nstatic ")`` returns **-1 when ``static`` is the very first
    token**, because there is no preceding newline. Measured 2026-11-19: a
    fixture starting with ``static int dummy = 0;`` yielded 0 opaque predicates
    and the pass reported success — the transform did nothing and said nothing.

    **FILE SCOPE ONLY.** The naive "first `static `" match lands inside Cython's
    own templates. Measured 2026-11-19 on a real 312 KB Cython translation unit:
    the first `static` is inside

        template <class T> struct __PYX_IS_UNSIGNED_IMPL {
            static const bool value = T(0) < T(-1);

    so splicing there put `static volatile int __nx_opa_N` INSIDE a struct body,
    the opaque-predicate declarations were truncated, gcc reported
    "'__nx_opa_2' undeclared" twenty times, and the native build produced
    nothing — silently falling back to bytecode. Two passes inserting at the
    same wrong anchor also split each other's declarations.

    So the anchor is now a line that starts at brace depth 0 with `static` and
    is NOT inside a template/struct. Falls back to before the first `#include`,
    then the top of the file. Always a valid offset, so no caller early-returns.
    """
    depth = 0
    offset = 0
    for line in source.splitlines(keepends=True):
        stripped = line.lstrip()
        if depth == 0 and stripped.startswith("static "):
            return offset
        if depth == 0 and stripped.startswith("#include"):
            return offset
        depth += line.count("{") - line.count("}")
        offset += len(line)
    return 0


#: Opaque-true expressions.
#:
#: CORRECTNESS (adversarial audit 2026-11-18): these must be TRUE for every
#: build, because each is AND-ed with a real condition -- a false predicate
#: skips real code. The previous forms were plain arithmetic over three
#: random operands, and the guard `(expr & 1) == 0` requires EVEN, so they
#: were false 48-76% of the time (measured over 2000 draws per form:
#: 52.1%, 47.9%, 75.9%). The docstring described a polynomial in an even
#: variable, but the emitter had dropped the variable.
#:
#: Each form below is an IDENTITY that holds for all integers, so correctness
#: does not depend on the operands at all -- only the textual shape varies
#: per build:
#:
#:   n*(n+1) is always even              -> ((n * (n+1)) & 1) == 0
#:   (2n+1)^2 - 1 == 4n(n+1), always /4  -> (((2n+1)*(2n+1) - 1) & 3) == 0
#:   n^2 - n == n(n-1), always even      -> ((n*n - n) & 1) == 0
_OPAQUE_CONSTS = [
    "(__nx_opa_1 * (__nx_opa_1 + 1)) & 1",          # product of consecutive ints
    "((2 * __nx_opa_2 + 1) * (2 * __nx_opa_2 + 1) - 1) & 3",
    "(__nx_opa_3 * __nx_opa_3 - __nx_opa_3) & 1",   # n(n-1)
]


def insert_opaque_predicates(source: str, seed: bytes,
                             rng: random.Random,
                             rate: float = 0.15) -> Tuple[str, int]:
    """Wrap selected `if` conditions with an always-true opaque expression.

    The expression `((x*x+3*x+7) & 1) == 0` is always true for even x and
    always false for odd x; by fixing x to an even constant the branch is
    deterministic but requires algebra to prove.  The real condition is
    AND-ed in so the semantics are unchanged.
    """
    lines = source.splitlines(keepends=True)
    a = rng.randrange(2, 1000) | 1  # odd
    b = rng.randrange(2, 1000)
    c = rng.randrange(2, 1000)
    # ANTI-FOLD (adversarial audit 2026-11-18): the operands used to be
    # `static const int` with constant initialisers. In C that is a
    # compile-time constant, so gcc -O3 folded the whole predicate away --
    # measured: `grep __nx_opa` in the emitted assembly returned 0, i.e. the
    # predicate cost nothing and bought nothing.
    #
    # They are now loaded through a `static volatile` slot, initialised once
    # at the start of main. A volatile read cannot be constant-folded, so the
    # expression survives optimisation and the analyst has to evaluate it.
    # The VALUES are still build-time constants (the predicate must be
    # deterministically true), but they no longer *look* like constants to
    # the optimiser.  They are unsigned deliberately: the mathematical
    # identities below are true modulo 2**32 for every input, and unsigned
    # wraparound makes that exact C behaviour rather than signed-overflow
    # undefined behaviour at wide inputs.
    decl = (
        "\n/* Opaque predicate operands (polymorphic, per build). */\n"
        "static volatile unsigned int __nx_opa_1 = %dU;\n"
        "static volatile unsigned int __nx_opa_2 = %dU;\n"
        "static volatile unsigned int __nx_opa_3 = %dU;\n"
        % (a, b, c)
    )
    # ANCHOR RESOLUTION — a shared helper, because this exact bug appeared
    # THREE times in this file (subset-sum, opaque predicates, and the dead-block
    # pass each had their own copy). Each used
    #
    #     first_static = source.find("\nstatic ")
    #     if first_static < 0: return source, 0
    #
    # which returns -1 when `static` sits at byte 0 — no preceding newline — and
    # the pass then silently emits NOTHING. Measured 2026-11-19: a fixture
    # beginning with `static int dummy` produced 0 opaque predicates, and the
    # transform reported success. Silent no-ops are the failure mode this
    # project keeps finding, so the anchor logic lives in one place now.
    insert_at = _declaration_anchor(source)
    count = 0
    out = []
    for i, line in enumerate(lines):
        m = _IF_LINE.match(line.rstrip("\n"))
        if m and rng.random() < rate and "goto" not in line:
            indent, cond = m.group(1), m.group(2)
            pred = rng.choice(_OPAQUE_CONSTS)
            # The forms already carry their own mask; AND the real condition
            # in so semantics are unchanged. A predicate that is FALSE here
            # would skip real code, which is why these are identities rather
            # than random arithmetic (see _OPAQUE_CONSTS).
            out.append(
                "%sif (((%s) == 0) && %s) {\n"
                % (indent, pred, cond)
            )
            count += 1
        else:
            out.append(line)
    if count == 0:
        return source, 0
    new_source = "".join(out)
    # Insert the declarations.
    new_source = new_source[:insert_at] + decl + new_source[insert_at:]
    return new_source, count


# ── 3. junk function injection ────────────────────────────────────────────

_JUNK_BODIES = [
    """static int {name}(int a, int b) {{
        unsigned acc = 0x{seed:x};
        for (int i = 0; i < 16; i++) {{
            acc = (acc * 0x9E3779B9 + (unsigned)(a * i + b)) & 0xFFFFFFFF;
            acc ^= acc >> 7;
        }}
        return (int)(acc & 0x7FFF);
    }}""",
    """static long {name}(const char *s, int n) {{
        long h = {seed}L;
        for (int i = 0; i < n && s[i]; i++) {{
            h = h * 31 + (long)s[i];
            h ^= h >> 13;
        }}
        return h;
    }}""",
    """static void {name}(unsigned char *buf, int len) {{
        unsigned state = 0x{seed:x};
        for (int i = 0; i < len; i++) {{
            state = state * 1103515245 + 12345;
            buf[i] = (unsigned char)((state >> 16) & 0xFF);
        }}
    }}""",
]

_JUNK_NAMES = [
    "_nx_verify_stamp", "_nx_resolve_shard", "_nx_rotate_key",
    "_nx_pack_header", "_nx_fold_digest", "_nx_scan_block",
    "_nx_route_table", "_nx_sync_state",
]


def inject_junk_functions(source: str, seed: bytes,
                          rng: random.Random,
                          count: int = 3) -> Tuple[str, int]:
    """Inject static C functions that look real but are never called.

    Ghidra/IDA will list them alongside the real code; the analyst must
    reverse each one to confirm it is dead.
    """
    bodies = []
    digest = hashlib.sha256(seed).digest()
    # NAMES MUST BE UNIQUE PER BUILD (measured 2026-11-20 on the ubuntu
    # runner). `rng.choice(_JUNK_NAMES) + _%02x` could draw the SAME name
    # twice -- only 8 base names, 3 draws -- while each body comes from a
    # different `_JUNK_BODIES[i]`. Two bodies under one name is a real C
    # error:
    #
    #   payload.c:654:13: error: conflicting types for '_nx_sync_state_ef';
    #   have 'long int(const char *, int)'
    #
    # which gcc 11 treats as fatal. Retry until unique, with a
    # disambiguating suffix if the pool is exhausted rather than reusing.
    _used_names = set()
    for i in range(min(count, len(_JUNK_BODIES))):
        name = rng.choice(_JUNK_NAMES) + "_%02x" % digest[i]
        for _attempt in range(len(_JUNK_NAMES) * 4):
            if name not in _used_names:
                break
            name = "%s_%02x_%d" % (rng.choice(_JUNK_NAMES), digest[i], i)
        _used_names.add(name)
        body = _JUNK_BODIES[i % len(_JUNK_BODIES)].format(
            name=name,
            seed=int.from_bytes(digest[i * 4:i * 4 + 4], "big"),
        )
        bodies.append(body)
    if not bodies:
        return source, 0
    # KEEP THEM REACHABLE (adversarial audit 2026-11-18): a `static` function
    # that is never called is deleted by -O3/-flto, so the shipped .so
    # contained NONE of the injected junk (measured: `_nx_verify_stamp` and
    # friends absent from the artefact). They are now referenced from a
    # `volatile` table the linker cannot prove unused, so they survive
    # optimisation and appear in the disassembly -- which is the whole point:
    # an analyst has to reverse each one to prove it is dead.
    kept = []
    for body in bodies:
        m = re.search(r"static\s+\w+[\s\*]+(\w+)\s*\(", body)
        if m:
            kept.append(m.group(1))
    ref_table = ""
    if kept:
        # ONE LINE, deliberately: the dead-block and opaque-predicate passes
        # look for lines that are just `{` and will inject a `{ ... }` block
        # inside a multi-line initialiser, producing invalid C (caught by
        # test_full_transform_produces_valid_c during the 2026-11-18 audit).
        _entries = ", ".join("(void *)&%s" % k for k in kept)
        ref_table = (
            "\n/* volatile reference table: keeps the helpers in the binary */\n"
            "static void *const volatile __nx_junk_refs[] = {%s};\n" % _entries)
    block = ("\n/* Build-time injected helpers (polymorphic). */\n"
             + "\n\n".join(bodies) + ref_table + "\n")
    # LA-340: delegate to the shared depth-0 anchor -- the naive
    # find newline-static misses byte-zero declarations, lands inside
    # template/struct bodies, and silently no-oped when absent.
    insert_at = _declaration_anchor(source)
    return source[:insert_at] + block + source[insert_at:], len(bodies)


# ── 4. identifier shuffling ───────────────────────────────────────────────

_LOCAL_DECL = re.compile(r"\bint\s+(locals_\d+)\s*=")


def shuffle_locals(source: str, seed: bytes,
                   rng: random.Random) -> Tuple[str, int]:
    """Rename Cython's numbered local declarations to per-build names.

    Cython emits `int locals_N = ...` for some locals.  Renaming them to
    per-build names breaks pattern matching across builds.
    """
    names = {}
    count = 0
    for m in _LOCAL_DECL.finditer(source):
        old = m.group(1)
        if old not in names:
            suffix = hashlib.sha256(
                seed + old.encode()).hexdigest()[:6]
            names[old] = "locals_%s" % suffix
            count += 1
    if not names:
        return source, 0
    new_source = source
    for old, new in names.items():
        new_source = re.sub(r"\b%s\b" % re.escape(old), new, new_source)
    return new_source, count


# ── 5. function outlining (dead computation blocks inside functions) ────

#: Self-contained C computation blocks that look like real work.
_DEAD_BLOCKS = [
    """{{
        unsigned _nx_out_{n} = 0x{init:x};
        for (int _i = 0; _i < {n2}; _i++) {{
            _nx_out_{n} = (_nx_out_{n} * 31 + (unsigned)_i) & 0x7FFFFFFF;
            _nx_out_{n} ^= _nx_out_{n} >> 5;
        }}
        (void)_nx_out_{n};
    }}""",
    """{{
        char _nx_buf_{n}[32];
        int _nx_len_{n} = 0;
        unsigned _nx_h_{n} = {init};
        for (int _i = 0; _i < {n2}; _i++) {{
            _nx_buf_{n}[_nx_len_{n}++] = (char)((_nx_h_{n} >> (_i % 8)) & 0xFF);
            _nx_h_{n} = _nx_h_{n} * 6364136223846793005LL + 1;
        }}
        (void)_nx_len_{n};
    }}""",
    """{{
        long _nx_acc_{n} = {init}L;
        long _nx_tmp_{n} = 0;
        for (int _i = 0; _i < {n2}; _i++) {{
            _nx_tmp_{n} = (_nx_acc_{n} ^ (_nx_acc_{n} >> 3)) + _i;
            _nx_acc_{n} = (_nx_acc_{n} + _nx_tmp_{n}) & 0x00FFFFFF;
        }}
        (void)_nx_tmp_{n};
    }}""",
]




def scan_c_structure(source: str) -> list:
    """Lexer-lite structural scan of C source, one record per line.

    The dead-block pass used naive line heuristics: count `{`/`}` per line,
    inject after lines ending in `{`.  That is blind to three things that
    actually decide whether a position is a statement position:

    1. COMMENTS.  Cython emits a metadata block comment at the head of every
       file containing JSON-ish lines ending in `{` ("distutils": {).  The
       naive scan treated them as block openings at depth 1-2 and injected
       real code INTO THE COMMENT, producing file-scope garbage:
       `expected identifier or '(' before '{'` at line 7.  Measured 2026-11-28:
       34 of 60 seeds produced uncompilable C on a real payload.
    2. STRINGS/CHARS.  Braces inside literals desync the naive depth counter.
    3. INITIALISERS.  `= {` opens an initialiser, not a compound statement;
       a block spliced inside is invalid C.

    Per line the scan records:
      injectable -- the line ends with a `{` that opens a function body or
                    compound statement, at function depth 1-2, with no open
                    paren/bracket/initialiser/aggregate/comment/string state
      depth      -- function/compound nesting depth at end of line
    """
    records = []
    NORMAL, IN_STR, IN_CHAR, IN_LCOMMENT, IN_BCOMMENT = range(5)
    state = NORMAL
    escape = False
    paren = 0
    bracket = 0
    stack = []           # kinds: func, compound, init, agg, unknown
    pending = ""         # significant code since last statement boundary
    line_start_state = NORMAL
    cur = []

    def classify(brace_pending: str) -> str:
        p = brace_pending.strip()
        if not stack and p.endswith(")") and "(" in p:
            return "func"
        if re.search(r"\b(?:enum|struct|union)\b[^;{}()]*$", p):
            return "agg"
        if "=" in p:
            return "init"
        if not p or p.endswith(")") or re.search(
                r"\b(?:else|do|try)\s*$", p):
            return "compound"
        if not stack:
            return "unknown"
        return "compound"

    def end_line():
        func_depth = sum(1 for k in stack if k in ("func", "compound"))
        bad = (paren > 0 or bracket > 0
               or any(k in ("init", "agg", "unknown") for k in stack)
               or state != NORMAL or line_start_state != NORMAL)
        text = "".join(cur)
        stripped = text.strip()
        injectable = (not bad and stripped.endswith("{")
                      and stack and stack[-1] in ("func", "compound")
                      and 1 <= func_depth <= 2)
        records.append({"injectable": injectable, "depth": func_depth,
                        "opens": stripped.count("{") - stripped.count("}")})
        cur.clear()

    i = 0
    n = len(source)
    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if ch == "\n":
            end_line()
            if state == IN_LCOMMENT:
                state = NORMAL
            line_start_state = state
            pending = pending if state == NORMAL or state == IN_BCOMMENT else pending
            i += 1
            continue
        if state == NORMAL:
            if ch == "/" and nxt == "/":
                state = IN_LCOMMENT; i += 2; continue
            if ch == "/" and nxt == "*":
                state = IN_BCOMMENT; i += 2; continue
            if ch == '"':
                state = IN_STR; escape = False; cur.append(ch); i += 1; continue
            if ch == "'":
                state = IN_CHAR; escape = False; cur.append(ch); i += 1; continue
            if ch == "(":
                paren += 1
                pending += ch
            elif ch == ")":
                paren = max(0, paren - 1)
                pending += ch
            elif ch == "[":
                bracket += 1
            elif ch == "]":
                bracket = max(0, bracket - 1)
            elif ch == "{":
                stack.append(classify(pending))
                pending = ""
            elif ch == "}":
                if stack:
                    stack.pop()
                pending = ""
            elif ch == ";":
                pending = ""
            elif not ch.isspace():
                pending += ch
            cur.append(ch)
        elif state == IN_STR:
            cur.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                state = NORMAL
        elif state == IN_CHAR:
            cur.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == "'":
                state = NORMAL
        elif state == IN_LCOMMENT:
            pass
        elif state == IN_BCOMMENT:
            if ch == "*" and nxt == "/":
                state = NORMAL; i += 2; continue
        i += 1
    if cur:
        end_line()
    return records


def insert_dead_blocks(source: str, seed: bytes,
                       rng: random.Random,
                       rate: float = 0.3) -> Tuple[str, int]:
    """Insert self-contained computation blocks inside large function bodies.

    These blocks look like real work but compute nothing that feeds into the
    payload.  They make function boundaries and real block boundaries harder
    to distinguish, which is the "function outlining" / "interprocedural
    obfuscation" goal.
    """
    digest = hashlib.sha256(seed).digest()
    lines = source.splitlines(keepends=True)
    inserted = 0
    out = []
    block_idx = 0
    # Structural scan (see scan_c_structure): the naive line scan this
    # replaced was blind to comments, string literals and initialisers, and
    # injected blocks into Cython's metadata header comment -- 34 of 60
    # seeds produced uncompilable C on a real payload (measured 2026-11-28).
    records = scan_c_structure(source)
    for line, rec in zip(lines, records):
        out.append(line)
        if rec["injectable"] and rng.random() < rate \
                and block_idx < len(_DEAD_BLOCKS):
            depth = rec["depth"]
            init = int.from_bytes(digest[block_idx * 4:block_idx * 4 + 4], "big")
            n = block_idx + 1
            block = _DEAD_BLOCKS[block_idx % len(_DEAD_BLOCKS)].format(
                n=n, n2=n * 3 + 5, init=init)
            indent = "    " * depth
            out.append("\n" + indent + "/* build-time computation block */\n")
            for bl in block.splitlines():
                out.append(indent + bl.strip() + "\n")
            out.append("\n")
            block_idx += 1
            inserted += 1
    if inserted == 0:
        return source, 0
    return "".join(out), inserted


# ── 6. NP-hard subset-sum opaque predicates ──────────────────────────────

#: Instance width. §6 measurement 2026-11-19 raised this from 6..8.
#:
#: At n=8 the lattice is 256 subsets and 200/200 generated instances fell in
#: under 0.0002 s. The "NP-hard" label describes the problem CLASS; the review's
#: point is that it says nothing about a generated INSTANCE, and at n=8 the
#: instance was trivial.
#:
#: Raising n alone is not enough, and the measurement says why: the verifier
#: here is a pseudo-polynomial DP over the target, so its cost is O(n*sum),
#: not exponential in n — n=256 verified in 0.96 s. What makes the instance
#: expensive for an ATTACKER is the MITM/enumeration view (2**(n/2)), which is
#: why the values are also widened below.
SS_WIDTH = 48

#: Values are drawn from a 40-bit range instead of 1..999. With 10-bit values
#: the DP target stays small and filling the table is cheap; with 40-bit values
#: a meet-in-the-middle split costs 2**(n/2) and the DP-over-target is no
#: longer a shortcut. Measured MITM: n=32 solved in 0.05 s, n=40 in 1.27 s,
#: n=48 exceeded a 5 s budget.
SS_VALUE_BITS = 40


def generate_subset_sum_instance(seed: bytes, n: int = SS_WIDTH) -> dict:
    """Generate a random subset-sum instance with a KNOWN solution.

    At build time we construct the instance so the answer is deterministic.

    MEASURED 2026-11-19, and the first measurement REFUTED the previous
    defaults. At ``n=8`` with values in 1..999 the lattice was 256 subsets and
    200/200 instances fell in under 0.0002 s by enumeration. Two changes
    followed, each driven by a number rather than by intuition:

      * ``n`` raised to SS_WIDTH (48): the attacker's MITM split costs
        2**(n/2). Measured n=32 solved in 0.05 s, n=40 in 1.27 s, n=48
        exceeded a 5 s budget.
      * values widened to 40 bits (SS_VALUE_BITS): with 10-bit values the
        verifier's pseudo-polynomial DP over the target is cheap to fill, and
        an analyst would simply choose it. Wide values make the DP target range
        large and the MITM view the cheaper attack.

    The verifier no longer uses a DP at all (see _SS_CHECK_FN) — a DP sized for
    a 40-bit target is not emittable, and reproducing the check is not the
    analyst's only route anyway.

    Verify the current numbers with ``pydeobsbench/transform_solvers.py``.
    Numbers: docs/research/pydeobsbench-2026-11-18.md §5k.
    """
    # DETERMINISTIC FIXTURE, not cryptographic randomness. The instance must be
    # identical across rebuilds of the same seed, or reproducible-build checks
    # fail; and it protects no secret -- the arrays are emitted into the C in
    # plaintext by design. `random` is correct here precisely because it is
    # reproducible. A CSPRNG would break reproducibility and buy nothing: an
    # analyst reads the values, they are not hidden from anyone with the
    # artefact.
    rng = random.Random(int.from_bytes(
        hashlib.sha256(seed).digest()[:8], "big"))
    values = [rng.randrange(1, 1 << SS_VALUE_BITS) for _ in range(n)]
    solution_mask = rng.getrandbits(n)
    target = sum(v for i, v in enumerate(values) if solution_mask & (1 << i))
    if target == 0:
        target = values[0]
    return {"set": values, "target": target, "mask": solution_mask}


_SS_CHECK_FN = """
/* memset needs <string.h>: C99 rejects implicit declarations, and Cython's
   generated C does not always include it, so the transformed file failed to
   compile for those payloads (found by the 2026-11-17 final audit). */
#include <string.h>

/* Meet-in-the-middle subset-sum check.
 *
 * The previous version was a DP table sized from the target. That
 * worked only because the target was small (values 1..999, so target <= 7992).
 * §6 measurement 2026-11-19 widened the values to {value_bits} bits precisely so
 * the DP stops being an option -- a table over a 2^44 target is not emittable.
 * So the verifier now enumerates the low half (2^(n/2) = {half_subsets} sums),
 * sorts them, and for each high-half sum binary-searches for the complement.
 *
 * Note what this does NOT claim: the answer is still 1, and an analyst reading
 * the emitted arrays can compute it at build time without solving anything.
 * The table is a plausible construct of measurable SIZE, and the honest
 * description is obfuscation volume -- see the §5k measurement. Making the
 * predicate genuinely undecidable without solving would require the target (or
 * the set) to depend on runtime state, which is a different transform.
 *
 * BUDGET: an earlier draft sized this array at 2^24 unsigned long longs = 128 MB
 * as a STATIC object, which would have inflated every binary that linked it and
 * made touching it a first-page-fault stall. The half width is capped at
 * {half} (2^{half} = {half_subsets} sums, {table_kb} KiB on the HEAP) and the
 * table is allocated per call and freed, so a payload that never reaches the
 * predicate pays nothing.
 */
#define __NX_SS_HALF {half}
#include <stdlib.h>

static int __nx_ss_check(const unsigned long long *set, int n,
                         unsigned long long target) {{
    int h = n / 2;
    unsigned int nlow = 1u << h;
    unsigned long long *sums =
        (unsigned long long *)malloc((size_t)nlow * sizeof(unsigned long long));
    /* LA-342: the predicate is ANDed into real branch conditions, so
       returning 0 here made memory pressure skip real code -- an opaque
       predicate must be true under ALL runtime conditions.  When the
       table cannot be allocated the check cannot run; the only result
       consistent with the invariant is true. */
    if (!sums) return 1;
    for (unsigned int m = 0; m < nlow; m++) {{
        unsigned long long s = 0;
        for (int i = 0; i < h; i++) {{
            if (m & (1u << i)) s += set[i];
        }}
        sums[m] = s;
    }}
    /* Insertion sort is O(nlow^2) -- fine at 2^12, hopeless at 2^24. Use a
       heap sort so the cost stays n*log n regardless of the half width. */
    {{
        unsigned int start = nlow / 2, end = nlow;
        while (end > 1) {{
            if (start > 0) start--;
            else {{ end--; if (end == 0) break;
                   unsigned long long t = sums[0]; sums[0] = sums[end]; sums[end] = t; }}
            unsigned int root = start;
            while (2 * root + 1 < end) {{
                unsigned int child = 2 * root + 1;
                if (child + 1 < end && sums[child] < sums[child + 1]) child++;
                if (sums[root] < sums[child]) {{
                    unsigned long long t = sums[root];
                    sums[root] = sums[child]; sums[child] = t;
                    root = child;
                }} else break;
            }}
        }}
    }}
    int hh = n - h;
    unsigned int nhigh = 1u << hh;
    int found = 0;
    for (unsigned int m = 0; m < nhigh && !found; m++) {{
        unsigned long long s = 0;
        for (int i = 0; i < hh; i++) {{
            if (m & (1u << i)) s += set[h + i];
        }}
        if (s > target) continue;
        unsigned long long want = target - s;
        unsigned int lo = 0, hi = nlow;
        while (lo < hi) {{
            unsigned int mid = lo + (hi - lo) / 2;
            if (sums[mid] < want) lo = mid + 1;
            else hi = mid;
        }}
        if (lo < nlow && sums[lo] == want) found = 1;
    }}
    free(sums);
    return found;
}}
"""


def insert_subset_sum_predicates(source: str, seed: bytes,
                                 rng: random.Random,
                                 count: int = 3) -> Tuple[str, int]:
    """Insert NP-hard subset-sum opaque predicates.

    Each predicate constructs a random subset-sum instance at build time.
    The C code verifies the sum at run time.
    """
    if count < 1:
        return source, 0
    # Line audit LA-341: decide WHICH branches get wrapped before generating
    # any instance, and emit exactly the predicates that guard real branches.
    # The old order generated `count` instances unconditionally and then
    # wrapped each `if` only with probability 0.2 -- for small inputs zero
    # branches were wrapped, yet the dead helper arrays were still emitted
    # and `ss_predicates`/`transforms_applied` still recorded subset-sum(3),
    # inflating the evidence with protection nothing uses.
    lines = source.splitlines(keepends=True)
    eligible = [i for i, line in enumerate(lines)
                if _IF_LINE.match(line.strip())]
    if not eligible:
        # No branch exists to guard: emitting helpers would be pure dead
        # code AND false accounting.  Emit nothing, claim nothing.
        return source, 0
    chosen = [i for i in eligible if rng.random() < 0.2][:count]
    if not chosen:
        # The pass is explicitly enabled and branches exist: guarantee at
        # least one wrap so every emitted predicate is load-bearing.
        chosen = [rng.choice(eligible)]
    n_applied = len(chosen)
    chosen_set = set(chosen)
    # The verifier is now meet-in-the-middle (see _SS_CHECK_FN), so there is no
    # DP table to size and no target bound to stay under. The old 4096/7992
    # hazard -- a target above the table returned 0 and SILENTLY SKIPPED REAL
    # CODE in ~0.7% of builds -- cannot recur, because no array is indexed by
    # the target.
    functions = []
    predicates = []
    instances = []
    for i in range(n_applied):
        inst = generate_subset_sum_instance(
            seed + b"ss" + i.to_bytes(4, "big"), n=SS_WIDTH + i)
        instances.append(inst)
    half = max(1, SS_WIDTH // 2)
    check_fn_body = _SS_CHECK_FN.format(
        half=half, half_subsets=1 << half, value_bits=SS_VALUE_BITS,
        table_kb=((1 << half) * 8) // 1024)
    for i, inst in enumerate(instances):
        arr_name = "__nx_ss_set_%02d" % (i,)
        set_vals = ", ".join("%dULL" % v for v in inst["set"])
        # `__nx_gen` marks every line this pass emits, so a later pass can
        # skip the whole block by marker instead of re-deriving scope from
        # the text. A per-line `static` test was not enough (audit
        # 2026-11-18): MBA still rewrote `..._n = N;` and gcc rejected the
        # result with "initializer element is not constant".
        functions.append(
            "static const unsigned long long %s[] = {%s}; /* __nx_gen */\n"
            "static const int %s_n = %d; /* __nx_gen */\n"
            "static const unsigned long long %s_target = %dULL; /* __nx_gen */\n"
            % (arr_name, set_vals,
               arr_name, len(inst["set"]),
               arr_name, inst["target"])
        )
        # NOTE on the answer being compile-time known: `check(...) == 1` is a
        # constant true for anyone who reads the emitted arrays. That is the
        # transform's real property and §5k records it as such -- it is NOT a
        # solver-hard predicate. The width changes below raise the cost of
        # REPRODUCING the check, which is a different thing from hiding the
        # answer, and the report says so rather than overclaiming again.
        pred = rng.choice([
            "__nx_ss_check({arr}, {arr}_n, {arr}_target) == 1",
            "__nx_ss_check({arr}, {arr}_n, {arr}_target) != 0",
        ]).format(arr=arr_name)
        predicates.append(pred)
    # Where to insert the helper block. Cython output always begins with
    # `static` declarations, so that was the old anchor -- but a hand-written or
    # minimal C file has none, and the pass then returned (source, 0), silently
    # doing nothing. Measured while wiring §6: a 341-byte fixture with no
    # `static` yielded 0 predicates. Fall back to just before the first
    # `#include`, then to the top of the file.
    # LA-340: the hand-rolled fallback still anchored on the naive
    # first-static match (struct-body hazard).  Shared helper.
    insert_at = _declaration_anchor(source)
    block = ("\n/* NP-hard subset-sum opaque predicates (polymorphic, per build). */\n"
             + check_fn_body + "\n"
             + "\n".join(functions) + "\n")
    out = []
    pred_idx = 0
    for line_idx, line in enumerate(lines):
        if line_idx in chosen_set:
            m = _IF_LINE.match(line.strip())
            indent = m.group(1)
            cond = m.group(2)
            pred = predicates[pred_idx]
            out.append("%sif ((%s) && (%s)) {\n" % (indent, pred, cond))
            pred_idx += 1
        else:
            out.append(line)
    new_source = "".join(out)
    new_source = new_source[:insert_at] + block + new_source[insert_at:]
    # The count is the number of branches actually wrapped -- which by
    # construction equals the number of helper predicates emitted.  No
    # dead helpers, no inflated accounting (LA-341).
    return new_source, n_applied


# ── 7. Multi-round polymorphic MBA substitution ──────────────────────────

_MBA_ADD_POOL = [
    "((%s) ^ (%s)) + 2 * ((%s) & (%s))",
    "((%s) | (%s)) + ((%s) & (%s))",
]


def _mba_split(value: int, rng: random.Random) -> tuple:
    """Split a value into two random parts that sum to the value."""
    a = rng.randrange(0, value + 1) if value > 0 else rng.randrange(value, 1)
    b = value - a
    return a, b


#: slot index -> the value that slot must hold for the emitted expression
#: to be exact. Filled per substitution, declared by the caller.
_mba_slot_values = {}


def _mba_substitute_constant(value: int, rng: random.Random,
                            rounds: int = 3) -> str:
    """Replace an integer constant with a genuinely NESTED MBA expression.

    Adversarial audit 2026-11-18 found two defects in the old version:

    1. It was not multi-round -- each iteration REPLACED `expr`, so
       rounds=1,2,3,5 all produced the same ~30-char shape.
    2. Its operands were concrete constants, so gcc -O3 folded the result
       and any evaluator read the value directly.

    The identity is exact for any non-negative x, y:

        x + y  ==  (x ^ y) + 2 * (x & y)

    Each round splits the REMAINDER and wraps the accumulated expression, so
    the whole thing still equals `value` while depth grows with `rounds`.

    This function emits pure constants (no C identifiers) so it is testable
    standalone; `substitute_constants_mba` swaps one constant per round for a
    `volatile` slot when it writes the C, which is what stops gcc folding it.
    """
    if value == 0:
        return "0"
    sign = "-" if value < 0 else ""
    total = abs(value)
    expr = "0"
    acc = 0
    for r in range(rounds):
        remaining = total - acc
        if r == rounds - 1:
            step = remaining
        else:
            # leave at least 1 for the final round so EVERY round nests
            step = rng.randrange(1, remaining) if remaining > 1 else 0
        if step <= 0:
            # nothing left: still wrap once, exactly, so depth grows
            k = max(1, acc)
            x, y = _mba_split(k, rng)
            piece = "((%d) ^ (%d)) + 2 * ((%d) & (%d))" % (x, y, x, y)
            expr = "((%s) ^ (%s)) + 2 * ((%s) & (%s)) - (%s)" % (
                expr, piece, expr, piece, piece)
            continue
        x, y = _mba_split(step, rng)
        piece = "((%d) ^ (%d)) + 2 * ((%d) & (%d))" % (x, y, x, y)
        if acc == 0:
            expr = piece
        else:
            expr = "((%s) ^ (%s)) + 2 * ((%s) & (%s))" % (
                expr, piece, expr, piece)
        acc += step
    if acc != total:
        return str(value)
    if sign:
        return "(-(%s))" % expr
    return expr



def substitute_constants_mba(source: str, seed: bytes,
                             rng: random.Random,
                             rounds: int = 3,
                             rate: float = 1.0) -> Tuple[str, int]:
    """Replace integer constants with multi-round MBA expressions.

    ANTI-FOLD (adversarial audit 2026-11-18): the old version emitted a pure
    constant expression, which gcc -O3 folded away. Here one operand per
    identity is a `static volatile` slot written with the SAME numeric value
    as the literal it replaces. The identity

        x + y == (x ^ y) + 2 * (x & y)

    is exact for every y, so the substituted expression still evaluates to the
    original constant -- but the optimiser cannot see the slot as a constant,
    so the expression survives to the binary.

    MEASURED 2026-11-19, corrected end-to-end on 2026-12-07 (LA-1592) — and
    this is the part the docstring used to imply otherwise. Surviving the
    COMPILER is not surviving an ANALYST. With the slots left free, z3 shows
    the expression is genuinely slot-dependent; that narrow fact only means
    it is not a constant expression. The emitted artifact, however, initializes
    every slot in plaintext. In the unstripped ELF produced by the adversarial
    harness those initializers are recoverable from the symbolized data
    section, and substituting them lets z3 collapse the concrete expression to
    the original constant in roughly 0.07 s. So the accurate claim remains
    narrow: this can defeat constant folding at -O3, but it is NOT
    computationally hard and is not artifact-resistance evidence. Extraction
    evidence is itself bounded to the measured unstripped ELF shape; stripped
    or packed binaries are outside that channel, not proof of protection.
    Re-measure with ``pydeobsbench/transform_solvers.py``.
    """
    # STRUCTURAL guard (audit 2026-11-18): a per-line `static` test is
    # fragile -- it has to re-derive "am I inside a declaration" from the
    # text around the match, and it got that wrong on the subset-sum lines
    # this same pass emits (`static const int __nx_ss_set_02_n = 7;`), which
    # produced `initializer element is not constant` at gcc. Instead, skip
    # every match that sits at FILE SCOPE (brace depth 0): only a
    # function-local initialiser may be replaced, and a file-scope one is
    # exactly the constant-expression case C forbids.
    _CONST_ASSIGN = re.compile(r"=\s*(-?\d+)\s*;")
    chosen = []
    # brace depth tracked incrementally: finditer yields matches in
    # ascending order, so advancing a running counter over the segment
    # since the previous match yields exactly the prefix count — the
    # per-match `source[:m.start()].count()` it replaces was quadratic
    # on multi-MB payloads (hours of allocator churn; measured 2026-12-04
    # on a 76 MB payload).
    depth = 0
    scanned = 0
    # LA-339: the scan is a plain regex with no lexer, so integer-looking
    # text INSIDE string literals, char literals and comments was being
    # MBA-substituted -- silently corrupting runtime string contents
    # while cc -fsyntax-only still passed.  Build a one-pass mask of
    # positions inside strings/chars/comments and skip matches there.
    def _string_comment_mask(s):
        mask = bytearray(len(s))
        i, n = 0, len(s)
        state = 0  # 0=code 1=string 2=char 3=line-comment 4=block-comment
        while i < n:
            c = s[i]
            if state == 0:
                if c == '"':
                    state = 1
                elif c == "'":
                    state = 2
                elif c == '/' and i + 1 < n and s[i+1] == '/':
                    state = 3
                elif c == '/' and i + 1 < n and s[i+1] == '*':
                    state = 4
                i += 1
                continue
            mask[i] = 1
            if state == 1:
                if c == '\\':
                    if i + 1 < n:
                        mask[i+1] = 1
                    i += 2
                    continue
                if c == '"':
                    state = 0
            elif state == 2:
                if c == '\\':
                    if i + 1 < n:
                        mask[i+1] = 1
                    i += 2
                    continue
                if c == "'":
                    state = 0
            elif state == 3:
                if c == '\n':
                    state = 0
                    i += 1
                    continue
            elif state == 4:
                if c == '*' and i + 1 < n and s[i+1] == '/':
                    mask[i+1] = 1
                    state = 0
                    i += 2
                    continue
            i += 1
        return mask
    _sc_mask = _string_comment_mask(source)
    for m in _CONST_ASSIGN.finditer(source):
        if m.start() < len(_sc_mask) and _sc_mask[m.start()]:
            continue  # inside a string/char/comment: never rewrite text
        seg = source[scanned:m.start()]
        depth += seg.count("{") - seg.count("}")
        scanned = m.start()
        if depth <= 0:
            continue  # file scope: C requires a constant expression here
        # NEVER substitute inside a control-flow header. The subset-sum
        # helper's DP loop is `for (int j = 4095; j >= (int)v; j--)`; MBA-ing
        # the 4095 produced a 400-char expression as a loop bound, which
        # broke the DP table AND made the file's brace count look unbalanced
        # (the expression is long enough that the guard then mis-read the
        # file scope). A loop bound must stay a plain integer.
        line_start = source.rfind("\n", 0, m.start()) + 1
        line = source[line_start:source.find("\n", m.start())]
        if re.match(r"\s*(for|while|switch|if)\s*\(", line):
            continue
        # ...and never inside a function DECLARATION (parameter default)
        if re.search(r"\bstatic\b", line):
            continue
        # generated blocks are off-limits: their initialisers must stay
        # constant expressions, and they are OUR text, not the payload's
        if "__nx_gen" in line:
            continue
        value = int(m.group(1))
        if abs(value) < 2 or abs(value) > 100000:
            continue
        if rng.random() >= rate:
            continue
        # NEVER substitute inside a `static const` initialiser: C requires a
        # constant expression there, and a volatile read is not one
        # (error: "initializer element is not constant"). The substituted
        # text would also break every `static const unsigned ..._n = N;`
        # the subset-sum pass emits -- exactly what happened when the
        # volatile promotion first landed.
        line_start = source.rfind("\n", 0, m.start()) + 1
        line = source[line_start:source.find("\n", m.start())]
        # Only touch FUNCTION-LOCAL initialisers.  A file-scope initialiser
        # must be a constant expression, and a volatile read is not one
        # ("initializer element is not constant"). That rule excludes every
        # `static const ... = N;` AND the `static volatile` slots this very
        # pass and the opaque-predicate pass emit -- substituting those broke
        # compilation in two separate ways during this audit.
        if re.search(r"\bstatic\b", line):
            continue
        if not line[:1].isspace():
            continue
        if re.search(r"\[\s*\d+\s*\]", line):
            continue
        # Record the POSITION, not just the value: replacing by
        # `str.replace("= N;", ..., 1)` hits the FIRST occurrence anywhere in
        # the file, which is often a `static const` line rather than the
        # function-local one the guard just approved. That is how MBA kept
        # reaching the subset-sum initialisers (audit 2026-11-18).
        chosen.append((m.start(), len(m.group(0)), value))
    if not chosen:
        return source, 0

    # A slot must hold the EXACT operand its identity substitutes for. Each
    # identity in the nesting uses a different `y`, so each needs its OWN
    # slot: one slot per (value, round). Sharing one slot per value was the
    # bug that turned 100 into 3811 mid-development.
    slots = []
    count = 0
    # Single-pass splice: per-constant `out[:pos] + seg + out[pos+span:]`
    # rebuilds the whole file once per substitution — quadratic on
    # multi-MB payloads (same 2026-12-04 measurement). Expressions are
    # generated in the SAME descending-position order so rng consumption
    # and slot ordering are bit-identical to the quadratic version, then
    # assembled in ascending order in one concatenation.
    pieces = []
    for pos, span, value in sorted(chosen, key=lambda t: -t[0]):
        expr = _mba_expression_with_slot(abs(value), rng, rounds, slots)
        if value < 0:
            expr = "(-(%s))" % expr
        segment = source[pos:pos + span]
        # replace only the integer inside this exact span
        new_seg = re.sub(r"-?\d+", "(%s)" % expr, segment, count=1)
        pieces.append((pos, span, new_seg))
        count += 1
    pieces.sort(key=lambda t: t[0])
    parts = []
    cursor = 0
    for pos, span, new_seg in pieces:
        parts.append(source[cursor:pos])
        parts.append(new_seg)
        cursor = pos + span
    parts.append(source[cursor:])
    new_source = "".join(parts)
    if count == 0:
        return source, 0
    decl = ("\n/* MBA runtime slots (volatile: not constant-foldable). */\n"
            + "\n".join("static volatile int __nx_mba_%d = %d;" % (i, v)
                        for i, v in slots) + "\n")
    # LA-340: naive anchor could land inside a struct body, and the
    # fallback spliced file-intended slots after the first newline --
    # potentially inside a function, outside later substitution scope.
    at = _declaration_anchor(new_source)
    new_source = new_source[:at] + decl + new_source[at:]
    return new_source, count


def _mba_expression_with_slot(value: int, rng: random.Random,
                              rounds: int, slots: list) -> str:
    """Nested MBA expression equal to `value`.

    For each identity it appends the volatile slot that must hold that
    identity's `y`, so the caller can declare every slot with the value its
    arithmetic depends on.
    """
    total = value
    expr = "0"
    acc = 0
    for r in range(rounds):
        remaining = total - acc
        if r == rounds - 1:
            step = remaining
        else:
            step = rng.randrange(1, remaining) if remaining > 1 else 0
        if step <= 0:
            k = max(1, acc)
            x, y = _mba_split(k, rng)
            piece = "((%d) ^ (%d)) + 2 * ((%d) & (%d))" % (x, y, x, y)
            expr = "((%s) ^ (%s)) + 2 * ((%s) & (%s)) - (%s)" % (
                expr, piece, expr, piece, piece)
            continue
        x, y = _mba_split(step, rng)
        # the slot carries y for THIS round
        idx = len(slots)
        slots.append((idx, y))
        slot = "__nx_mba_%d" % idx
        piece = "((%d) ^ (%s)) + 2 * ((%d) & (%s))" % (x, slot, x, slot)
        if acc == 0:
            expr = piece
        else:
            expr = "((%s) ^ (%s)) + 2 * ((%s) & (%s))" % (
                expr, piece, expr, piece)
        acc += step
    if acc != total:
        return str(value)
    return expr

# ── the pipeline ──────────────────────────────────────────────────────────

@dataclass
class CTransformResult:
    """What the transformation layer did (for the build log and the tests)."""

    source: str
    strings_encrypted: int = 0
    cython_tables_sealed: int = 0
    opaque_inserted: int = 0
    junk_injected: int = 0
    locals_shuffled: int = 0
    dead_blocks: int = 0
    ss_predicates: int = 0
    mba_substituted: int = 0
    transforms_applied: List[str] = field(default_factory=list)


def transform_c(source: str, seed: bytes, *,
                do_encrypt_strings: bool = True,
                do_opaque_predicates: bool = True,
                do_junk_functions: bool = True,
                do_shuffle_locals: bool = True,
                do_dead_blocks: bool = True,
                do_subset_sum: bool = False,
                do_mba: bool = True,
                string_key: bytes = None,
                string_key_env=None) -> CTransformResult:
    """Apply the C transformation layer.  Polymorphic per (source, seed).

    Each transform is applied in a randomised order (where safe).

    ``do_subset_sum`` is OFF BY DEFAULT and the reason is a measurement, not a
    preference. §6 (docs/research/pydeobsbench-2026-11-18.md §5k):

      * at n=8 the lattice is 256 subsets and 200/200 instances fell to
        enumeration in under 0.0002 s;
      * raising n does not create difficulty, because the DEFENDER pays the
        same meet-in-the-middle work on every build that the attacker pays
        once — measured 0.006 s at n=24, 2.8 s at n=40, 60 s at n=48;
      * and it cannot create difficulty at any n, because the answer is a
        compile-time constant and the instance arrays are emitted in plaintext.
        An analyst reads the set and sees that the predicate is always true.

    So the transform fails the review's bar ("not a successful security
    mechanism until it survives automated simplification") while costing real
    build time. It stays available for explicit opt-in — the function is
    tested and kept — but it is not part of a default build.
    """
    rng = random.Random(int.from_bytes(
        hashlib.sha256(seed).digest()[:8], "big"))
    result = CTransformResult(source=source)
    applied = result.transforms_applied

    # String encryption must run FIRST: it changes string literals that
    # other passes might try to reason about.
    if do_encrypt_strings:
        result.source, result.strings_encrypted = encrypt_strings(
            result.source, seed, rng)
        if result.strings_encrypted:
            applied.append("string-encryption(%d)" % result.strings_encrypted)
        result.source, result.cython_tables_sealed = encrypt_cython_concat_tables(
            result.source, seed, rng,
            build_key=string_key, kek_env=string_key_env)
        if result.cython_tables_sealed:
            applied.append("cython-string-table-aead(%d)" % result.cython_tables_sealed)
    for step in ("junk", "shuffle", "opaque", "dead_blocks", "subset_sum", "mba"):
        if step == "junk" and do_junk_functions:
            result.source, result.junk_injected = inject_junk_functions(
                result.source, seed + b"junk", rng)
            if result.junk_injected:
                applied.append("junk-functions(%d)" % result.junk_injected)
        elif step == "shuffle" and do_shuffle_locals:
            result.source, result.locals_shuffled = shuffle_locals(
                result.source, seed + b"shuffle", rng)
            if result.locals_shuffled:
                applied.append("locals-shuffled(%d)" % result.locals_shuffled)
        elif step == "opaque" and do_opaque_predicates:
            result.source, result.opaque_inserted = insert_opaque_predicates(
                result.source, seed + b"opaque", rng)
            if result.opaque_inserted:
                applied.append("opaque-predicates(%d)" % result.opaque_inserted)
        elif step == "dead_blocks" and do_dead_blocks:
            result.source, result.dead_blocks = insert_dead_blocks(
                result.source, seed + b"dead", rng)
            if result.dead_blocks:
                applied.append("dead-blocks(%d)" % result.dead_blocks)
        elif step == "subset_sum" and do_subset_sum:
            result.source, result.ss_predicates = insert_subset_sum_predicates(
                result.source, seed + b"ss", rng)
            if result.ss_predicates:
                applied.append("subset-sum(%d)" % result.ss_predicates)
        elif step == "mba" and do_mba:
            result.source, result.mba_substituted = substitute_constants_mba(
                result.source, seed + b"mba", rng)
            if result.mba_substituted:
                applied.append("mba-substitution(%d)" % result.mba_substituted)
    return result


def _gcc_target_64bit(gcc: str) -> bool:
    """True when the gcc being invoked targets a 64-bit ABI."""
    import subprocess as _sp
    try:
        proc = _sp.run([gcc, "-dM", "-E", "-"], input=b"",
                       capture_output=True, timeout=30)
        return b"__SIZEOF_POINTER__ 8" in proc.stdout
    except Exception:
        return True


def _syntax_ok(c_path: str, stderr_capture=None) -> bool:
    """gcc -fsyntax-only gate. False only when gcc is present AND rejects
    the file; when gcc is absent the downstream compile step is the gate
    anyway, so the transform does not second-guess it.

    WINDOWS/MINGW CORRECTION (measured 2026-11-29 on the windows-latest
    farm runner): CPython's Windows pyconfig.h derives MS_WIN64 -- and
    with it SIZEOF_VOID_P 8 -- only inside the ``#ifdef _MSC_VER`` block,
    and MinGW gcc does not define _MSC_VER.  SIZEOF_VOID_P therefore falls
    to the 32-bit branch, Cython's deliberate compile-time assertion
    ``1 / (SIZEOF_VOID_P == sizeof(void*))`` divides by zero, and EVERY
    x64 translation unit -- including completely untransformed Cython
    output -- "fails" this gate.  The transform was never the problem:
    the validator was.  On a win32 host with a 64-bit gcc target we
    define MS_WIN64 for the probe, which reproduces the header layout
    the real MSVC compile sees.
    """
    import shutil as _sh
    import subprocess as _sp
    import sys as _sys
    import sysconfig as _sc
    gcc = _sh.which("gcc")
    if not gcc:
        return True
    py_inc = _sc.get_paths().get("include", "")
    cmd = [gcc, "-fsyntax-only", "-std=c99"]
    if _sys.platform == "win32" and _gcc_target_64bit(gcc):
        cmd += ["-DMS_WIN64"]
    cmd += ["-I", py_inc, c_path]
    try:
        proc = _sp.run(cmd, capture_output=True, timeout=120)
    except Exception:
        return True
    if proc.returncode != 0 and stderr_capture is not None:
        # The failure class matters: a validator/environment mismatch
        # reads exactly like a transform bug without the compiler's own
        # words.  Cap the capture; gcc errors repeat per translation unit.
        stderr_capture.append(proc.stderr.decode("utf-8", "replace")[:1500])
    return proc.returncode == 0


def transform_file(path: str, seed: bytes, *,
                   out_path: Optional[str] = None,
                   **kwargs) -> CTransformResult:
    """Transform a .c file in place (or to out_path).

    VERIFIED-VALID CONTRACT (2026-11-28): before the structural scanner
    fix, 34 of 60 seeds produced C that gcc rejected (dead blocks spliced
    into Cython's metadata comment).  The scanner makes that class
    impossible, but the transform pipeline is intentionally adversarial
    towards its own output: any future pass that emits invalid C would
    otherwise surface as a flaky build failure downstream.  The output is
    therefore syntax-checked here, and malformed results are retried with
    seeds derived deterministically from the original -- reproducibility
    per seed is preserved because the retry chain is a pure function of
    the input seed.  If every attempt is malformed the build must fail
    closed rather than ship or flake.
    """
    with open(path, encoding="utf-8", errors="replace") as fh:
        source = fh.read()
    dest = out_path or path
    attempts = 4
    gcc_errors = []
    for attempt in range(attempts):
        use_seed = seed if attempt == 0 else hashlib.sha256(
            seed + b"/retry%d" % attempt).digest()
        result = transform_c(source, use_seed, **kwargs)
        with open(dest, "w", encoding="utf-8") as fh:
            fh.write(result.source)
        if _syntax_ok(dest, stderr_capture=gcc_errors):
            if attempt:
                print("    [+] C transform: seed retry %d/%d verified valid"
                      % (attempt, attempts - 1))
            return result
    detail = ""
    if gcc_errors:
        # The compiler's own first errors decide whether this is a
        # transform defect or a validator/environment mismatch -- the two
        # classes are indistinguishable without them (measured 2026-11-29:
        # the Windows farm failure was the mingw/pyconfig sizeof mismatch,
        # not malformed transform output).
        detail = "\nFirst gcc diagnostic:\n" + gcc_errors[0]
    raise RuntimeError(
        "C transform produced syntactically invalid C on every seed "
        "attempt (%d). Refusing to ship malformed C -- this is a "
        "transform bug, not a flaky build.%s" % (attempts, detail))
