"""Corrected sparse-trinary NTRU key material for the licence worker.

Construction ``nx-ntru-v2``
---------------------------

The ring is ``R = Z[x]/(x**N - 1)`` with the small NTRU-HPS-shaped
parameters

* ``N = 509`` (prime),
* ``q = 2048 = 2**11``,
* ``p = 3`` (coprime to ``q``),
* ``f`` is trinary with 127 coefficients ``+1`` and 126 coefficients
  ``-1``,
* ``g`` and the ephemeral ``r`` are balanced trinary polynomials with
  127 coefficients of each sign.

The one-count imbalance in ``f`` is deliberate.  The retired key generator
sampled 15 coefficients of each sign.  Modulo 2 the signs collapse, so such
an even-weight balanced polynomial always satisfies ``f(1) = 0 mod 2``;
because ``x - 1`` divides ``x**509 - 1``, that polynomial can never be
invertible modulo the power-of-two modulus ``q``.  The v2 distribution has
odd weight and coefficient sum 1, then key generation still explicitly
proves both required inverses before accepting a key.

Key generation, encryption, and decryption are the textbook NTRU PKE
relations::

    f  <- T(127, 126), requiring both f_q^-1 and f_p^-1 to exist
    g  <- T(127, 127)
    h  = p * f_q^-1 * g        in R/qR

    r  <- T(127, 127), fresh for every ciphertext
    e  = r * h + m             in R/qR

    a  = f * e                 in R/qR
       = f*m + p*r*g           before centre-lifting
    b  = centre-lift(a) mod p = f*m mod p
    m  = f_p^-1 * b            in R/pR

Correctness is exact, not probabilistic, under the stated distributions.
For any one convolution coefficient:

* every product coefficient of ``f*m`` is in ``{-1, 0, 1}`` and there are
  at most ``wt(f) = 253`` nonzero contributions, so its absolute value is
  at most 253;
* every product coefficient of ``r*g`` is also in ``{-1, 0, 1}`` and there
  are at most ``min(wt(r), wt(g)) = 254`` nonzero contributions, so after
  multiplication by ``p = 3`` its absolute value is at most 762.

Therefore every integer coefficient of ``f*m + p*r*g`` has absolute value
at most ``253 + 762 = 1015 < 1024 = q/2``.  The centre-lift of ``f*e`` in
the interval ``(-q/2, q/2]`` is consequently the exact integer polynomial
``f*m + p*r*g``; no q-wrap can occur.  Reduction modulo ``p`` erases the
second term, and multiplication by ``f_p^-1`` returns the bit polynomial
``m`` exactly.

The message encoding is 32 bytes in the first 256 coefficients, bit 0 of
each byte first; coefficients 256..508 are zero.  Decryption rejects any
non-binary or trailing nonzero coefficient.  That plaintext-validation
failure is only a malformed-input detector: authentication of the licence
request is still the AES-GCM layer.  The wire envelope is version-domain
separated as::

    b"nx-ntru-v2" || uint16be(len(ntru_blob)) || ntru_blob ||
    iv12 || aes256gcm_ciphertext_and_tag

and the worker secret is a JSON object with ``scheme == "nx-ntru-v2"``.
Legacy length-first envelopes and legacy array-shaped keys are therefore
rejected explicitly instead of being interpreted under the broken v1
algebra.

This module is build-side key generation and a reference decryptor.  The
artifact-side encryptor is embedded as stdlib-only source in
``obfuscator.core.sources.LICENSE_NETWORK_CRYPTO_SOURCE``; the JavaScript
worker decryptor is generated in ``obfuscator.core.pipeline``.  Cross-language
tests execute the real embedded Python source against the real worker module.
"""

from __future__ import annotations

import secrets

