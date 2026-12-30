# -*- coding: utf-8 -*-
# 98堂 TVBox Spider
# 作者：海豚佬
"""
结构（2026-12-29 实测 98tang.cyou，免登录）：
- 入口 302 跳随机子域名，页面是 Vue SPA，数据走接口
  https://api-v2.2028ios.top/api.php?action=vod&ac=detail&pg=&pagesize=20&t=&wd=&order=
  响应 AES-256-GCM 加密（key=SHA256(前端 JS 里的 secret)，version2 带 gzip），
  本文件纯 Python 解密，不依赖 cryptography。
- 一级分类：国产/日本/欧美/动漫/AI短剧，二级为子分类（父级 id 接口查不到
  数据，默认第一个二级）。接口里为空的分类不收。
- 列表每页 20 条，接口直接给 pagecount/total；详情 ac=detail&ids=，
  vod_play_from/url 为 MacCMS 格式，多集 # 分隔，m3u8 直链
  （jpxm3u8.com / aim3u8.vip 两簇逐类首条实测播放列表 200、分片 206）。
- 搜索 wd=关键词。封面 jpxjpg15.cyou 实测 image/*；AI短剧封面域名
  98jpg1.vip 本机出口连不上，未验证，保留原图地址。
"""
import sys
import json
import gzip
import base64
import hashlib
from urllib.parse import urlencode

try:
    import requests
except Exception:
    requests = None

AUTHOR = "海豚佬"

try:
    sys.path.append("..")
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        def getProxyUrl(self):
            return ""

        def localProxy(self, param=None, *args, **kwargs):
            return [404, "text/plain", b"", None]

        def init(self, extend=""):
            return self

        def destroy(self):
            return None


# ---- 纯 Python AES-256-GCM 解密（接口响应加密用）----
def _gf_mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else (a << 1) & 0xFF
        b >>= 1
    return r


_SBOX = []
for _i in range(256):
    _inv = 0
    if _i:
        for _j in range(1, 256):
            if _gf_mul(_i, _j) == 1:
                _inv = _j
                break
    _s = _inv
    _x = _inv
    for _ in range(4):
        _x = ((_x << 1) | (_x >> 7)) & 0xFF
        _s ^= _x
    _SBOX.append((_s ^ 0x63) & 0xFF)
_RCON = [1, 2, 4, 8, 16, 32, 64, 128, 27, 54, 108, 216, 171, 77]


