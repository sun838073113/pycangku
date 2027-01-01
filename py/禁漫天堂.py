# -*- coding: utf-8 -*-
"""禁漫天堂（jmtt666.com）漫画源 Spider —— TVBox / 影视仓 / 皮卡丘 通用

特点：
  * 接口走站点自己的 AES-256-CBC 加密通道（requestId 派生 key），纯标准库实现，壳里不用装任何库
  * 封面 / 内页图片是 .bnc（AES-128-ECB，密钥 img_key 从首页取），统一走壳的本地代理解密后返回
  * 分类整理过：主分类（全部/日漫/韩漫/国漫/同人/写真/腐漫/Cosplay）+ 站点专题 + 标签分组
用法：
  把本文件放进壳的 Spider 目录，接口填本文件名即可；
  域名换了在 init(extend) 里传 {"host": "https://新域名"}，或者改下面的 SITE_DEFAULT。
"""

# ======================================================================
#  以下是 Spider 主体
# ======================================================================
import re
import sys
import json
import time
import uuid
import gzip
import hmac
import random
import base64
import string
import hashlib
import threading
import urllib.request
import urllib.error
import urllib.parse
from base64 import b64encode, b64decode
from urllib.parse import quote, unquote, parse_qsl


SBOX = [
    0x63, 0x7c, 0x77, 0x7b, 0xf2, 0x6b, 0x6f, 0xc5, 0x30, 0x01, 0x67, 0x2b, 0xfe, 0xd7, 0xab, 0x76,
    0xca, 0x82, 0xc9, 0x7d, 0xfa, 0x59, 0x47, 0xf0, 0xad, 0xd4, 0xa2, 0xaf, 0x9c, 0xa4, 0x72, 0xc0,
    0xb7, 0xfd, 0x93, 0x26, 0x36, 0x3f, 0xf7, 0xcc, 0x34, 0xa5, 0xe5, 0xf1, 0x71, 0xd8, 0x31, 0x15,
    0x04, 0xc7, 0x23, 0xc3, 0x18, 0x96, 0x05, 0x9a, 0x07, 0x12, 0x80, 0xe2, 0xeb, 0x27, 0xb2, 0x75,
    0x09, 0x83, 0x2c, 0x1a, 0x1b, 0x6e, 0x5a, 0xa0, 0x52, 0x3b, 0xd6, 0xb3, 0x29, 0xe3, 0x2f, 0x84,
    0x53, 0xd1, 0x00, 0xed, 0x20, 0xfc, 0xb1, 0x5b, 0x6a, 0xcb, 0xbe, 0x39, 0x4a, 0x4c, 0x58, 0xcf,
    0xd0, 0xef, 0xaa, 0xfb, 0x43, 0x4d, 0x33, 0x85, 0x45, 0xf9, 0x02, 0x7f, 0x50, 0x3c, 0x9f, 0xa8,
    0x51, 0xa3, 0x40, 0x8f, 0x92, 0x9d, 0x38, 0xf5, 0xbc, 0xb6, 0xda, 0x21, 0x10, 0xff, 0xf3, 0xd2,
    0xcd, 0x0c, 0x13, 0xec, 0x5f, 0x97, 0x44, 0x17, 0xc4, 0xa7, 0x7e, 0x3d, 0x64, 0x5d, 0x19, 0x73,
    0x60, 0x81, 0x4f, 0xdc, 0x22, 0x2a, 0x90, 0x88, 0x46, 0xee, 0xb8, 0x14, 0xde, 0x5e, 0x0b, 0xdb,
    0xe0, 0x32, 0x3a, 0x0a, 0x49, 0x06, 0x24, 0x5c, 0xc2, 0xd3, 0xac, 0x62, 0x91, 0x95, 0xe4, 0x79,
    0xe7, 0xc8, 0x37, 0x6d, 0x8d, 0xd5, 0x4e, 0xa9, 0x6c, 0x56, 0xf4, 0xea, 0x65, 0x7a, 0xae, 0x08,
    0xba, 0x78, 0x25, 0x2e, 0x1c, 0xa6, 0xb4, 0xc6, 0xe8, 0xdd, 0x74, 0x1f, 0x4b, 0xbd, 0x8b, 0x8a,
    0x70, 0x3e, 0xb5, 0x66, 0x48, 0x03, 0xf6, 0x0e, 0x61, 0x35, 0x57, 0xb9, 0x86, 0xc1, 0x1d, 0x9e,
    0xe1, 0xf8, 0x98, 0x11, 0x69, 0xd9, 0x8e, 0x94, 0x9b, 0x1e, 0x87, 0xe9, 0xce, 0x55, 0x28, 0xdf,
    0x8c, 0xa1, 0x89, 0x0d, 0xbf, 0xe6, 0x42, 0x68, 0x41, 0x99, 0x2d, 0x0f, 0xb0, 0x54, 0xbb, 0x16,
]

INV_SBOX = [0] * 256
for _i, _v in enumerate(SBOX):
    INV_SBOX[_v] = _i

RCON = [0x01000000, 0x02000000, 0x04000000, 0x08000000, 0x10000000,
        0x20000000, 0x40000000, 0x80000000, 0x1b000000, 0x36000000,
        0x6c000000, 0xd8000000, 0xab000000, 0x4d000000]


def _xt(a):
    a <<= 1
    if a & 0x100:
        a ^= 0x11B
    return a & 0xFF


def _mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _xt(a)
        b >>= 1
    return r


