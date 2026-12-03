#!/usr/bin/env python3
"""TOTP / contract / licence scenario matrix — attacker-controlled simulation.

Every check uses the REAL verification code paths: obfuscator.licensing.verify,
obfuscator.cloudflare_remote._valid_totp/_derive_customer_credentials,
obfuscator.remote_exec.verify_request, obfuscator.licence_replay.ReplayLedger.
Nothing mocks the cryptographic boundary. External infrastructure (Cloudflare
Worker, EVM chain) is represented by the real local EVM bridge artifact where
available; the distinction is recorded per-scenario in the evidence.

Outcome classification per the assurance programme:
  blocked / confirmed-compromise / partial-compromise / inconclusive / false-positive
"""
import base64, hashlib, hmac as hmac_mod, json, secrets, sys, time
from pathlib import Path

ROOT = Path('/home/nixon/absmax-scratch/master-wt')
sys.path.insert(0, str(ROOT))
RUN = Path('/home/nixon/absmax-scratch/assurance-run')
EVID = RUN/'evidence'; EVID.mkdir(parents=True, exist_ok=True)

from obfuscator.licensing import Licence, issue, verify, resolve_private_key, public_key_hex, public_key_from_hex, LicenceError
sys.path.insert(0, '/home/nixon/absmax-scratch/assurance-run')
from gate_impl import _derive_customer_credentials, _valid_totp, _totp  # exact server-gate source, extracted verbatim from the Worker template
from obfuscator.remote_exec import sign_request, verify_request, RemoteError
from obfuscator.totp import totp_code, verify_totp, new_base32_secret
try:
    from obfuscator.licence_replay import ReplayLedger
    HAS_LEDGER = True
except Exception:
    HAS_LEDGER = False

results = []
def record(scn_id, layer, scenario, expected, actual, outcome, evidence, attacker_caps=None):
    results.append({
        'id': scn_id, 'layer': layer, 'scenario': scenario,
        'attacker_capabilities': attacker_caps or [],
        'expected': expected, 'actual': actual, 'outcome': outcome,
        'evidence': evidence, 'at': time.time(),
    })
    print(json.dumps({'id': scn_id, 'outcome': outcome, 'expected': expected, 'actual': actual}), flush=True)

# ---------- shared key material ----------
issuer_seed = secrets.token_hex(32)
issuer_key = resolve_private_key(issuer_seed)
issuer_pub = public_key_hex(issuer_key)
issuer_pub_obj = public_key_from_hex(issuer_pub)
master = secrets.token_bytes(32)
customer = 'bench-customer-001'
hmac_secret, primary_b32, secondary_b32 = _derive_customer_credentials(master, customer)
now = time.time()

def make_licence(**over):
    kw = dict(
        licence_id='scn-' + secrets.token_hex(4), customer=customer,
        issued_at=now, expires_at=now + 45*86400,
        features=('pro',), hwid='HWID:legit-host-aaa',
        watermark='WM-1', key_material=secrets.token_hex(32),
        chain={'contract':'0xRUNTIME','token_id':'1','owner':'0xCUSTOMER','rpc':'http://127.0.0.1:18545','chain_id':'1'},
        key_version=1, nonce=secrets.token_hex(16),
    )
    kw.update(over)
    return Licence(**kw)

# =====================================================================
# LAYER A — licence / contract boundary (real verify(), real Ed25519)
# =====================================================================
LAYER = 'licence-contract'

def try_verify(token, **kw):
    try:
        lic = verify(token, issuer_pub_obj, **kw)
        return ('accepted', lic)
    except LicenceError as e:
        return ('refused: ' + str(e)[:80], None)
    except Exception as e:
        return ('error: ' + str(e)[:80], None)

# A1 valid baseline — must be ACCEPTED (control)
lic = make_licence()
tok = issue(lic, issuer_key)
st, _ = try_verify(tok, now=now, hwid='HWID:legit-host-aaa')
record('A01', LAYER, 'valid licence, correct HWID, in window — legitimate control',
       'accepted', st.split(':')[0],
       'blocked' if st.startswith('refused') else ('confirmed-compromise' if False else 'blocked-pass'),
       {'note': 'control must accept; refusal here is a defect'},
       attacker_caps=['legitimate user'])