def _aes_key_expand(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [list(key[i * 4:i * 4 + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = [_SBOX[t[1]] ^ _RCON[i // nk - 1], _SBOX[t[2]],
                 _SBOX[t[3]], _SBOX[t[0]]]
        elif nk > 6 and i % nk == 4:
            t = [_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return w, nr


def _xtime(a):
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else (a << 1) & 0xFF


def _aes_block(w, nr, block):
    s = [block[i] ^ w[i // 4][i % 4] for i in range(16)]
    for rnd in range(1, nr + 1):
        s = [_SBOX[b] for b in s]
        s = [s[((i // 4 + i % 4) % 4) * 4 + i % 4] for i in range(16)]
        if rnd < nr:
            out = [0] * 16
            for c in range(4):
                a = s[c * 4:c * 4 + 4]
                out[c * 4 + 0] = _xtime(a[0]) ^ (_xtime(a[1]) ^ a[1]) ^ a[2] ^ a[3]
                out[c * 4 + 1] = a[0] ^ _xtime(a[1]) ^ (_xtime(a[2]) ^ a[2]) ^ a[3]
                out[c * 4 + 2] = a[0] ^ a[1] ^ _xtime(a[2]) ^ (_xtime(a[3]) ^ a[3])
                out[c * 4 + 3] = (_xtime(a[0]) ^ a[0]) ^ a[1] ^ a[2] ^ _xtime(a[3])
            s = out
        s = [s[i] ^ w[rnd * 4 + i // 4][i % 4] for i in range(16)]
    return bytes(s)


def _ghash(h, data):
    def mul(x, y):
        z = 0
        v = y
        for i in range(128):
            if (x >> (127 - i)) & 1:
                z ^= v
            if v & 1:
                v = (v >> 1) ^ (0xE1 << 120)
            else:
                v >>= 1
        return z
    hint = int.from_bytes(h, "big")
    y = 0
    for i in range(0, len(data), 16):
        blk = data[i:i + 16]
        blk = blk + b"\x00" * (16 - len(blk))
        y = mul(y ^ int.from_bytes(blk, "big"), hint)
    return y


def _aes_gcm_decrypt(key, iv, data, tag):
    w, nr = _aes_key_expand(key)
    h = _aes_block(w, nr, b"\x00" * 16)
    j0 = iv + b"\x00\x00\x00\x01"
    lens = (0).to_bytes(8, "big") + (len(data) * 8).to_bytes(8, "big")
    pad = b"\x00" * ((16 - len(data) % 16) % 16)
    s = _ghash(h, data + pad + lens)
    expect = bytes(a ^ b for a, b in
                   zip(_aes_block(w, nr, j0), s.to_bytes(16, "big")))
    if expect != tag:
        raise ValueError("GCM tag mismatch")
    out = bytearray()
    counter = int.from_bytes(j0, "big")
    for i in range(0, len(data), 16):
        counter = (counter & ~0xFFFFFFFF) | ((counter + 1) & 0xFFFFFFFF)
        ks = _aes_block(w, nr, counter.to_bytes(16, "big"))
        out.extend(a ^ b for a, b in zip(data[i:i + 16], ks))
    return bytes(out)


class Spider(_BaseSpider):
    AUTHOR = "海豚佬"
    name = "98堂"
    api = "https://api-v2.2028ios.top/api.php"
    secret = "c229dd8891019b086ad8a4ce7fdaca64"
    header = {
        "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                      "Mobile/15E148 Safari/604.1",
        "Accept": "application/json",
        "Referer": "https://98tang.cyou/",
    }

    CATS = [
        ("1", "国产", [("8", "偷拍自拍"), ("9", "国产大制作"), ("10", "乱伦毁三观"),
                       ("11", "嫖妓全过程"), ("12", "淫乱学生妹"), ("13", "黑料不打烊"),
                       ("14", "监控摄像头"), ("15", "主播网红")]),
        ("2", "日本", [("20", "高清无码"), ("21", "中文字幕")]),
        ("3", "欧美", [("23", "媚黑母狗"), ("28", "燃烧荷尔蒙")]),
        ("4", "动漫", [("31", "3D动漫"), ("32", "剧情故事"),
                       ("35", "激情中字")]),
        ("42", "AI短剧", []),
    ]
    PAGE_SIZE = 20
    _sess = None

    def __init__(self, *args, **kwargs):
        try:
            super().__init__(*args, **kwargs)
        except Exception:
            pass
        self.name = "98堂"
        self.headers = self.header
        if requests is not None:
            try:
                self._sess = requests.Session()
            except Exception:
                self._sess = None

    def init(self, extend=""):
        return self

    def destroy(self, *args, **kwargs):
        return None

    def _api(self, params):
        url = self.api + "?" + urlencode(params)
        text = ""
        for _ in range(3):
            try:
                if self._sess is not None:
                    r = self._sess.get(url, headers=self.header, timeout=20)
                    text = r.text
                else:
                    import urllib.request
                    req = urllib.request.Request(url, headers=self.header)
                    with urllib.request.urlopen(req, timeout=20) as resp:
                        text = resp.read().decode("utf-8", "ignore")
                if text:
                    break
            except Exception:
                text = ""
        if not text:
            return {}
        try:
            j = json.loads(text)
        except Exception:
            return {}
        if isinstance(j, dict) and j.get("encrypted") == 1:
            try:
                key = hashlib.sha256(self.secret.encode()).digest()
                pt = _aes_gcm_decrypt(
                    key, base64.b64decode(j["iv"]),
                    base64.b64decode(j["data"]), base64.b64decode(j["tag"]))
                if j.get("compression") == "gzip":
                    pt = gzip.decompress(pt)
                j = json.loads(pt.decode("utf-8"))
            except Exception:
                return {}
        data = j.get("data") if isinstance(j, dict) else None
        return data if isinstance(data, dict) else {}

    def _vod(self, pg=1, t="", wd="", ids=""):
        params = {"action": "vod", "ac": "detail", "pg": pg,
                  "pagesize": self.PAGE_SIZE, "t": t, "wd": wd, "order": ""}
        if ids:
            params = {"action": "vod", "ac": "detail", "ids": ids}
        return self._api(params)

    @staticmethod
    def _items(data):
        out = []
        for it in (data.get("list") or []):
            if not it.get("vod_id"):
                continue
            out.append({
                "vod_id": str(it["vod_id"]),
                "vod_name": it.get("vod_name") or "",
                "vod_pic": it.get("vod_pic") or "",
                "vod_remarks": it.get("vod_remarks") or it.get("vod_year") or "",
                "vod_year": it.get("vod_year") or "",
                "vod_area": it.get("vod_area") or "",
            })
        return out

    def _page(self, data, pg):
        items = self._items(data)
        total = int(data.get("total") or 0)
        pagecount = int(data.get("pagecount") or 0)
        if not pagecount:
            pagecount = max(1, (total + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        return {"list": items, "page": int(pg), "pagecount": pagecount,
                "limit": self.PAGE_SIZE, "total": total}

    def homeContent(self, filter=None, *args, **kwargs):
        classes, filters = [], {}
        for tid, name, subs in self.CATS:
            classes.append({"type_id": tid, "type_name": name})
            if subs:
                filters[tid] = [{"key": "sub", "name": "分类",
                                 "value": [{"n": n, "v": v} for v, n in subs]}]
        data = self._vod(pg=1)
        return {"class": classes, "filters": filters,
                "list": self._items(data)}

    def homeVideoContent(self, *args, **kwargs):
        return {"list": self._items(self._vod(pg=1))}

    def categoryContent(self, tid, pg=1, filter=None, extend=None,
                        *args, **kwargs):
        tid = str(tid)
        sub = ""
        if isinstance(extend, dict):
            sub = str(extend.get("sub") or "")
        cat = next((c for c in self.CATS if c[0] == tid), None)
        if cat and cat[2]:
            valid = [v for v, _ in cat[2]]
            t = sub if sub in valid else valid[0]
        else:
            t = tid
        return self._page(self._vod(pg=int(pg), t=t), pg)

    def searchContent(self, key, quick=False, pg="1", *args, **kwargs):
        return self._page(self._vod(pg=int(pg), wd=str(key or "")), pg)

    def detailContent(self, ids, *args, **kwargs):
        vid = ids[0] if isinstance(ids, (list, tuple)) else ids
        data = self._vod(ids=str(vid))
        lst = data.get("list") or []
        if not lst:
            return {"list": []}
        it = lst[0]
        return {"list": [{
            "vod_id": str(it.get("vod_id") or vid),
            "vod_name": it.get("vod_name") or "",
            "vod_pic": it.get("vod_pic") or "",
            "vod_remarks": it.get("vod_remarks") or "",
            "vod_year": it.get("vod_year") or "",
            "vod_area": it.get("vod_area") or "",
            "vod_actor": it.get("vod_actor") or "",
            "vod_director": it.get("vod_director") or "",
            "vod_content": it.get("vod_content") or it.get("vod_blurb") or "",
            "vod_play_from": it.get("vod_play_from") or "98堂",
            "vod_play_url": it.get("vod_play_url") or "",
        }]}

    def playerContent(self, flag, id, vipFlags=None, *args, **kwargs):
        return {"parse": 0, "url": str(id or ""),
                "header": {"User-Agent": self.header["User-Agent"],
                           "Referer": "https://98tang.cyou/"}}

    def localProxy(self, param=None, *args, **kwargs):
        return [404, "text/plain", b"", None]