# T-tables
Te0 = [0] * 256
Te1 = [0] * 256
Te2 = [0] * 256
Te3 = [0] * 256
Td0 = [0] * 256
Td1 = [0] * 256
Td2 = [0] * 256
Td3 = [0] * 256
for _x in range(256):
    _s = SBOX[_x]
    _s2 = _xt(_s)
    _s3 = _s2 ^ _s
    Te0[_x] = (_s2 << 24) | (_s << 16) | (_s << 8) | _s3
    Te1[_x] = (_s3 << 24) | (_s2 << 16) | (_s << 8) | _s
    Te2[_x] = (_s << 24) | (_s3 << 16) | (_s2 << 8) | _s
    Te3[_x] = (_s << 24) | (_s << 16) | (_s3 << 8) | _s2

    _i = INV_SBOX[_x]
    _i2 = _xt(_i)
    _i4 = _xt(_i2)
    _i8 = _xt(_i4)
    _i9 = _i8 ^ _i
    _i11 = _i8 ^ _i2 ^ _i
    _i13 = _i8 ^ _i4 ^ _i
    _i14 = _i8 ^ _i4 ^ _i2
    Td0[_x] = (_i14 << 24) | (_i9 << 16) | (_i13 << 8) | _i11
    Td1[_x] = (_i11 << 24) | (_i14 << 16) | (_i9 << 8) | _i13
    Td2[_x] = (_i13 << 24) | (_i11 << 16) | (_i14 << 8) | _i9
    Td3[_x] = (_i9 << 24) | (_i13 << 16) | (_i11 << 8) | _i14


def _sub_word(w):
    return (SBOX[(w >> 24) & 255] << 24) | (SBOX[(w >> 16) & 255] << 16) | \
           (SBOX[(w >> 8) & 255] << 8) | SBOX[w & 255]


def _rotr(w, n):
    return ((w >> n) | (w << (32 - n))) & 0xFFFFFFFF