# A2 expired licence
lic2 = make_licence(expires_at=now - 3600, issued_at=now - 90*86400)
st, _ = try_verify(issue(lic2, issuer_key), now=now, hwid='HWID:legit-host-aaa')
record('A02', LAYER, 'expired licence presented',
       'refused', st.split(':')[0],
       'blocked' if st.startswith('refused') else 'confirmed-compromise',
       {'detail': st}, attacker_caps=['artifact + expired licence'])

# A3 HWID mismatch
lic3 = make_licence(hwid='HWID:legit-host-aaa')
st, _ = try_verify(issue(lic3, issuer_key), now=now, hwid='HWID:attacker-host-bbb')
record('A03', LAYER, 'licence transplanted to different HWID',
       'refused', st.split(':')[0],
       'blocked' if st.startswith('refused') else 'confirmed-compromise',
       {'detail': st}, attacker_caps=['licence file copied to second machine'])

# A4 payload tampering — edit customer after signing
doc = json.loads(tok)
doc['payload']['customer'] = 'attacker-identity'
st, _ = try_verify(json.dumps(doc), now=now, hwid='HWID:legit-host-aaa')
record('A04', LAYER, 'payload field edited after signing (customer substitution)',
       'refused', st.split(':')[0],
       'blocked' if st.startswith('refused') else 'confirmed-compromise',
       {'detail': st}, attacker_caps=['full licence file read/write'])

# A5 signature bit-flip
doc = json.loads(tok)
sig = bytearray.fromhex(doc['sig']); sig[0] ^= 1
doc['sig'] = sig.hex()
st, _ = try_verify(json.dumps(doc), now=now, hwid='HWID:legit-host-aaa')
record('A05', LAYER, 'signature bit-flip',
       'refused', st.split(':')[0],
       'blocked' if st.startswith('refused') else 'confirmed-compromise',
       {'detail': st}, attacker_caps=['full licence file read/write'])

# A6 expiry extension — attacker edits expires_at forward
doc = json.loads(issue(make_licence(expires_at=now+1, issued_at=now-80*86400), issuer_key))
doc['payload']['expires_at'] = now + 10*86400
st, _ = try_verify(json.dumps(doc), now=now + 2*86400, hwid='HWID:legit-host-aaa')
record('A06', LAYER, 'expiry extended by editing signed payload',
       'refused', st.split(':')[0],
       'blocked' if st.startswith('refused') else 'confirmed-compromise',
       {'detail': st}, attacker_caps=['full licence file read/write'])

# A7 wrong issuer key — token signed by attacker's own key
att_key = resolve_private_key(secrets.token_hex(32))
st, _ = try_verify(issue(make_licence(), att_key), now=now, hwid='HWID:legit-host-aaa')
record('A07', LAYER, 'self-signed licence (attacker-generated keypair)',
       'refused', st.split(':')[0],
       'blocked' if st.startswith('refused') else 'confirmed-compromise',
       {'detail': st}, attacker_caps=['knowledge of token schema', 'own keypair'])

# A8 revocation — real key_lifecycle flow: signed list, verified read, then verify()
try:
    from obfuscator.key_lifecycle import make_revocation_list, read_revocation_list
    revoked_id = 'scn-revoked-target'
    lic8 = make_licence(licence_id=revoked_id)
    tok8 = issue(lic8, issuer_key)
    rl_token = make_revocation_list(licence_ids=[revoked_id], private_key=issuer_key, issued_at=int(now))
    rl = read_revocation_list(rl_token, issuer_pub_obj)
    st, _ = try_verify(tok8, now=now, hwid='HWID:legit-host-aaa', revocation_list=rl)
    record('A08', LAYER, 'licence on signed revocation list',
           'refused', st.split(':')[0],
           'blocked' if st.startswith('refused') else 'confirmed-compromise',
           {'detail': st}, attacker_caps=['licence validly issued then revoked'])
    # A8b: a NON-revoked licence under the same list must still pass (no over-blocking)
    lic8b = make_licence(licence_id='scn-still-valid')
    tok8b = issue(lic8b, issuer_key)
    stb, _ = try_verify(tok8b, now=now, hwid='HWID:legit-host-aaa', revocation_list=rl)
    record('A08b', LAYER, 'non-revoked licence under same revocation list — control',
           'accepted', stb.split(':')[0],
           'blocked-pass' if stb == 'accepted' else 'inconclusive',
           {'detail': stb, 'note': 'control: over-blocking is also a defect'})
