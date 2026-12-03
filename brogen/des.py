"""Single DES in CBC mode with PKCS7 padding, in pure Python.

Only published campaigns (.bfg) are encrypted, so this is needed to read community campaigns and to
write .bfg files. The generator's normal output (.bfc) does not use it.
"""

_IP = [58, 50, 42, 34, 26, 18, 10, 2, 60, 52, 44, 36, 28, 20, 12, 4, 62, 54, 46, 38, 30, 22, 14, 6,
       64, 56, 48, 40, 32, 24, 16, 8, 57, 49, 41, 33, 25, 17, 9, 1, 59, 51, 43, 35, 27, 19, 11, 3,
       61, 53, 45, 37, 29, 21, 13, 5, 63, 55, 47, 39, 31, 23, 15, 7]
_FP = [40, 8, 48, 16, 56, 24, 64, 32, 39, 7, 47, 15, 55, 23, 63, 31, 38, 6, 46, 14, 54, 22, 62, 30,
       37, 5, 45, 13, 53, 21, 61, 29, 36, 4, 44, 12, 52, 20, 60, 28, 35, 3, 43, 11, 51, 19, 59, 27,
       34, 2, 42, 10, 50, 18, 58, 26, 33, 1, 41, 9, 49, 17, 57, 25]
_P = [16, 7, 20, 21, 29, 12, 28, 17, 1, 15, 23, 26, 5, 18, 31, 10,
      2, 8, 24, 14, 32, 27, 3, 9, 19, 13, 30, 6, 22, 11, 4, 25]
_PC1 = [57, 49, 41, 33, 25, 17, 9, 1, 58, 50, 42, 34, 26, 18, 10, 2, 59, 51, 43, 35, 27, 19, 11, 3, 60, 52, 44, 36,
        63, 55, 47, 39, 31, 23, 15, 7, 62, 54, 46, 38, 30, 22, 14, 6, 61, 53, 45, 37, 29, 21, 13, 5, 28, 20, 12, 4]
_PC2 = [14, 17, 11, 24, 1, 5, 3, 28, 15, 6, 21, 10, 23, 19, 12, 4, 26, 8, 16, 7, 27, 20, 13, 2,
        41, 52, 31, 37, 47, 55, 30, 40, 51, 45, 33, 48, 44, 49, 39, 56, 34, 53, 46, 42, 50, 36, 29, 32]
_SHIFTS = [1, 1, 2, 2, 2, 2, 2, 2, 1, 2, 2, 2, 2, 2, 2, 1]
_SBOX = [
    [14, 4, 13, 1, 2, 15, 11, 8, 3, 10, 6, 12, 5, 9, 0, 7, 0, 15, 7, 4, 14, 2, 13, 1, 10, 6, 12, 11, 9, 5, 3, 8,
     4, 1, 14, 8, 13, 6, 2, 11, 15, 12, 9, 7, 3, 10, 5, 0, 15, 12, 8, 2, 4, 9, 1, 7, 5, 11, 3, 14, 10, 0, 6, 13],
    [15, 1, 8, 14, 6, 11, 3, 4, 9, 7, 2, 13, 12, 0, 5, 10, 3, 13, 4, 7, 15, 2, 8, 14, 12, 0, 1, 10, 6, 9, 11, 5,
     0, 14, 7, 11, 10, 4, 13, 1, 5, 8, 12, 6, 9, 3, 2, 15, 13, 8, 10, 1, 3, 15, 4, 2, 11, 6, 7, 12, 0, 5, 14, 9],
    [10, 0, 9, 14, 6, 3, 15, 5, 1, 13, 12, 7, 11, 4, 2, 8, 13, 7, 0, 9, 3, 4, 6, 10, 2, 8, 5, 14, 12, 11, 15, 1,
     13, 6, 4, 9, 8, 15, 3, 0, 11, 1, 2, 12, 5, 10, 14, 7, 1, 10, 13, 0, 6, 9, 8, 7, 4, 15, 14, 3, 11, 5, 2, 12],
    [7, 13, 14, 3, 0, 6, 9, 10, 1, 2, 8, 5, 11, 12, 4, 15, 13, 8, 11, 5, 6, 15, 0, 3, 4, 7, 2, 12, 1, 10, 14, 9,
     10, 6, 9, 0, 12, 11, 7, 13, 15, 1, 3, 14, 5, 2, 8, 4, 3, 15, 0, 6, 10, 1, 13, 8, 9, 4, 5, 11, 12, 7, 2, 14],
    [2, 12, 4, 1, 7, 10, 11, 6, 8, 5, 3, 15, 13, 0, 14, 9, 14, 11, 2, 12, 4, 7, 13, 1, 5, 0, 15, 10, 3, 9, 8, 6,
     4, 2, 1, 11, 10, 13, 7, 8, 15, 9, 12, 5, 6, 3, 0, 14, 11, 8, 12, 7, 1, 14, 2, 13, 6, 15, 0, 9, 10, 4, 5, 3],
    [12, 1, 10, 15, 9, 2, 6, 8, 0, 13, 3, 4, 14, 7, 5, 11, 10, 15, 4, 2, 7, 12, 9, 5, 6, 1, 13, 14, 0, 11, 3, 8,
     9, 14, 15, 5, 2, 8, 12, 3, 7, 0, 4, 10, 1, 13, 11, 6, 4, 3, 2, 12, 9, 5, 15, 10, 11, 14, 1, 7, 6, 0, 8, 13],
    [4, 11, 2, 14, 15, 0, 8, 13, 3, 12, 9, 7, 5, 10, 6, 1, 13, 0, 11, 7, 4, 9, 1, 10, 14, 3, 5, 12, 2, 15, 8, 6,
     1, 4, 11, 13, 12, 3, 7, 14, 10, 15, 6, 8, 0, 5, 9, 2, 6, 11, 13, 8, 1, 4, 10, 7, 9, 5, 0, 15, 14, 2, 3, 12],
    [13, 2, 8, 4, 6, 15, 11, 1, 10, 9, 3, 14, 5, 0, 12, 7, 1, 15, 13, 8, 10, 3, 7, 4, 12, 5, 6, 11, 0, 14, 9, 2,
     7, 11, 4, 1, 9, 12, 14, 2, 0, 6, 10, 13, 15, 3, 5, 8, 2, 1, 14, 7, 4, 10, 8, 13, 15, 12, 9, 0, 3, 5, 6, 11],
]


