"""Pure-Python SM3 & SM2 (C1C3C2) encryption matching Topeti's frontend sm-crypto (module 28053).

Used exclusively to encrypt user-supplied password SHA-1 hashes before sending to
https://eduxm.topeti.com/api/login over HTTPS (exact mirror of module 25113 + 46991).
"""

from __future__ import annotations

import hashlib
import secrets
import struct

# Official SM2 curve parameters (sm2p256v1 / GM/T 0003-2012)
SM2_P = 0xFFFFFFFEFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF00000000FFFFFFFFFFFFFFFF
SM2_A = 0xFFFFFFFEFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF00000000FFFFFFFFFFFFFFFC
SM2_B = 0x28E9FA9E9D9F5E344D5A9E4BCF6509A7F39789F515AB8F92DDBCBD414D940E93
SM2_N = 0xFFFFFFFEFFFFFFFFFFFFFFFFFFFFFFFF7203DF6B21C6052B53BBF40939D54123
SM2_GX = 0x32C4AE2C1F1981195F9904466A39C9948FE30BBFF2660BE1715A4589334C74C7
SM2_GY = 0xBC3736A2F4F6779C59BDCEE36B692153D0A9877CC62A474002DF32E52139F0A0

# Topeti portal SM2 public key from app.f9705aea.js module 25113
TOPETI_SM2_PUBKEY = (
    "04299a92cfb205e86532e2f68546e8b5bad6f3e893f294326f9688c4f398fad48d"
    "0aa9cf352ec652b9f60096cdbb4a2361468937ec68f91e3205fcb64f4b9979ae"
)

_SM3_IV = (
    0x7380166F,
    0x4914B2B9,
    0x172442D7,
    0xDA8A0600,
    0xA96F30BC,
    0x163138AA,
    0xE38DEE4D,
    0xB0FB0E4E,
)


def _rotl32(x: int, n: int) -> int:
    n %= 32
    return ((x << n) | (x >> (32 - n))) & 0xFFFFFFFF


def sm3_hash(data: bytes) -> bytes:
    """Compute standard GM/T 0004-2012 SM3 32-byte digest."""
    bit_len = len(data) * 8
    padded = bytearray(data)
    padded.append(0x80)
    while (len(padded) % 64) != 56:
        padded.append(0x00)
    padded.extend(struct.pack(">Q", bit_len))

    v = list(_SM3_IV)
    for offset in range(0, len(padded), 64):
        w = list(struct.unpack(">16I", padded[offset : offset + 64]))
        for j in range(16, 68):
            x = w[j - 16] ^ w[j - 9] ^ _rotl32(w[j - 3], 15)
            p1 = x ^ _rotl32(x, 15) ^ _rotl32(x, 23)
            w.append((p1 ^ _rotl32(w[j - 13], 7) ^ w[j - 6]) & 0xFFFFFFFF)
        w1 = [w[j] ^ w[j + 4] for j in range(64)]

        a, b, c, d, e, f, g, h = v
        for j in range(64):
            t_j = 0x79CC4519 if j < 16 else 0x7A879D8A
            ss1 = _rotl32((_rotl32(a, 12) + e + _rotl32(t_j, j)) & 0xFFFFFFFF, 7)
            ss2 = ss1 ^ _rotl32(a, 12)
            if j < 16:
                ff = a ^ b ^ c
                gg = e ^ f ^ g
            else:
                ff = (a & b) | (a & c) | (b & c)
                gg = (e & f) | ((~e & 0xFFFFFFFF) & g)
            tt1 = (ff + d + ss2 + w1[j]) & 0xFFFFFFFF
            tt2 = (gg + h + ss1 + w[j]) & 0xFFFFFFFF
            d = c
            c = _rotl32(b, 9)
            b = a
            a = tt1
            h = g
            g = _rotl32(f, 19)
            f = e
            e = tt2 ^ _rotl32(tt2, 9) ^ _rotl32(tt2, 17)

        v = [(v[i] ^ x) & 0xFFFFFFFF for i, x in enumerate((a, b, c, d, e, f, g, h))]

    return struct.pack(">8I", *v)