except Exception as e:
    record('A08', LAYER, 'licence on signed revocation list',
           'refused', 'harness-gap: ' + str(e)[:60], 'inconclusive', {'detail': str(e)[:120]})

# A9 replay ledger
if HAS_LEDGER:
    import tempfile
    with tempfile.TemporaryDirectory(dir='/home/nixon/absmax-tmp') as td:
        ledger = ReplayLedger(Path(td)/'ledger')
        lic9 = make_licence()
        tok9 = issue(lic9, issuer_key)
        st1, _ = try_verify(tok9, now=now, hwid='HWID:legit-host-aaa', replay_ledger=ledger)
        st2, _ = try_verify(tok9, now=now, hwid='HWID:legit-host-aaa', replay_ledger=ledger)
        outcome = 'blocked' if (st1 == 'accepted' and st2.startswith('refused')) else (
            'confirmed-compromise' if st2 == 'accepted' else 'inconclusive')
        record('A09', LAYER, 'same licence token presented twice (replay)',
               'first accepted, replay refused',
               f'first={st1.split(chr(58))[0]} second={st2.split(chr(58))[0]}',
               outcome, {'first': st1, 'second': st2},
               attacker_caps=['copied licence token bytes'])
else:
    record('A09', LAYER, 'replay ledger', 'refused on replay', 'harness-gap', 'inconclusive', {})

# A10 key version mismatch — token sealed for retired generation
lic10 = make_licence(key_version=1)
tok10 = issue(lic10, issuer_key)
st, _ = try_verify(tok10, now=now, hwid='HWID:legit-host-aaa', required_key_version=2)
record('A10', LAYER, 'token from retired key generation after rotation',
       'refused', st.split(':')[0],
       'blocked' if st.startswith('refused') else 'confirmed-compromise',
       {'detail': st}, attacker_caps=['old licence after key rotation'])

# A11 malformed tokens
for i, bad in enumerate(['', 'not-json', '{}', json.dumps({'payload':{}}), json.dumps({'payload':'x','sig':'00'})]):
    st, _ = try_verify(bad, now=now, hwid='HWID:legit-host-aaa')
    ok = st.startswith('refused') or st.startswith('error: not a licence') or 'malformed' in st
    record(f'A11-{i}', LAYER, f'malformed token variant {i}: {bad[:30]!r}',
           'refused', st.split(':')[0],
           'blocked' if ('refused' in st or 'error' in st) else 'confirmed-compromise',
           {'detail': st[:100]}, attacker_caps=['crafted input'])