def expand_key(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [int.from_bytes(key[4 * i:4 * i + 4], 'big') for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = w[i - 1]
        if i % nk == 0:
            t = _sub_word(((t << 8) | (t >> 24)) & 0xFFFFFFFF) ^ RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = _sub_word(t)
        w.append(w[i - nk] ^ t)
    return w, nr


_Td = None


M9 = [_mul(x, 9) for x in range(256)]
M11 = [_mul(x, 11) for x in range(256)]
M13 = [_mul(x, 13) for x in range(256)]
M14 = [_mul(x, 14) for x in range(256)]


def _make_dk(w, nr):
    """倒数轮密钥, 中间轮做 InvMixColumns"""
    dk = []
    for r in range(nr + 1):
        rk = []
        for c in range(4):
            x = w[(nr - r) * 4 + c]
            if 0 < r < nr:
                b0, b1, b2, b3 = (x >> 24) & 255, (x >> 16) & 255, (x >> 8) & 255, x & 255
                x = ((M14[b0] ^ M11[b1] ^ M13[b2] ^ M9[b3]) << 24 |
                     (M9[b0] ^ M14[b1] ^ M11[b2] ^ M13[b3]) << 16 |
                     (M13[b0] ^ M9[b1] ^ M14[b2] ^ M11[b3]) << 8 |
                     (M11[b0] ^ M13[b1] ^ M9[b2] ^ M14[b3]))
            rk.append(x)
        dk.append(rk)
    return dk


def encrypt_block(t0, t1, t2, t3, w, nr):
    s0 = t0 ^ w[0]
    s1 = t1 ^ w[1]
    s2 = t2 ^ w[2]
    s3 = t3 ^ w[3]
    k = 4
    for _ in range(nr - 1):
        a = Te0[(s0 >> 24) & 255] ^ Te1[(s1 >> 16) & 255] ^ Te2[(s2 >> 8) & 255] ^ Te3[s3 & 255] ^ w[k]
        b = Te0[(s1 >> 24) & 255] ^ Te1[(s2 >> 16) & 255] ^ Te2[(s3 >> 8) & 255] ^ Te3[s0 & 255] ^ w[k + 1]
        c = Te0[(s2 >> 24) & 255] ^ Te1[(s3 >> 16) & 255] ^ Te2[(s0 >> 8) & 255] ^ Te3[s1 & 255] ^ w[k + 2]
        d = Te0[(s3 >> 24) & 255] ^ Te1[(s0 >> 16) & 255] ^ Te2[(s1 >> 8) & 255] ^ Te3[s2 & 255] ^ w[k + 3]
        s0, s1, s2, s3 = a, b, c, d
        k += 4
    out0 = ((SBOX[(s0 >> 24) & 255] << 24) | (SBOX[(s1 >> 16) & 255] << 16) |
            (SBOX[(s2 >> 8) & 255] << 8) | SBOX[s3 & 255]) ^ w[k]
    out1 = ((SBOX[(s1 >> 24) & 255] << 24) | (SBOX[(s2 >> 16) & 255] << 16) |
            (SBOX[(s3 >> 8) & 255] << 8) | SBOX[s0 & 255]) ^ w[k + 1]
    out2 = ((SBOX[(s2 >> 24) & 255] << 24) | (SBOX[(s3 >> 16) & 255] << 16) |
            (SBOX[(s0 >> 8) & 255] << 8) | SBOX[s1 & 255]) ^ w[k + 2]
    out3 = ((SBOX[(s3 >> 24) & 255] << 24) | (SBOX[(s0 >> 16) & 255] << 16) |
            (SBOX[(s1 >> 8) & 255] << 8) | SBOX[s2 & 255]) ^ w[k + 3]
    return out0, out1, out2, out3


def decrypt_block(d0, d1, d2, d3, dk, nr):
    s0 = d0 ^ dk[0][0]
    s1 = d1 ^ dk[0][1]
    s2 = d2 ^ dk[0][2]
    s3 = d3 ^ dk[0][3]
    for r in range(1, nr):
        k = dk[r]
        a = Td0[(s0 >> 24) & 255] ^ Td1[(s3 >> 16) & 255] ^ Td2[(s2 >> 8) & 255] ^ Td3[s1 & 255] ^ k[0]
        b = Td0[(s1 >> 24) & 255] ^ Td1[(s0 >> 16) & 255] ^ Td2[(s3 >> 8) & 255] ^ Td3[s2 & 255] ^ k[1]
        c = Td0[(s2 >> 24) & 255] ^ Td1[(s1 >> 16) & 255] ^ Td2[(s0 >> 8) & 255] ^ Td3[s3 & 255] ^ k[2]
        d = Td0[(s3 >> 24) & 255] ^ Td1[(s2 >> 16) & 255] ^ Td2[(s1 >> 8) & 255] ^ Td3[s0 & 255] ^ k[3]
        s0, s1, s2, s3 = a, b, c, d
    k = dk[nr]
    o0 = ((INV_SBOX[(s0 >> 24) & 255] << 24) | (INV_SBOX[(s3 >> 16) & 255] << 16) |
          (INV_SBOX[(s2 >> 8) & 255] << 8) | INV_SBOX[s1 & 255]) ^ k[0]
    o1 = ((INV_SBOX[(s1 >> 24) & 255] << 24) | (INV_SBOX[(s0 >> 16) & 255] << 16) |
          (INV_SBOX[(s3 >> 8) & 255] << 8) | INV_SBOX[s2 & 255]) ^ k[1]
    o2 = ((INV_SBOX[(s2 >> 24) & 255] << 24) | (INV_SBOX[(s1 >> 16) & 255] << 16) |
          (INV_SBOX[(s0 >> 8) & 255] << 8) | INV_SBOX[s3 & 255]) ^ k[2]
    o3 = ((INV_SBOX[(s3 >> 24) & 255] << 24) | (INV_SBOX[(s2 >> 16) & 255] << 16) |
          (INV_SBOX[(s1 >> 8) & 255] << 8) | INV_SBOX[s0 & 255]) ^ k[3]
    return o0, o1, o2, o3


def pkcs7_pad(data, block=16):
    n = block - (len(data) % block)
    return data + bytes([n]) * n


def pkcs7_unpad(data):
    if not data:
        return data
    n = data[-1]
    if 1 <= n <= 16 and data[-n:] == bytes([n]) * n:
        return data[:-n]
    return data


def ecb_decrypt(key, data, unpad=True):
    w, nr = expand_key(key)
    dk = _make_dk(w, nr)
    out = bytearray()
    n = len(data) - (len(data) % 16)
    for i in range(0, n, 16):
        o0, o1, o2, o3 = decrypt_block(
            int.from_bytes(data[i:i + 4], 'big'), int.from_bytes(data[i + 4:i + 8], 'big'),
            int.from_bytes(data[i + 8:i + 12], 'big'), int.from_bytes(data[i + 12:i + 16], 'big'), dk, nr)
        out += o0.to_bytes(4, 'big') + o1.to_bytes(4, 'big') + o2.to_bytes(4, 'big') + o3.to_bytes(4, 'big')
    res = bytes(out)
    return pkcs7_unpad(res) if unpad else res


def cbc_encrypt(key, iv, data):
    w, nr = expand_key(key)
    data = pkcs7_pad(data)
    prev = int.from_bytes(iv, 'big')
    out = bytearray()
    for i in range(0, len(data), 16):
        blk = bytes(a ^ b for a, b in zip(data[i:i + 16], prev.to_bytes(16, 'big')))
        o0, o1, o2, o3 = encrypt_block(
            int.from_bytes(blk[0:4], 'big'), int.from_bytes(blk[4:8], 'big'),
            int.from_bytes(blk[8:12], 'big'), int.from_bytes(blk[12:16], 'big'), w, nr)
        cur = o0.to_bytes(4, 'big') + o1.to_bytes(4, 'big') + o2.to_bytes(4, 'big') + o3.to_bytes(4, 'big')
        out += cur
        prev = int.from_bytes(cur, 'big')
    return bytes(out)


def cbc_decrypt(key, iv, data, unpad=True):
    w, nr = expand_key(key)
    dk = _make_dk(w, nr)
    prev = iv
    out = bytearray()
    n = len(data) - (len(data) % 16)
    for i in range(0, n, 16):
        chunk = data[i:i + 16]
        o0, o1, o2, o3 = decrypt_block(
            int.from_bytes(chunk[0:4], 'big'), int.from_bytes(chunk[4:8], 'big'),
            int.from_bytes(chunk[8:12], 'big'), int.from_bytes(chunk[12:16], 'big'), dk, nr)
        dec = o0.to_bytes(4, 'big') + o1.to_bytes(4, 'big') + o2.to_bytes(4, 'big') + o3.to_bytes(4, 'big')
        out += bytes(a ^ b for a, b in zip(dec, prev))
        prev = chunk
    res = bytes(out)
    return pkcs7_unpad(res) if unpad else res


sys.path.append('..')
from base.spider import Spider


SITE_DEFAULT = "https://jmtt666.com"
API_PATH = "/api"
API_SECRET = "x3t8rvtaescfe38s"
UA = ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/116.0.0.0 Mobile Safari/537.36")
IMG_KEY_DEFAULT = "525202f9149e061d"   # 页面取不到时的兜底

# 可选加速库（壳里装了就用，没装走纯 Python）
try:
    from Crypto.Cipher import AES as _PycAES
except Exception:
    _PycAES = None
try:
    from cryptography.hazmat.primitives.ciphers import Cipher as _CrCipher
    from cryptography.hazmat.primitives.ciphers import algorithms as _CrAlg, modes as _CrModes
except Exception:
    _CrCipher = None

try:
    import ssl as _ssl
    _SSL_CTX = _ssl._create_unverified_context()
except Exception:
    _SSL_CTX = None


# ----------------------------------------------------------------------
#  AES 包装（优先用系统库，兜底纯 Python）
# ----------------------------------------------------------------------
def aes_ecb_decrypt(key, data, unpad=True):
    if _PycAES is not None:
        try:
            c = _PycAES.new(key, _PycAES.MODE_ECB)
            out = c.decrypt(data)
            return pkcs7_unpad(out) if unpad else out
        except Exception:
            pass
    if _CrCipher is not None:
        try:
            c = _CrCipher(_CrAlg.AES(key), _CrModes.ECB()).decryptor()
            out = c.update(data) + c.finalize()
            return pkcs7_unpad(out) if unpad else out
        except Exception:
            pass
    return ecb_decrypt(key, data, unpad)


def aes_cbc_encrypt(key, iv, data):
    if _PycAES is not None:
        try:
            c = _PycAES.new(key, _PycAES.MODE_CBC, iv)
            return c.encrypt(pkcs7_pad(data))
        except Exception:
            pass
    if _CrCipher is not None:
        try:
            pad = pkcs7_pad(data)
            c = _CrCipher(_CrAlg.AES(key), _CrModes.CBC(iv)).encryptor()
            return c.update(pad) + c.finalize()
        except Exception:
            pass
    return cbc_encrypt(key, iv, data)


def aes_cbc_decrypt(key, iv, data, unpad=True):
    if _PycAES is not None:
        try:
            c = _PycAES.new(key, _PycAES.MODE_CBC, iv)
            out = c.decrypt(data)
            return pkcs7_unpad(out) if unpad else out
        except Exception:
            pass
    if _CrCipher is not None:
        try:
            c = _CrCipher(_CrAlg.AES(key), _CrModes.CBC(iv)).decryptor()
            out = c.update(data) + c.finalize()
            return pkcs7_unpad(out) if unpad else out
        except Exception:
            pass
    return cbc_decrypt(key, iv, data, unpad)


# ----------------------------------------------------------------------
#  运行时状态 / 缓存
# ----------------------------------------------------------------------
_STATE = {
    "site": SITE_DEFAULT,
    "device_id": "",
    "token": "",
    "img_key": "",
    "logged": False,
    "lock": threading.RLock(),
}

_CACHE = {}            # key -> (expire_ts, value)
_IMG_CACHE = {}        # url -> (bytes, ts)
_IMG_BYTES = 0
_IMG_TTL = 1800
_IMG_MAX_BYTES = 36 * 1024 * 1024


def _site():
    return _STATE["site"].rstrip("/")


def _cache_get(key):
    hit = _CACHE.get(key)
    if hit and hit[0] > time.time():
        return hit[1]
    return None


def _cache_put(key, ttl, val):
    _CACHE[key] = (time.time() + ttl, val)
    if len(_CACHE) > 80:
        now = time.time()
        for k in [k for k, v in _CACHE.items() if v[0] < now]:
            _CACHE.pop(k, None)
    return val


# ----------------------------------------------------------------------
#  HTTP
# ----------------------------------------------------------------------
def _hdr(referer=None, extra=None):
    h = {
        "User-Agent": UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": referer or (_site() + "/"),
        "Origin": _site(),
        "Accept-Encoding": "gzip",
    }
    if extra:
        h.update(extra)
    return h


def _http(url, data=None, headers=None, timeout=20):
    req = urllib.request.Request(url, data=data, headers=headers or _hdr())
    kw = {"timeout": timeout}
    if _SSL_CTX is not None and url.startswith("https"):
        kw["context"] = _SSL_CTX
    try:
        with urllib.request.urlopen(req, **kw) as resp:
            raw = resp.read()
            enc = (resp.headers.get("Content-Encoding") or "").lower()
    except urllib.error.HTTPError as e:
        try:
            raw = e.read()
        except Exception:
            raw = b""
        enc = ""
    except Exception as e:
        print("[jm] http err", url[:90], e)
        return b""
    if "gzip" in enc:
        try:
            raw = gzip.decompress(raw)
        except Exception:
            pass
    return raw or b""


def _get_text(url, headers=None, timeout=20):
    try:
        return _http(url, None, headers, timeout).decode("utf-8", "ignore")
    except Exception:
        return ""


# ----------------------------------------------------------------------
#  站点接口（请求/响应都是 AES-256-CBC + gzip，密钥由 requestId 派生）
# ----------------------------------------------------------------------
def _api_key(rid):
    return hmac.new(API_SECRET.encode("utf-8"),
                    bytes.fromhex(rid.replace("-", "")),
                    hashlib.sha256).digest()


def _api_call(path, params, token=""):
    rid = str(uuid.uuid4())
    body = {"data": params or {}, "token": token or "", "deviceId": _STATE["device_id"]}
    plain = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    payload = gzip.compress(plain)
    key = _api_key(rid)
    iv = uuid.uuid4().bytes
    blob = iv + aes_cbc_encrypt(key, iv, payload)
    text = base64.b64encode(blob).decode("ascii")
    headers = _hdr(extra={
        "Content-Type": "text/plain",
        "time": str(int(time.time() * 1000))[:11],
        "version": "1.0.0",
        "deviceType": "web",
        "requestId": rid,
        "language": "zh-cn",
    })
    raw = _http(_site() + API_PATH + path, text.encode("ascii"), headers, 25)
    if not raw:
        return None
    try:
        blob = base64.b64decode(raw.strip())
        iv2, ct = blob[:16], blob[16:]
        dec = aes_cbc_decrypt(key, iv2, ct)
        if dec[:2] == b"\x1f\x8b":
            dec = gzip.decompress(dec)
        return json.loads(dec.decode("utf-8", "ignore"))
    except Exception as e:
        print("[jm] api decode err", path, e)
        return None


def _ensure_device(force=False):
    with _STATE["lock"]:
        if _STATE["device_id"] and _STATE["logged"] and not force:
            return
        if not _STATE["device_id"] or force:
            _STATE["device_id"] = "".join(
                random.choice(string.ascii_letters + string.digits) for _ in range(22))
        try:
            res = _api_call("/login/device", {"channel_code": None, "share_code": None},
                            _STATE["token"] if not force else "")
            if isinstance(res, dict) and res.get("status") == "y":
                d = res.get("data") or {}
                if isinstance(d, dict):
                    _STATE["token"] = str(d.get("token") or "")
        except Exception as e:
            print("[jm] device err", e)
        _STATE["logged"] = True


def _api(path, params=None):
    _ensure_device()
    res = _api_call(path, params or {}, _STATE["token"])
    if isinstance(res, dict) and res.get("status") == "y":
        return res.get("data")
    # 2001 = 安全性错误 → 换设备号重新注册再打一次
    try:
        _ensure_device(force=True)
        res = _api_call(path, params or {}, _STATE["token"])
        if isinstance(res, dict) and res.get("status") == "y":
            return res.get("data")
    except Exception:
        pass
    if isinstance(res, dict):
        print("[jm] api fail", path, res.get("errorCode"), res.get("error"))
    return None


# ----------------------------------------------------------------------
#  图片密钥（img_key）—— 封面/内页 .bnc 都是 AES-128-ECB(img_key)
# ----------------------------------------------------------------------
def _img_key():
    if _STATE["img_key"]:
        return _STATE["img_key"]
    for _ in range(3):
        try:
            html = _get_text(_site() + "/")
            m = re.search(r'"img_key"\s*:\s*(\d+)', html or "")
            m2 = re.search(r'id="__NUXT_DATA__"[^>]*>(.*?)</script>', html or "", re.S)
            if m and m2:
                arr = json.loads(m2.group(1))
                idx = int(m.group(1))
                if 0 <= idx < len(arr) and isinstance(arr[idx], str) and len(arr[idx]) == 16:
                    _STATE["img_key"] = arr[idx]
                    return _STATE["img_key"]
        except Exception as e:
            print("[jm] img_key err", e)
    _STATE["img_key"] = IMG_KEY_DEFAULT
    return _STATE["img_key"]


def _img_ct(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return "image/jpeg"


def _decrypt_img(raw):
    if not raw:
        return None
    if raw[:2] == b"\xff\xd8" or raw[:8] == b"\x89PNG\r\n\x1a\n":
        return raw
    try:
        pt = aes_ecb_decrypt(_img_key().encode("utf-8"), raw, True)
    except Exception as e:
        print("[jm] img decrypt err", e)
        return None
    if not pt:
        return None
    if pt[:2] == b"\xff\xd8":
        i = pt.rfind(b"\xff\xd9")
        return pt[:i + 2] if i > 0 else pt
    if pt[:8] == b"\x89PNG\r\n\x1a\n":
        i = pt.rfind(b"IEND")
        return pt[:i + 8] if i > 0 else pt
    if pt[:4] == b"RIFF" or pt[:6] in (b"GIF87a", b"GIF89a"):
        return pt
    return None


def _img_put(url, data):
    global _IMG_BYTES
    with _STATE["lock"]:
        old = _IMG_CACHE.get(url)
        if old:
            _IMG_BYTES -= len(old[0])
        _IMG_CACHE[url] = (data, time.time())
        _IMG_BYTES += len(data)
        while _IMG_BYTES > _IMG_MAX_BYTES and _IMG_CACHE:
            k = min(_IMG_CACHE, key=lambda x: _IMG_CACHE[x][1])
            _IMG_BYTES -= len(_IMG_CACHE.pop(k)[0])


def _img_get(url):
    """取图（加密的先解），带内存缓存"""
    hit = _IMG_CACHE.get(url)
    if hit and time.time() - hit[1] <= _IMG_TTL:
        return hit[0]
    raw = _http(url, None, _hdr(referer=_site() + "/"), 25)
    if not raw:
        return None
    data = _decrypt_img(raw)
    if not data:
        return None
    _img_put(url, data)
    return data


_PROXY_STATE = {"base": None}


def _pic(url, prefix=None):
    """图片地址 → 走壳的本地代理（由 localProxy 解密后返回）"""
    if not url:
        return ""
    url = str(url).strip()
    if url.startswith("//"):
        url = "https:" + url
    if ".bnc" not in url.lower():
        return url
    base = prefix or _PROXY_STATE.get("base") or "proxy://do=py&url="
    return base + quote(url, safe="")


# ----------------------------------------------------------------------
#  Spider
# ----------------------------------------------------------------------
class Spider(Spider):
    """禁漫天堂（jmtt666.com）漫画源 —— TVBox / 影视仓 / 皮卡丘 通用"""

    def getName(self):
        return "禁漫天堂"

    def getDependence(self):
        return []

    def _ensure_proxy(self):
        """问壳要它的本地代理地址；拿不到就用 proxy://do=py 这种写法"""
        if _PROXY_STATE.get("base"):
            return
        base = "proxy://do=py&url="
        try:
            fn = getattr(self, "getProxyUrl", None)
            if callable(fn):
                for args in ((True,), ()):
                    try:
                        u = fn(*args)
                    except Exception:
                        continue
                    u = str(u or "").strip()
                    if not u:
                        continue
                    if "?" in u:
                        base = u.rstrip("&") + "&url="
                    else:
                        base = u.rstrip("?") + "?do=py&url="
                    break
        except Exception:
            pass
        _PROXY_STATE["base"] = base

    def init(self, extend=""):
        self._ensure_proxy()
        if isinstance(extend, str) and extend.strip().startswith("{"):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = dict()
        if isinstance(extend, dict):
            h = str(extend.get("host") or extend.get("url") or "").strip()
            if h:
                if not h.startswith("http"):
                    h = "https://" + h
                _STATE["site"] = h.rstrip("/")

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    def getHeader(self):
        return _hdr()

    # ------------------------------ 工具 ------------------------------
    @staticmethod
    def _norm(it):
        if not isinstance(it, dict):
            return None
        vid = it.get("id") or it.get("_id") or ""
        name = str(it.get("name") or "").strip()
        if not vid or not name:
            return None
        pic = it.get("img") or it.get("img_x") or ""
        remark = str(it.get("sub_name") or it.get("category") or "").strip()
        return {
            "vod_id": str(vid),
            "vod_name": name,
            "vod_pic": _pic(pic),
            "vod_remarks": remark,
        }

    def _daily_items(self):
        ip = _cache_get("index") or _cache_put("index", 600, _api("/comics/indexPage", {"show_seo": 1}) or {})
        blocks = (ip or {}).get("block_list") or []
        wd = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
        today = wd[time.gmtime(time.time() + 8 * 3600).tm_wday]
        out, fallback = [], []
        for b in blocks:
            if str(b.get("id")) == "13":
                for g in b.get("items") or []:
                    items = g.get("items") or []
                    fallback += items
                    if str(g.get("name") or "").strip() == today:
                        out += items
                if out:
                    return out
        return fallback[:24]

    def _blocks(self):
        """站点专题块（indexPage 的 block_list + middle_comics）"""
        ip = _cache_get("index") or _cache_put("index", 600, _api("/comics/indexPage", {"show_seo": 1}) or {})
        out, seen = [], set()
        for b in (ip or {}).get("block_list") or []:
            bid = str(b.get("id") or "")
            if not bid or bid == "-1":
                continue
            nm = re.split(r"[\s\uFE0F]+", str(b.get("name") or "").strip())[0] or "专题"
            if not nm or nm in seen:
                continue
            seen.add(nm)
            out.append({"type_id": "block:" + bid, "type_name": nm})
        for m in (ip or {}).get("middle_comics") or []:
            bid = str(m.get("id") or "")
            nm = str(m.get("name") or "").strip()
            if not bid or not nm or nm in seen:
                continue
            seen.add(nm)
            out.append({"type_id": "block:" + bid, "type_name": nm})
        return out

    def _tag_groups(self, refresh=False):
        key = "cats_meta"
        d = None if refresh else _cache_get(key)
        if not d:
            d = _api("/comics/cats", {
                "isall": "1", "tag_id": 0, "country": "all", "atrribute": "all",
                "process": 2, "update_date": "0", "sort": "recommend",
                "page": 1, "page_size": 18,
            }) or {}
            _cache_put(key, 3600, d)
        return ((d or {}).get("querys") or {}).get("category") or {}

    def _group_first_tag(self, group):
        tags = self._tag_groups().get(group) or []
        if not tags:
            self._tag_groups(refresh=True)
            tags = self._tag_groups().get(group) or []
        if not tags:
            return None
        return tags[0].get("id")

    # ------------------------------ 首页 ------------------------------
    def homeContent(self, filter=None):
        self._ensure_proxy()
        cats = [
            {"type_id": "all", "type_name": "全部"},
            {"type_id": "country:japan", "type_name": "日漫"},
            {"type_id": "country:korean", "type_name": "韩漫"},
            {"type_id": "country:china", "type_name": "国漫"},
            {"type_id": "tag:217", "type_name": "同人"},
            {"type_id": "tag:152", "type_name": "写真"},
            {"type_id": "tag:151", "type_name": "腐漫"},
            {"type_id": "tag:75", "type_name": "Cosplay"},
        ]
        try:
            cats += self._blocks()
        except Exception as e:
            print("[jm] blocks err", e)

        groups = {}
        try:
            groups = self._tag_groups()
            for g in groups:
                if g in ("日漫", "韩漫", "国漫", "同人", "写真", "腐漫", "色图"):
                    continue
                cats.append({"type_id": "grp:" + g, "type_name": g})
        except Exception as e:
            print("[jm] groups err", e)

        filters = {}
        state = [{"key": "process", "name": "状态", "value": [
            {"n": "全部", "v": "2"}, {"n": "连载中", "v": "0"}, {"n": "已完结", "v": "1"}]}]
        sort = [{"key": "sort", "name": "排序", "value": [
            {"n": "人气最高", "v": "recommend"}, {"n": "评分最高", "v": "hot"},
            {"n": "最新上架", "v": "new"}]}]
        week = [{"key": "update_date", "name": "更新日", "value": [
            {"n": "全部", "v": "0"}, {"n": "周一", "v": "1"}, {"n": "周二", "v": "2"},
            {"n": "周三", "v": "3"}, {"n": "周四", "v": "4"}, {"n": "周五", "v": "5"},
            {"n": "周六", "v": "6"}, {"n": "周日", "v": "7"}]}]
        country = [{"key": "country", "name": "地区", "value": [
            {"n": "全部", "v": "all"}, {"n": "国漫", "v": "china"},
            {"n": "日漫", "v": "japan"}, {"n": "韩漫", "v": "korean"}]}]

        contexts = [("all", country + state + sort + week)]
        for t in ("country:japan", "country:korean", "country:china"):
            contexts.append((t, state + sort + week))
        for t in ("tag:217", "tag:152", "tag:151", "tag:75"):
            contexts.append((t, state + sort))
        for tid, fl in contexts:
            filters[tid] = fl
        for g, tags in (groups or {}).items():
            if not tags:
                continue
            filters["grp:" + g] = [{
                "key": "tag", "name": "标签",
                "value": [{"n": str(x.get("name") or ""), "v": str(x.get("id") or "")}
                          for x in tags[:80]],
            }]

        out = {"class": cats, "filters": filters}
        try:
            out["list"] = self.homeVideoContent().get("list") or []
        except Exception:
            out["list"] = []
        return out

    def homeVideoContent(self):
        try:
            vlist = []
            for it in self._daily_items():
                v = self._norm(it)
                if v:
                    vlist.append(v)
            return {"list": vlist}
        except Exception as e:
            print("[jm] home list err", e)
            return {"list": []}

    # ------------------------------ 分类 ------------------------------
    def _cats_list(self, tag=0, country="all", process=2, update="0",
                   sort="recommend", page=1, size=18):
        d = _api("/comics/cats", {
            "isall": "1", "tag_id": tag, "country": country, "atrribute": "all",
            "process": process, "update_date": str(update), "sort": sort,
            "page": page, "page_size": size,
        })
        inner = (d or {}).get("data") if isinstance(d or {}, dict) else None
        if not isinstance(inner, dict):
            inner = {}
        comics = inner.get("comics") or []
        vlist = [v for v in (self._norm(x) for x in comics) if v]
        try:
            total = int(inner.get("total") or 0)
        except Exception:
            total = len(vlist)
        try:
            pagecount = int(inner.get("last_page") or 1)
        except Exception:
            pagecount = 1
        return {"list": vlist, "page": page, "pagecount": max(pagecount, 1),
                "limit": size, "total": total}

    def _block_list(self, bid, page=1, size=18):
        if bid == "13":
            items = self._daily_items()
            vlist = [v for v in (self._norm(x) for x in items) if v]
            return {"list": vlist, "page": 1, "pagecount": 1, "limit": len(vlist), "total": len(vlist)}
        d = _api("/comics/blockDetail", {
            "id": bid, "page": page, "page_size": size, "ad_code": "app_data_list"}) or {}
        items = d.get("items") or []
        vlist = [v for v in (self._norm(x) for x in items) if v]
        try:
            total = int(d.get("count") or 0) or len(vlist)
        except Exception:
            total = len(vlist)
        try:
            psize = int(d.get("pageSize") or size)
        except Exception:
            psize = size
        pagecount = max(1, (total + psize - 1) // psize) if total else 1
        return {"list": vlist, "page": page, "pagecount": pagecount,
                "limit": psize, "total": total}

    def categoryContent(self, tid, pg, filter=None, extend=None):
        self._ensure_proxy()
        try:
            page = max(int(pg or 1), 1)
        except Exception:
            page = 1
        tid = str(tid or "").strip()
        ext = dict(extend) if isinstance(extend, dict) else {}
        if isinstance(filter, dict):
            for k, v in filter.items():
                ext.setdefault(k, v)

        country = str(ext.get("country") or "all")
        process = ext.get("process", 2)
        sort = str(ext.get("sort") or "recommend")
        update = str(ext.get("update_date") or "0")
        try:
            tag = int(ext.get("tag") or 0)
        except Exception:
            tag = 0

        try:
            if tid == "all":
                return self._cats_list(tag, country, process, update, sort, page)
            if tid.startswith("country:"):
                return self._cats_list(tag, tid.split(":", 1)[1], process, update, sort, page)
            if tid.startswith("tag:"):
                try:
                    tag = int(tid.split(":", 1)[1])
                except Exception:
                    tag = 0
                return self._cats_list(tag, country, process, update, sort, page)
            if tid.startswith("block:"):
                return self._block_list(tid.split(":", 1)[1], page)
            if tid.startswith("grp:"):
                group = tid.split(":", 1)[1]
                if not tag:
                    tag = self._group_first_tag(group)
                try:
                    tag = int(tag or 0)
                except Exception:
                    tag = 0
                return self._cats_list(tag, country, process, update, sort, page)
            return self._cats_list(0, country, process, update, sort, page)
        except Exception as e:
            print("[jm] category err", tid, e)
            return {"list": [], "page": page, "pagecount": 1, "limit": 0, "total": 0}

    # ------------------------------ 搜索 ------------------------------
    def searchContent(self, key, quick=False, pg="1"):
        self._ensure_proxy()
        try:
            page = max(int(pg or 1), 1)
        except Exception:
            page = 1
        kw = str(key or "").strip()
        result = {"list": [], "page": page, "pagecount": 1, "limit": 20, "total": 0}
        if not kw:
            return result
        d = _api("/search/comics", {"keywords": kw, "page": page, "page_size": 20}) or {}
        items = d.get("data") if isinstance(d.get("data"), list) else []
        vlist = [v for v in (self._norm(x) for x in items) if v]
        try:
            total = int(d.get("total") or 0) or len(vlist)
        except Exception:
            total = len(vlist)
        try:
            last = int(d.get("last_page") or 0)
        except Exception:
            last = 0
        pagecount = last or max(1, (total + 19) // 20)
        result.update({"list": vlist, "page": page, "pagecount": max(pagecount, 1),
                       "limit": 20, "total": total})
        return result

    def searchContentPage(self, key, quick=False, pg="1", size="20"):
        return self.searchContent(key, quick, pg)

    # ------------------------------ 详情 ------------------------------
    def _detail(self, vid):
        vid = str(vid or "").strip()
        m = re.search(r"/comic/detail/([0-9a-z]+)", vid)
        if m:
            vid = m.group(1)
        key = "detail:" + vid
        d = _cache_get(key)
        if d:
            return d
        d = _api("/comics/detail", {"id": vid})
        if d:
            _cache_put(key, 600, d)
        return d

    def detailContent(self, ids):
        self._ensure_proxy()
        try:
            raw = ids[0] if isinstance(ids, (list, tuple)) else ids
            vid = str(raw or "").strip()
            if "||" in vid:
                vid = vid.split("||", 1)[0]
            if "$" in vid:
                vid = vid.split("$")[-1]
            d = self._detail(vid)
            if not d:
                return {"list": []}

            chapters = d.get("chapter") or []
            plays = []
            for c in chapters:
                cid = str(c.get("id") or "").strip()
                cname = str(c.get("name") or "正文").replace("$", " ").strip() or "正文"
                if not cid:
                    continue
                plays.append("%s$%s||%s" % (cname, str(d.get("id") or vid), cid))
            tags = d.get("tags") or []
            tag_txt = " ".join([str(t.get("name") or "") for t in tags if isinstance(t, dict)])

            desc = str(d.get("description") or "").strip()
            score = str(d.get("score") or "").strip()

            vod = {
                "vod_id": str(d.get("id") or vid),
                "vod_name": str(d.get("name") or "").strip(),
                "vod_pic": _pic(d.get("img") or ""),
                "type_name": str(d.get("category") or ""),
                "vod_remarks": str(d.get("sub_name") or ""),
                "vod_content": (desc + ("\n标签: " + tag_txt if tag_txt else "")).strip(),
                "vod_play_from": "禁漫天堂",
                "vod_play_url": "#".join(plays),
                "vod_score": score,
            }
            y = str(d.get("first_publish_date") or "")
            if len(y) >= 4 and y[:4].isdigit():
                vod["vod_year"] = y[:4]
            return {"list": [vod]}
        except Exception as e:
            print("[jm] detail err", e)
            return {"list": []}

    # ------------------------------ 播放（漫画图片） ------------------------------
    def playerContent(self, flag, id, vipFlags=None):
        self._ensure_proxy()
        out = {"parse": 0, "playUrl": "", "url": "", "header": ""}
        try:
            raw = str(id or "").strip()
            if "$" in raw:
                raw = raw.split("$")[-1]
            if "||" in raw:
                _, chapter_id = raw.split("||", 1)
            else:
                chapter_id = raw
            if not chapter_id:
                return out

            key = "chapter:" + chapter_id
            d = _cache_get(key)
            if not d:
                d = _api("/comics/chapter", {"id": chapter_id})
                if d:
                    _cache_put(key, 600, d)
            pages = (d or {}).get("list") or []
            urls = []
            for p in pages:
                u = ""
                if isinstance(p, dict):
                    u = str(p.get("url") or p.get("img") or "").strip()
                elif isinstance(p, str):
                    u = p.strip()
                if u:
                    urls.append(_pic(u))
            if not urls:
                return out
            out["url"] = "pics://" + "&&".join(urls)
            out["header"] = json.dumps({"User-Agent": UA, "Referer": _site() + "/"},
                                       ensure_ascii=False)
            return out
        except Exception as e:
            print("[jm] player err", e)
            return out

    # ------------------------------ 本地代理（解密图片） ------------------------------
    @staticmethod
    def _one(v):
        if isinstance(v, (list, tuple)):
            return v[0] if v else ""
        return v

    def localProxy(self, param):
        try:
            if isinstance(param, str):
                t = param.strip()
                if t.startswith("{") or t.startswith("["):
                    try:
                        param = json.loads(t)
                    except Exception:
                        param = {}
                else:
                    param = dict(parse_qsl(t.lstrip("?")))
            if not isinstance(param, dict):
                param = dict(param or {})
            url = self._one(param.get("url") or param.get("u") or "")
            url = unquote(str(url or "")).strip()
            if not url:
                return [404, "text/plain", b""]
            if url.startswith("//"):
                url = "https:" + url
            if not url.startswith("http"):
                m = re.search(r"(https?://[^\s&]+)", url)
                if m:
                    url = m.group(1)
            data = _img_get(url)
            if not data:
                return [404, "text/plain", b""]
            return [200, _img_ct(data), data]
        except Exception as e:
            print("[jm] proxy err", e)
            return [404, "text/plain", b""]


# ==================== 本地自测 ====================
if __name__ == "__main__":
    sp = Spider()
    home = sp.homeContent(True)
    print("分类数量:", len(home["class"]))
    for c in home["class"][:60]:
        print("  ", c["type_id"], c["type_name"])
    hv = sp.homeVideoContent()
    print("首页条目:", len(hv["list"]))
    if hv["list"]:
        print("  第一条:", hv["list"][0])
    cat = sp.categoryContent("country:japan", "1", None, {"sort": "recommend"})
    print("分类条目:", len(cat["list"]), "总页:", cat["pagecount"], "总数:", cat["total"])
    sr = sp.searchContent("原神", False, "1")
    print("搜索结果:", len(sr["list"]), "总数:", sr["total"])
    if sr["list"]:
        det = sp.detailContent([sr["list"][0]["vod_id"]])
        if det["list"]:
            v = det["list"][0]
            print("详情:", v["vod_name"], "章节数:", len(v["vod_play_url"].split("#")))
            if v["vod_play_url"]:
                pl = sp.playerContent("禁漫天堂", v["vod_play_url"].split("#")[0], [])
                print("图片数:", pl["url"].count("&&") + 1 if pl["url"] else 0)