NTRU_V2_SCHEME = "nx-ntru-v2"
NTRU_V2_N = 509
NTRU_V2_P = 3
NTRU_V2_Q = 2048
NTRU_V2_F_PLUS = 127
NTRU_V2_F_MINUS = 126
NTRU_V2_G_PLUS = 127
NTRU_V2_G_MINUS = 127
NTRU_V2_R_PLUS = 127
NTRU_V2_R_MINUS = 127
NTRU_V2_MESSAGE_BYTES = 32

# Exact worst-case noise terms documented in the module docstring.  Tests
# pin these identities so a parameter edit cannot silently invalidate the
# correctness proof.
NTRU_V2_FM_BOUND = NTRU_V2_F_PLUS + NTRU_V2_F_MINUS
NTRU_V2_RG_BOUND = min(NTRU_V2_R_PLUS + NTRU_V2_R_MINUS,
                       NTRU_V2_G_PLUS + NTRU_V2_G_MINUS)
NTRU_V2_CORRECTNESS_BOUND = NTRU_V2_FM_BOUND + NTRU_V2_P * NTRU_V2_RG_BOUND


def convolution_mod(a, b, n=NTRU_V2_N, modulus=NTRU_V2_Q):
    """Cyclic convolution of coefficient lists in ``Z_mod[x]/(x**n - 1)``."""
    if len(a) != n or len(b) != n:
        raise ValueError("cyclic convolution inputs must have length n")
    out = [0] * n
    for i, av in enumerate(a):
        if not av:
            continue
        for j, bv in enumerate(b):
            if not bv:
                continue
            idx = (i + j) % n
            out[idx] = (out[idx] + av * bv) % modulus
    return out


def sample_fixed_trinary(plus_count, minus_count, n=NTRU_V2_N, rng=None):
    """Sample a fixed-sign-count trinary polynomial with OS randomness."""
    if plus_count < 0 or minus_count < 0 or plus_count + minus_count > n:
        raise ValueError("invalid fixed trinary sign counts")
    rng = rng or secrets.SystemRandom()
    positions = rng.sample(range(n), plus_count + minus_count)
    poly = [0] * n
    for pos in positions[:plus_count]:
        poly[pos] = 1
    for pos in positions[plus_count:]:
        poly[pos] = -1
    return poly


def _trim(poly):
    poly = poly[:]
    while len(poly) > 1 and poly[-1] == 0:
        poly.pop()
    return poly


def _normalise(poly, modulus):
    return _trim([coeff % modulus for coeff in poly])


def _poly_add(a, b, modulus):
    length = max(len(a), len(b))
    return _normalise([
        (a[i] if i < len(a) else 0) + (b[i] if i < len(b) else 0)
        for i in range(length)
    ], modulus)


def _poly_sub(a, b, modulus):
    length = max(len(a), len(b))
    return _normalise([
        (a[i] if i < len(a) else 0) - (b[i] if i < len(b) else 0)
        for i in range(length)
    ], modulus)


def _poly_mul_ordinary(a, b, modulus):
    if a == [0] or b == [0]:
        return [0]
    out = [0] * (len(a) + len(b) - 1)
    for i, av in enumerate(a):
        if not av:
            continue
        for j, bv in enumerate(b):
            if bv:
                out[i + j] = (out[i + j] + av * bv) % modulus
    return _normalise(out, modulus)


def _poly_divmod(dividend, divisor, modulus):
    """Exact polynomial division over the prime field Z/modulusZ."""
    dividend = _normalise(dividend, modulus)
    divisor = _normalise(divisor, modulus)
    if divisor == [0]:
        raise ZeroDivisionError("polynomial division by zero")
    quotient = [0] * max(1, len(dividend) - len(divisor) + 1)
    remainder = dividend[:]
    inverse_leading = pow(divisor[-1], -1, modulus)
    while remainder != [0] and len(remainder) >= len(divisor):
        shift = len(remainder) - len(divisor)
        coeff = remainder[-1] * inverse_leading % modulus
        quotient[shift] = coeff
        for i in range(len(divisor)):
            remainder[i + shift] = (
                remainder[i + shift] - coeff * divisor[i]) % modulus
        remainder = _trim(remainder)
    return _normalise(quotient, modulus), _normalise(remainder, modulus)


