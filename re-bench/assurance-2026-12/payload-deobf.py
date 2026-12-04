def _nixon_ҥӳӘćӌ(_s):
    import hashlib as _nx_ha, hmac as _nx_hm
    _nx_k = bytes([178, 176, 171, 62, 174, 165, 88, 131, 62, 135, 98, 136, 110, 44, 129, 7, 209, 245, 215, 240, 202, 179, 58, 46, 242, 108, 209, 182, 84, 80, 92, 0])
    import os as _nx_os
    try:
        _nx_sh = _nx_os.environ['NX_SEAL_SHARD']
        _nx_sd = bytes.fromhex(_nx_sh.strip())
        assert len(_nx_sd) >= 16
    except Exception:
        raise ValueError('string KEK unavailable')
    _nx_k = bytes(_a ^ _b for _a, _b in zip(_nx_k, _nx_ha.sha256(_nx_sd).digest()))
    try:
        _nx_r = bytes.fromhex(_s)
    except ValueError:
        raise ValueError('bad string seal')
    if len(_nx_r) < 28:
        raise ValueError('bad string seal')
    _nx_n = _nx_r[:12]
    _nx_g = _nx_r[-16:]
    _nx_c = _nx_r[12:len(_nx_r) - 16]
    _nx_mk = _nx_ha.sha256(b'NX-CHACHA20-MAC-v1' + _nx_k).digest()
    _nx_e = _nx_hm.new(_nx_mk, _nx_n + _nx_c, _nx_ha.sha256).digest()[:16]
    if not _nx_hm.compare_digest(_nx_e, _nx_g):
        raise ValueError('string seal authentication failed')
    _nx_M = 4294967295
    def _nx_rl(_v, _n):
        return ((_v << _n) & _nx_M) | (_v >> (32 - _n))
    def _nx_qr(_x, _a, _b, _c, _d):
        _x[_a] = (_x[_a] + _x[_b]) & _nx_M
        _x[_d] ^= _x[_a]
        _x[_d] = _nx_rl(_x[_d], 16)
        _x[_c] = (_x[_c] + _x[_d]) & _nx_M
        _x[_b] ^= _x[_c]
        _x[_b] = _nx_rl(_x[_b], 12)
        _x[_a] = (_x[_a] + _x[_b]) & _nx_M
        _x[_d] ^= _x[_a]
        _x[_d] = _nx_rl(_x[_d], 8)
        _x[_c] = (_x[_c] + _x[_d]) & _nx_M
        _x[_b] ^= _x[_c]
        _x[_b] = _nx_rl(_x[_b], 7)
    def _nx_bl(_ctr):
        _ctr = _ctr & _nx_M
        _w = [int.from_bytes(_nx_k[_i:_i + 4], 'little') for _i in (0, 4, 8, 12, 16, 20, 24, 28)]
        _nn = [int.from_bytes(_nx_n[_i:_i + 4], 'little') for _i in (0, 4, 8)]
        _x = [1634760805, 857760878, 2036477234, 1797285236, _w[0], _w[1], _w[2], _w[3], _w[4], _w[5], _w[6], _w[7], _ctr, _nn[0], _nn[1], _nn[2]]
        _s0 = list(_x)
        for _r in range(10):
            _nx_qr(_x, 0, 4, 8, 12)
            _nx_qr(_x, 1, 5, 9, 13)
            _nx_qr(_x, 2, 6, 10, 14)
            _nx_qr(_x, 3, 7, 11, 15)
            _nx_qr(_x, 0, 5, 10, 15)
            _nx_qr(_x, 1, 6, 11, 12)
            _nx_qr(_x, 2, 7, 8, 13)
            _nx_qr(_x, 3, 4, 9, 14)
        _o = bytearray(64)
        for _i in range(16):
            _o[_i * 4:(_i + 1) * 4] = ((_x[_i] + _s0[_i]) & _nx_M).to_bytes(4, 'little')
        return bytes(_o)
    _nx_p = bytearray(len(_nx_c))
    _nx_o = 0
    _nx_ctr = 1
    while _nx_o < len(_nx_c):
        _nx_ks = _nx_bl(_nx_ctr)
        _nx_ctr += 1
        _nx_q = _nx_ks
        _nx_nn = 64
        if len(_nx_c) - _nx_o < 64:
            _nx_nn = len(_nx_c) - _nx_o
        for _nx_i in range(_nx_nn):
            _nx_p[_nx_o + _nx_i] = _nx_c[_nx_o + _nx_i] ^ _nx_q[_nx_i]
        _nx_o += _nx_nn
    return bytes(_nx_p).decode('utf-8')

# LOAD-TIME shard requirement: this artefact was built with a
# string-seal shard, so it must not import without one.
def _nx_assert_kek_present():
    import os as _nx_ako
    _v = _nx_ako.environ.get('NX_SEAL_SHARD')
    if not _v:
        raise ValueError(
            'string KEK unavailable: this artefact requires the '
            'string-seal shard in the environment variable named '
            'by the build; refusing to load without it')
    try:
        _b = bytes.fromhex(_v.strip())
    except ValueError:
        raise ValueError('string KEK is not valid hex')
    if len(_b) < 16:
        raise ValueError('string KEK is shorter than 16 bytes')