def _point_add(p1: tuple[int, int] | None, p2: tuple[int, int] | None) -> tuple[int, int] | None:
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2:
        if (y1 + y2) % SM2_P == 0:
            return None
        lam = ((3 * x1 * x1 + SM2_A) * pow(2 * y1, -1, SM2_P)) % SM2_P
    else:
        lam = ((y2 - y1) * pow(x2 - x1, -1, SM2_P)) % SM2_P
    x3 = (lam * lam - x1 - x2) % SM2_P
    y3 = (lam * (x1 - x3) - y1) % SM2_P
    return (x3, y3)


def _point_mul(k: int, pt: tuple[int, int]) -> tuple[int, int] | None:
    res: tuple[int, int] | None = None
    addend: tuple[int, int] | None = pt
    while k > 0:
        if k & 1:
            res = _point_add(res, addend)
        addend = _point_add(addend, addend)
        k >>= 1
    return res


def _kdf_sm3(z: bytes, klen: int) -> bytes:
    out = bytearray()
    ct = 1
    while len(out) < klen:
        out.extend(sm3_hash(z + struct.pack(">I", ct)))
        ct += 1
    return bytes(out[:klen])


def sm2_encrypt_hex(plaintext: str | bytes, pubkey_hex: str = TOPETI_SM2_PUBKEY) -> str:
    """Encrypt plaintext in SM2 C1C3C2 hex format (without leading '04'), matching sm-crypto doEncrypt(msg, pub, 1)."""
    msg = plaintext.encode("utf-8") if isinstance(plaintext, str) else plaintext
    pk = pubkey_hex.lower().strip()
    if pk.startswith("04") and len(pk) == 130:
        pk = pk[2:]
    if len(pk) != 128:
        raise ValueError("Invalid SM2 uncompressed public key hex")

    pub_pt = (int(pk[:64], 16), int(pk[64:], 16))
    g_pt = (SM2_GX, SM2_GY)

    while True:
        k = secrets.randbelow(SM2_N - 1) + 1
        c1_pt = _point_mul(k, g_pt)
        s_pt = _point_mul(k, pub_pt)
        if c1_pt is None or s_pt is None:
            continue
        x2_b = s_pt[0].to_bytes(32, "big")
        y2_b = s_pt[1].to_bytes(32, "big")
        t_bytes = _kdf_sm3(x2_b + y2_b, len(msg))
        if all(b == 0 for b in t_bytes):
            continue
        c1_hex = f"{c1_pt[0]:064x}{c1_pt[1]:064x}"
        c2_bytes = bytes(a ^ b for a, b in zip(msg, t_bytes))
        c3_hex = sm3_hash(x2_b + msg + y2_b).hex()
        return c1_hex + c3_hex + c2_bytes.hex()


def sm2_decrypt_hex(cipher_hex: str, privkey_hex: str) -> bytes:
    """Decrypt SM2 C1C3C2 hex (used for unit self-testing)."""
    d = int(privkey_hex, 16)
    c1_pt = (int(cipher_hex[:64], 16), int(cipher_hex[64:128], 16))
    c3_hex = cipher_hex[128:192].lower()
    c2_bytes = bytes.fromhex(cipher_hex[192:])
    s_pt = _point_mul(d, c1_pt)
    assert s_pt is not None
    x2_b = s_pt[0].to_bytes(32, "big")
    y2_b = s_pt[1].to_bytes(32, "big")
    t_bytes = _kdf_sm3(x2_b + y2_b, len(c2_bytes))
    msg = bytes(a ^ b for a, b in zip(c2_bytes, t_bytes))
    assert sm3_hash(x2_b + msg + y2_b).hex() == c3_hex
    return msg


def encrypt_topeti_password(password: str) -> str:
    """Exact replica of Topeti module 25113 (le.Xk): SM2(SHA1(password))."""
    sha1_hex = hashlib.sha1(password.encode("utf-8")).hexdigest()
    return sm2_encrypt_hex(sha1_hex, TOPETI_SM2_PUBKEY)