def invert_mod_prime(poly, n=NTRU_V2_N, modulus=NTRU_V2_P):
    """Invert ``poly`` in ``(Z/modulusZ)[x]/(x**n - 1)`` for prime modulus.

    This is the extended Euclidean algorithm over the prime field.  The
    quotient ring is not a field because ``x**n - 1`` is reducible, so a
    non-unit gcd legitimately occurs; ``None`` is returned and keygen
    resamples in that case.
    """
    if len(poly) != n:
        raise ValueError("inverse input must have length n")
    ring_modulus = _normalise([-1] + [0] * (n - 1) + [1], modulus)
    r0 = ring_modulus
    r1 = _normalise(poly, modulus)
    # s0/s1 track the coefficient of ``poly`` in the EEA remainder
    # recurrence.  At termination r0 = s0*poly + t0*(x**n - 1).
    s0 = [0]
    s1 = [1]
    while r1 != [0]:
        quotient, remainder = _poly_divmod(r0, r1, modulus)
        r0, r1 = r1, remainder
        s0, s1 = s1, _poly_sub(s0, _poly_mul_ordinary(quotient, s1, modulus), modulus)
    if len(r0) != 1 or r0[0] == 0:
        return None
    inverse_constant = pow(r0[0], -1, modulus)
    inverse = [coeff * inverse_constant % modulus for coeff in s0]
    _, inverse = _poly_divmod(inverse, ring_modulus, modulus)
    inverse = inverse + [0] * (n - len(inverse))
    return inverse[:n]


def invert_mod_power_of_two(poly, n=NTRU_V2_N, modulus=NTRU_V2_Q):
    """Invert ``poly`` modulo a power of two by Newton/Hensel lifting.

    The inverse modulo 2 is computed exactly with the prime-field EEA.
    If ``a*b = 1 (mod 2**k)`` then ``b*(2 - a*b)`` is the inverse modulo
    ``2**(2k)``.  Squaring the precision therefore reaches 2, 4, 16, 256,
    and 65536; reduction of that final inverse to 2048 is exact.  All
    arithmetic is integer convolution in the cyclic ring; no floating point
    or linear algebra over the composite modulus is involved.
    """
    if modulus <= 0 or modulus & (modulus - 1):
        raise ValueError("modulus must be a power of two")
    inverse = invert_mod_prime(poly, n=n, modulus=2)
    if inverse is None:
        return None
    precision = 2
    while precision < modulus:
        target = precision * precision
        f_mod = [coeff % target for coeff in poly]
        product = convolution_mod(f_mod, inverse, n, target)
        correction = [(-coeff) % target for coeff in product]
        correction[0] = (correction[0] + 2) % target
        inverse = convolution_mod(inverse, correction, n, target)
        precision = target
    return [coeff % modulus for coeff in inverse]


def _is_ring_inverse(poly, inverse, n, modulus):
    product = convolution_mod(poly, inverse, n, modulus)
    return product[0] == 1 % modulus and not any(product[1:])