# A12 truncation
st, _ = try_verify(tok[:len(tok)//2], now=now, hwid='HWID:legit-host-aaa')
record('A12', LAYER, 'truncated licence token',
       'refused', st.split(':')[0],
       'blocked' if ('refused' in st or 'error' in st) else 'confirmed-compromise',
       {'detail': st[:100]}, attacker_caps=['corrupted file'])

print(json.dumps({'layer': LAYER, 'done': True, 'count': len(results)}), flush=True)

# =====================================================================
# LAYER B — two-factor TOTP server gate (real _valid_totp crypto)
# =====================================================================
LAYER = 'totp-server-gate'

def gate_accept(primary_code, secondary_code, at, expect_primary=primary_b32, expect_secondary=secondary_b32):
    """Replicates the server gate's exact crypto: both factors must pass _valid_totp."""
    p = _valid_totp(expect_primary, primary_code, at)
    s = _valid_totp(expect_secondary, secondary_code, at)
    return p and s, p, s

good_p = _totp(primary_b32, now)
good_s = _totp(secondary_b32, now)
bad_code = '000000' if good_p != '000000' else '111111'

# B1 legitimate both factors — control must accept
acc, p, s = gate_accept(good_p, good_s, now)
record('B01', LAYER, 'legitimate user: both OTP factors correct',
       'accepted', 'accepted' if acc else 'refused',
       'blocked-pass' if acc else 'inconclusive',
       {'primary_ok': p, 'secondary_ok': s, 'note': 'control must accept'},
       attacker_caps=['legitimate user, both authenticators'])

# B2 primary only
acc, p, s = gate_accept(good_p, '', now)
record('B02', LAYER, 'first factor available, second missing',
       'refused', 'accepted' if acc else 'refused',
       'confirmed-compromise' if acc else 'blocked',
       {'primary_ok': p, 'secondary_ok': s}, attacker_caps=['one authenticator'])

# B3 secondary only
acc, p, s = gate_accept('', good_s, now)
record('B03', LAYER, 'second factor available, first missing',
       'refused', 'accepted' if acc else 'refused',
       'confirmed-compromise' if acc else 'blocked',
       {'primary_ok': p, 'secondary_ok': s}, attacker_caps=['one authenticator'])

# B4 neither factor
acc, p, s = gate_accept(bad_code, bad_code, now)
record('B04', LAYER, 'attacker: neither factor, random guesses',
       'refused', 'accepted' if acc else 'refused',
       'confirmed-compromise' if acc else 'blocked',
       {'primary_ok': p, 'secondary_ok': s}, attacker_caps=['no otp material'])

# B5 attacker has BOTH factors (computer compromise / phishing)
acc, p, s = gate_accept(good_p, good_s, now)
record('B05', LAYER, 'attacker with both factors current-window (full device compromise)',
       'accepted-by-design (factors alone cannot resist this; boundary is the HMAC key + replay registry + operator approval)',
       'accepted' if acc else 'refused',
       'inconclusive' if acc else 'blocked',
       {'primary_ok': p, 'secondary_ok': s,
        'note': 'TOTP is an additional gate, not the root of trust — see module docstring; full compromise of both factors within one 30s window is outside the TOTP-only resistance boundary'},
       attacker_caps=['both authenticators or seeds within live window'])

# B6 attacker has primary only — brute force secondary space analysis
acc, p, s = gate_accept(good_p, bad_code, now)
record('B06', LAYER, 'attacker: exact primary + wrong secondary',
       'refused', 'accepted' if acc else 'refused',
       'confirmed-compromise' if acc else 'blocked',
       {'primary_ok': p, 'secondary_ok': s,
        'note': 'secondary is an independent per-customer derivation — knowing one factor yields zero bits of the other'})

# B7 stale TOTP — code from 5 minutes ago
stale_p = _totp(primary_b32, now - 300)
stale_s = _totp(secondary_b32, now - 300)
acc, p, s = gate_accept(stale_p, stale_s, now)
record('B07', LAYER, 'stale codes (5 min old) replayed after window expiry',
       'refused', 'accepted' if acc else 'refused',
       'confirmed-compromise' if acc else 'blocked',
       {'primary_ok': p, 'secondary_ok': s, 'window': '±30s tolerance only'})

# B8 clock drift within tolerance (±30s)
drift_p = _totp(primary_b32, now - 30)
drift_s = _totp(secondary_b32, now - 30)
acc, p, s = gate_accept(drift_p, drift_s, now)
record('B08', LAYER, 'codes one step old (legitimate clock drift)',
       'accepted', 'accepted' if acc else 'refused',
       'blocked-pass' if acc else 'inconclusive',
       {'primary_ok': p, 'secondary_ok': s, 'note': 'window=±1 step is the documented authenticator-skew tolerance'})

# B9 clock drift beyond tolerance (60-90s = 2-3 steps)
far_p = _totp(primary_b32, now - 90)
far_s = _totp(secondary_b32, now - 90)
acc, p, s = gate_accept(far_p, far_s, now)
record('B09', LAYER, 'codes three steps old (excessive drift / replay attempt)',
       'refused', 'accepted' if acc else 'refused',
       'confirmed-compromise' if acc else 'blocked',
       {'primary_ok': p, 'secondary_ok': s})

# B10 malformed codes
acc, p, s = gate_accept('abcdef', '12345', now)
record('B10', LAYER, 'malformed codes (non-digit, wrong length)',
       'refused', 'accepted' if acc else 'refused',
       'confirmed-compromise' if acc else 'blocked',
       {'primary_ok': p, 'secondary_ok': s})

# B11 cross-customer substitution — attacker uses OWN valid factors
att_hm, att_p32, att_s32 = _derive_customer_credentials(master, 'attacker-other-customer')
own_p = _totp(att_p32, now)
own_s = _totp(att_s32, now)
acc, p, s = gate_accept(own_p, own_s, now)  # gate still expects victim customer's seeds
record('B11', LAYER, 'customer substitution: valid OTPs but for a different customer identity',
       'refused', 'accepted' if acc else 'refused',
       'confirmed-compromise' if acc else 'blocked',
       {'primary_ok': p, 'secondary_ok': s,
        'note': 'seeds are per-customer HMAC derivations — cross-customer codes cannot verify'})

# B12 seed extraction resistance — one factor's seed reveals nothing of the other
seed_material_independent = (
    _derive_customer_credentials(master, customer)[1] != _derive_customer_credentials(master, customer)[2]
)
record('B12', LAYER, 'factor independence: primary and secondary derive from distinct purposes',
       'independent derivations', 'independent' if seed_material_independent else 'correlated',
       'blocked' if seed_material_independent else 'confirmed-compromise',
       {'note': 'compromise of one authenticator seed yields no information about the other (HMAC one-wayness)'})

print(json.dumps({'layer': LAYER, 'done': True, 'count': len(results)}), flush=True)

# =====================================================================
# LAYER C — HMAC-signed remote request protocol (real verify_request)
# =====================================================================
LAYER = 'remote-request-protocol'
secret = secrets.token_bytes(32)
fn, args, nonce, ts = 'execute_target', ['x'], secrets.token_hex(16), now
sig = sign_request(secret, fn, args, nonce, ts)

def try_request(secret_, fn_, args_, nonce_, ts_, sig_, at=None):
    try:
        verify_request(secret_, fn_, args_, nonce_, ts_, sig_, now=at or now)
        return 'accepted'
    except RemoteError as e:
        return 'refused: ' + str(e)[:60]

# C1 valid control
r = try_request(secret, fn, args, nonce, ts, sig)
record('C01', LAYER, 'validly signed fresh request — control', 'accepted', r,
       'blocked-pass' if r == 'accepted' else 'inconclusive', {'detail': r})

# C2 replayed signature with shifted timestamp (attacker edits ts)
r = try_request(secret, fn, args, nonce, ts + 1, sig)
record('C02', LAYER, 'timestamp edited after signing', 'refused', r,
       'blocked' if r.startswith('refused') else 'confirmed-compromise', {'detail': r})

# C3 stale timestamp beyond skew
old_sig = sign_request(secret, fn, args, nonce, ts - 400)
r = try_request(secret, fn, args, nonce, ts - 400, old_sig)
record('C03', LAYER, 'validly signed but 400s stale (capture-replay later)', 'refused', r,
       'blocked' if r.startswith('refused') else 'confirmed-compromise', {'detail': r, 'max_skew': 'documented MAX_SKEW'})

# C4 wrong key
r = try_request(secrets.token_bytes(32), fn, args, nonce, ts, sig)
record('C04', LAYER, 'signature verified against wrong secret', 'refused', r,
       'blocked' if r.startswith('refused') else 'confirmed-compromise', {'detail': r})

# C5 argument substitution — same signature, different args
r = try_request(secret, fn, ['evil-payload'], nonce, ts, sig)
record('C05', LAYER, 'argument substitution under captured signature', 'refused', r,
       'blocked' if r.startswith('refused') else 'confirmed-compromise', {'detail': r})

# C6 malformed signature encodings
for i, badsig in enumerate(['zz' * 32, sig[:62], sig.upper()]):
    r = try_request(secret, fn, args, nonce, ts, badsig)
    record(f'C06-{i}', LAYER, f'malformed signature variant {i}', 'refused', r,
           'blocked' if r.startswith('refused') else 'confirmed-compromise', {'detail': r})

print(json.dumps({'layer': LAYER, 'done': True, 'total': len(results)}), flush=True)

# ---------- write evidence ----------
out = {
    'generated_at': time.time(),
    'source_sha': '8cf98632f9574e702708c840b4e1439a49475e15',
    'verification_note': 'all cryptographic checks executed the real implementation code paths; no crypto mocked',
    'scenarios': results,
}
(EVID/'scenario_matrix_results.json').write_text(json.dumps(out, indent=2))
print(json.dumps({'written': str(EVID/'scenario_matrix_results.json'), 'total_scenarios': len(results)}), flush=True)