_nx_assert_kek_present()

_nixon_ЌΈϭҫϨӌӹ = 'builtins'
_nixon_るӚӈӸϞΌɨɥ = '6369706865722d6d61737465722d4b5f3737'
_nixon_ΓӹҐϚϫѓȎӹ = 'big'
_nixon_瓎ϜΒӹӞα = '4c41594a4b524c59'
_nixon_ϭΆϜϠӰЃΌȊϚǝ = 'SIG_4_OK'
_nixon_ϜӈȎӮγ = 'SEALED'
_nixon_ӱʃΆϞӹцΆ = '706c7567696e2d7061796c6f6164'
_nixon_ΔそΊɹӇьϜ = 'key_350'
_nx_bi_bytes = __import__(_nixon_ҥӳӘćӌ(_nixon_ЌΈϭҫϨӌӹ)).bytes
_nx_ftable_2 = dict([(0, _nx_bi_bytes)])
import hmac
import hashlib
import uuid, sys, multiprocessing
try:
    if uuid.getnode() >> (1 << 4) + 8 in [1385, 3113, 7188, 20566, 524327, 5469, 5395456]:
        sys.exit()
except Exception:
    pass
try:
    if multiprocessing.cpu_count() < 59 ^ 57:
        sys.exit()
except Exception:
    pass
СЖГЕВИГГDАВЗСВDАDDВГДFЗИЙDЕЕАДВД = bytes.fromhex(_nixon_ҥӳӘćӌ(_nixon_るӚӈӸϞΌɨɥ))
import uuid, sys, multiprocessing
try:
    if uuid.getnode() >> 24 in [1385, 3113, 7188, 20566, 524327, 5469, 5395456]:
        sys.exit()
except Exception:
    pass
try:
    if multiprocessing.cpu_count() < 2:
        sys.exit()
except Exception:
    pass

def FEDAGDHDEJDCACHCHECHDIJFJCEEEEHB(seed, n):
    if pow(219, 2, 65537) == 219 * ((27 << 3) + 3) % 65537:
        _nx_state = 0
        _nx_loop = True
        _nx_cfi_h = 0
        _nx_cfi_lut = [1, 0, 0, 0, 0, 1, 1, 1, 0, 1, 1, 0, 0, 0, 0, 0, 1, 1, 0, 0, 1, 1, 0, 1, 0, 0, 0, 0, 1, 1, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 0, 1, 1, 0, 0, 0, 0, 1, 1, 0, 1, 0, 0, 1, 0, 1, 1, 1, 1, 0, 1, 0, 0, 0, 1, 0, 1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 1, 1, 1, 0, 0, 0, 1, 1, 0, 0, 1, 1, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1, 1, 0, 0, 0, 0, 1, 1, 1, 1, 0, 0, 1, 0, 0, 1, 0, 0, 0, 1, 0, 1, 0, 1, 0, 1, 1, 1, 1, 1, 0, 0, 1, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 1, 1, 0, 0, 0, 0, 1, 1, 1, 0, 1, 1, 0, 1, 0, 1, 0, 1, 1, 1, 1, 0, 1, 1, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 1, 0, 0, 0, 1, 1, 1, 1, 1, 0, 0, 0, 0, 1, 1, 0, 0, 0, 1, 0, 1, 1, 1, 1, 0, 0, 1, 1, 1, 1, 1, 0, 0, 1, 1, 1, 0, 1, 1, 1, 0, 0, 0, 0, 0, 1, 0, 1, 0, 0, 1, 0, 0, 1, 1, 1, 0, 1, 0, 1, 0, 0, 0, 1, 1, 1, 0, 1, 0, 0, 1, 0, 1, 0, 0, 0, 1, 1, 0, 1, 0, 0, 0, 1, 1, 0, 1, 1, 1, 0, 1, 0, 1, 0, 1, 0, 1, 1, 0, 1, 1, 0, 0, 1, 0, 1, 1, 1, 1, 0, 0, 0, 0, 0, 1, 1, 0, 1, 1, 1, 1, 1, 0, 1, 1, 0, 1, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 1, 1, 1, 0, 0, 0, 1, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 0, 0, 1, 0, 1, 0, 1, 1, 0, 0, 1, 1, 1, 1, 0, 0, 0, 0, 0, 1, 1, 1, 1, 0, 1, 1, 1, 1, 1, 0, 0, 1, 0, 0, 1, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 1, 1, 1, 0, 0, 0, 0, 1, 0, 0, 0, 1, 1, 1, 0, 0, 0, 0, 0, 1, 0, 1, 0, 0, 0, 1, 1, 1, 0, 0, 0, 1, 1, 0, 1, 0, 0, 1, 1, 0, 1, 0, 0, 1, 1, 0, 1, 1, 1, 0, 0, 1, 0, 1, 1, 0, 1, 1, 0, 0, 1, 0, 1, 1, 1, 0, 0, 0, 1, 1, 1, 1, 0, 1, 0, 1, 1, 0, 1, 0, 1, 1, 0, 0, 0, 1, 1, 0, 0, 1, 1, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 0, 1, 1, 0, 0, 1, 1, 0, 0, 0, 1, 1, 0, 1, 0, 1, 0, 0]
        while _nx_loop:
            if _nx_state == 1:
                return bytes(СЕСDЕЖДЖЕДВFFДДАСИАГАВАЕАВЕFЕВВД[:n])
            elif _nx_state == 0:
                СЕСDЕЖДЖЕДВFFДДАСИАГАВАЕАВЕFЕВВД = bytearray()
                АЕFDБИЕЕЕЗГГСDЙГЗБИЕЗЙАЕСЖЕСЖFББ = 0
                while len(СЕСDЕЖДЖЕДВFFДДАСИАГАВАЕАВЕFЕВВД) < n:
                    СЕСDЕЖДЖЕДВFFДДАСИАГАВАЕАВЕFЕВВД.extend(hashlib.sha256(СЖГЕВИГГDАВЗСВDАDDВГДFЗИЙDЕЕАДВД + seed + АЕFDБИЕЕЕЗГГСDЙГЗБИЕЗЙАЕСЖЕСЖFББ.to_bytes(4, _nixon_ҥӳӘćӌ(_nixon_ΓӹҐϚϫѓȎӹ))).digest())
                    АЕFDБИЕЕЕЗГГСDЙГЗБИЕЗЙАЕСЖЕСЖFББ += 1
                _nx_cfi_h = _nx_cfi_h * 1103515245 + 12345 + 0 * 2654435761 & 4294967295
                _nx_state = _nx_cfi_lut[_nx_cfi_h % (596 ^ 84)]
    else:
        pass