def generate_sparse_ntru_keypair(n=NTRU_V2_N, q=NTRU_V2_Q, p=NTRU_V2_P):
    """Generate and verify an ``nx-ntru-v2`` private key object and public key.

    The returned pair is ``(private_object, public_h)``.  ``private_object``
    is the complete JSON-serialisable worker secret, including the scheme
    domain string and ``f_p^-1``; ``public_h`` is the coefficient list that is
    embedded in client artifacts.  Inverse verification is explicit: an EEA or
    lifting defect cannot become a non-round-tripping deployment.
    """
    if (n, q, p) != (NTRU_V2_N, NTRU_V2_Q, NTRU_V2_P):
        raise ValueError("nx-ntru-v2 fixes N=509, q=2048, p=3")
    if NTRU_V2_CORRECTNESS_BOUND >= q // 2:
        raise AssertionError("nx-ntru-v2 correctness bound no longer closes")
    rng = secrets.SystemRandom()
    while True:
        f = sample_fixed_trinary(NTRU_V2_F_PLUS, NTRU_V2_F_MINUS, n, rng)
        fq = invert_mod_power_of_two(f, n, q)
        if fq is None or not _is_ring_inverse(f, fq, n, q):
            continue
        fp = invert_mod_prime(f, n, p)
        if fp is None or not _is_ring_inverse(
                [coeff % p for coeff in f], fp, n, p):
            continue
        g = sample_fixed_trinary(NTRU_V2_G_PLUS, NTRU_V2_G_MINUS, n, rng)
        h = [(p * coeff) % q for coeff in convolution_mod(fq, g, n, q)]
        private = {
            "scheme": NTRU_V2_SCHEME,
            "n": n,
            "p": p,
            "q": q,
            "f": f,
            "fp": fp,
            "f_plus": NTRU_V2_F_PLUS,
            "f_minus": NTRU_V2_F_MINUS,
        }
        return private, h


def validate_private_key_object(private):
    """Return True only for the complete versioned v2 worker secret shape."""
    if not isinstance(private, dict):
        return False
    if (private.get("scheme") != NTRU_V2_SCHEME
            or private.get("n") != NTRU_V2_N
            or private.get("p") != NTRU_V2_P
            or private.get("q") != NTRU_V2_Q):
        return False
    f = private.get("f")
    fp = private.get("fp")
    if not isinstance(f, list) or not isinstance(fp, list):
        return False
    if len(f) != NTRU_V2_N or len(fp) != NTRU_V2_N:
        return False
    if any(coeff not in (-1, 0, 1) for coeff in f):
        return False
    if any(not isinstance(coeff, int) or not 0 <= coeff < NTRU_V2_P for coeff in fp):
        return False
    return _is_ring_inverse([coeff % NTRU_V2_P for coeff in f], fp,
                            NTRU_V2_N, NTRU_V2_P)


def decrypt_session_coefficients(private, ciphertext):
    """Reference v2 decryptor for a length-N ciphertext coefficient list.

    This is intentionally in the build/test-side module rather than embedded
    in an artifact.  It is the oracle for the JavaScript worker: centre-lift
    ``f*e``, reduce modulo p, multiply by ``f_p^-1``, reject non-binary or
    trailing nonzero plaintext coefficients, and return the 32 session bytes.
    """
    if not validate_private_key_object(private):
        raise ValueError("invalid nx-ntru-v2 private key object")
    if len(ciphertext) != NTRU_V2_N:
        raise ValueError("nx-ntru-v2 ciphertext must have length N")
    if any(not isinstance(coeff, int) or not 0 <= coeff < NTRU_V2_Q
           for coeff in ciphertext):
        raise ValueError("nx-ntru-v2 ciphertext coefficients must be canonical mod q")
    product = convolution_mod(private["f"], ciphertext, NTRU_V2_N, NTRU_V2_Q)
    centred = [coeff - NTRU_V2_Q if coeff > NTRU_V2_Q // 2 else coeff
               for coeff in product]
    reduced = [coeff % NTRU_V2_P for coeff in centred]
    message = convolution_mod(private["fp"], reduced, NTRU_V2_N, NTRU_V2_P)
    out = bytearray(NTRU_V2_MESSAGE_BYTES)
    for bit_index in range(NTRU_V2_MESSAGE_BYTES * 8):
        coeff = message[bit_index]
        if coeff == 1:
            out[bit_index // 8] |= 1 << (bit_index % 8)
        elif coeff != 0:
            raise ValueError("nx-ntru-v2 plaintext is not binary")
    if any(message[NTRU_V2_MESSAGE_BYTES * 8:]):
        raise ValueError("nx-ntru-v2 plaintext has nonzero trailing coefficients")
    return bytes(out)