def _perm(v, table, width):
    r = 0
    for t in table:
        r = (r << 1) | ((v >> (width - t)) & 1)
    return r


def _byte_tables(table):
    """Per-input-byte lookup tables for a 64 -> 64 bit permutation."""
    tabs = []
    for pos in range(8):
        shift = 56 - 8 * pos
        tabs.append([_perm(val << shift, table, 64) for val in range(256)])
    return tabs


_IPT = _byte_tables(_IP)
_FPT = _byte_tables(_FP)
# combined S-box + P permutation, indexed by the raw 6-bit chunk (b1 b2 b3 b4 b5 b6)
_SP = []
for _i in range(8):
    _row = []
    for _x in range(64):
        _r = ((_x >> 4) & 2) | (_x & 1)
        _c = (_x >> 1) & 0xF
        _row.append(_perm(_SBOX[_i][_r * 16 + _c] << (28 - 4 * _i), _P, 32))
    _SP.append(_row)


def _subkeys(key):
    k = _perm(int.from_bytes(key, 'big'), _PC1, 64)
    c, d = k >> 28, k & 0xFFFFFFF
    keys = []
    for s in _SHIFTS:
        c = ((c << s) | (c >> (28 - s))) & 0xFFFFFFF
        d = ((d << s) | (d >> (28 - s))) & 0xFFFFFFF
        k48 = _perm((c << 28) | d, _PC2, 56)
        keys.append([(k48 >> (42 - 6 * j)) & 0x3F for j in range(8)])
    return keys


def _crypt_block(block, keys):
    b = block
    v = (_IPT[0][b[0]] | _IPT[1][b[1]] | _IPT[2][b[2]] | _IPT[3][b[3]]
         | _IPT[4][b[4]] | _IPT[5][b[5]] | _IPT[6][b[6]] | _IPT[7][b[7]])
    left, right = v >> 32, v & 0xFFFFFFFF
    sp0, sp1, sp2, sp3, sp4, sp5, sp6, sp7 = _SP
    for k in keys:
        x = ((right & 1) << 33) | (right << 1) | (right >> 31)
        f = (sp0[((x >> 28) & 0x3F) ^ k[0]] | sp1[((x >> 24) & 0x3F) ^ k[1]]
             | sp2[((x >> 20) & 0x3F) ^ k[2]] | sp3[((x >> 16) & 0x3F) ^ k[3]]
             | sp4[((x >> 12) & 0x3F) ^ k[4]] | sp5[((x >> 8) & 0x3F) ^ k[5]]
             | sp6[((x >> 4) & 0x3F) ^ k[6]] | sp7[(x & 0x3F) ^ k[7]])
        left, right = right, left ^ f
    v = (right << 32) | left
    b = v.to_bytes(8, 'big')
    return (_FPT[0][b[0]] | _FPT[1][b[1]] | _FPT[2][b[2]] | _FPT[3][b[3]]
            | _FPT[4][b[4]] | _FPT[5][b[5]] | _FPT[6][b[6]] | _FPT[7][b[7]])


def cbc_decrypt(data, key, iv):
    if len(data) % 8:
        raise ValueError('ciphertext length is not a multiple of 8')
    keys = _subkeys(key)[::-1]
    out = bytearray()
    prev = int.from_bytes(iv, 'big')
    for i in range(0, len(data), 8):
        blk = data[i:i + 8]
        out += (_crypt_block(blk, keys) ^ prev).to_bytes(8, 'big')
        prev = int.from_bytes(blk, 'big')
    pad = out[-1]
    if not 1 <= pad <= 8 or out[-pad:] != bytes([pad]) * pad:
        raise ValueError('bad PKCS7 padding (wrong key?)')
    return bytes(out[:-pad])


def cbc_encrypt(data, key, iv):
    keys = _subkeys(key)
    pad = 8 - len(data) % 8
    data = data + bytes([pad]) * pad
    out = bytearray()
    prev = int.from_bytes(iv, 'big')
    for i in range(0, len(data), 8):
        prev = _crypt_block((int.from_bytes(data[i:i + 8], 'big') ^ prev).to_bytes(8, 'big'), keys)
        out += prev.to_bytes(8, 'big')
    return bytes(out)