_nx_k0 = bytes([x ^ 193 for x in bytes.fromhex(_nixon_ҥӳӘćӌ(_nixon_瓎ϜΒӹӞα))])

def FDGJECFIDFGEFECDIIDFCCIBEHCABDDD(data, nonce):
    if ((sum([58, 11, 5, 3]) * 59 + 59 * 3 ^ 887010 ^ 887010) * 8282 // 8282 + 948667 - 948667) % 32 == 59 % (38 ^ 6) * ((215 ^ 135) % 32) % 32:
        ИВDЙГЙЖГАБЕДИFАЕДЙЖЙЗБЕГЖГАВВЙИF = FEDAGDHDEJDCACHCHECHDIJFJCEEEEHB(nonce, len(data) + 32)
        DEDDDAEFCBBABEIAEFEGDCFEACGFDADC = _nx_ftable_2[0]((FFIGCEDFHJCAABCABCCFEAJFEBBBAABE ^ ЕDВВЕЕГЗАDСВАЕЖЖГААЕЙГДЕАЗВБАЕИF for FFIGCEDFHJCAABCABCCFEAJFEBBBAABE, ЕDВВЕЕГЗАDСВАЕЖЖГААЕЙГДЕАЗВБАЕИF in zip(data, ИВDЙГЙЖГАБЕДИFАЕДЙЖЙЗБЕГЖГАВВЙИF)))
        BBBCHGCCJJAFJCCEHACCGDGICFGGAGHF = hmac.new(СЖГЕВИГГDАВЗСВDАDDВГДFЗИЙDЕЕАДВД + nonce, DEDDDAEFCBBABEIAEFEGDCFEACGFDADC, hashlib.sha256).digest()[:16]
        return BBBCHGCCJJAFJCCEHACCGDGICFGGAGHF + DEDDDAEFCBBABEIAEFEGDCFEACGFDADC
    else:
        pass

def АСЕЖСАЖИЕАFИАDСDDВДГИЗЕБЙЕЖЕВЗFА():
    import builtins
    try:
        if 4 ^ 4 == 0:
            pass
        else:
            print(_nixon_ҥӳӘćӌ(_nixon_ϭΆϜϠӰЃΌȊϚǝ))
        print(_nixon_ҥӳӘćӌ(_nixon_ϜӈȎӮγ), FDGJECFIDFGEFECDIIDFCCIBEHCABDDD(bytes.fromhex(_nixon_ҥӳӘćӌ(_nixon_ӱʃΆϞӹцΆ)), b'n' * 16).hex()[:sum([25, 6, 1])])
    except builtins.BlockingIOError as _nx_fake_e:
        _nx_state_dummy = 13265
        raise
import uuid, sys, multiprocessing
if 0 == 1:
    _db2 = {_nixon_ҥӳӘćӌ(_nixon_ΔそΊɹӇьϜ): str(287)}
try:
    if uuid.getnode() >> 24 in [1385, 3113, 7188, 20566, 524327, 5469, 5395456]:
        sys.exit()
except Exception:
    pass
try:
    if multiprocessing.cpu_count() < 31 ^ 29:
        sys.exit()
except Exception:
    pass
if __name__ == '__main__':
    АСЕЖСАЖИЕАFИАDСDDВДГИЗЕБЙЕЖЕВЗFА()