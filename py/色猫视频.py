# -*- coding: utf-8 -*-
"""
色猫视频 - 影视壳 Spider（海阔 / 蜂蜜 / 鱼壳 / TVBox 通用）
兼容：蜂蜜 / 鱼壳 / 默影视 / OK / PeekPro（FongMi / TVBox py 规则）

站点：https://www.semao473.xyz/
页面：苹果CMS 网页版（/index.php/vod/{type,detail,play}/...），官方 api.php 已关，
      所以列表/详情走网页解析。
播放：播放页里 player_aaaa 的 url 就是 m3u8 直链（明文），
      但需带 Referer=站点首页 才能拉，播放时脚本自动加头。
图片：站点页面 data-src 里的 .jpg 是占位图（所以所有封面都一样），真封面在
      .enc（AES-GCM 加密，密钥/令牌写在页面的内联脚本里）。脚本里自带解密，
      起一个 127.0.0.1 的小服务把解出来的图回给壳。
"""
import base64
import html as _html
import json
import re
import threading
import time
from urllib.parse import quote, unquote, parse_qsl, urlparse

try:
    import requests
except Exception:
    requests = None
import urllib.request

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        pass

try:
    from urllib3 import disable_warnings
    disable_warnings()
except Exception:
    pass


# ──────────────────── 纯 Python AES + GCM（壳里没装加密库也能解封面） ────────────────────

class _PureAES(object):
    def __init__(self):
        sbox = [0] * 256
        p = q = 1
        while True:
            p = (p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)) & 0xFF
            q ^= (q << 1) & 0xFF
            q ^= (q << 2) & 0xFF
            q ^= (q << 4) & 0xFF
            if q & 0x80:
                q ^= 0x09
            x = q
            for n in (1, 2, 3, 4):
                x ^= ((q << n) | (q >> (8 - n))) & 0xFF
            sbox[p] = (x ^ 0x63) & 0xFF
            if p == 1:
                break
        sbox[0] = 0x63
        inv = [0] * 256
        for i, v in enumerate(sbox):
            inv[v] = i
        self.sbox = sbox
        self.inv = inv
        self.mul = dict((n, [self._gmul(i, n) for i in range(256)])
                        for n in (2, 3, 9, 11, 13, 14))

    @staticmethod
    def _gmul(a, b):
        r = 0
        for _ in range(8):
            if b & 1:
                r ^= a
            hi = a & 0x80
            a = (a << 1) & 0xFF
            if hi:
                a ^= 0x1B
            b >>= 1
        return r

    def expand_key(self, key):
        nk = len(key) // 4
        nr = {4: 10, 6: 12, 8: 14}.get(nk, 10)
        w = [list(key[i:i + 4]) for i in range(0, nk * 4, 4)]
        rcon = 1
        for i in range(nk, 4 * (nr + 1)):
            t = list(w[i - 1])
            if i % nk == 0:
                t = t[1:] + t[:1]
                t = [self.sbox[b] for b in t]
                t[0] ^= rcon
                rcon = self._gmul(rcon, 2)
            elif nk > 6 and i % nk == 4:
                t = [self.sbox[b] for b in t]
            w.append([w[i - nk][j] ^ t[j] for j in range(4)])
        return [sum(w[r * 4:r * 4 + 4], []) for r in range(nr + 1)]

    def _add_rk(self, s, rk):
        for i in range(16):
            s[i] ^= rk[i]

    def encrypt_block(self, blk, rk):
        nr = len(rk) - 1
        s = list(blk)
        self._add_rk(s, rk[0])
        m2, m3 = self.mul[2], self.mul[3]
        for r in range(1, nr):
            for i in range(16):
                s[i] = self.sbox[s[i]]
            for row in range(1, 4):
                idx = [row + 4 * c for c in range(4)]
                vals = [s[i] for i in idx]
                vals = vals[row:] + vals[:row]
                for i, v in zip(idx, vals):
                    s[i] = v
            for c in range(4):
                a0, a1, a2, a3 = s[4 * c:4 * c + 4]
                s[4 * c + 0] = m2[a0] ^ m3[a1] ^ a2 ^ a3
                s[4 * c + 1] = a0 ^ m2[a1] ^ m3[a2] ^ a3
                s[4 * c + 2] = a0 ^ a1 ^ m2[a2] ^ m3[a3]
                s[4 * c + 3] = m3[a0] ^ a1 ^ a2 ^ m2[a3]
            self._add_rk(s, rk[r])
        for i in range(16):
            s[i] = self.sbox[s[i]]
        for row in range(1, 4):
            idx = [row + 4 * c for c in range(4)]
            vals = [s[i] for i in idx]
            vals = vals[row:] + vals[:row]
            for i, v in zip(idx, vals):
                s[i] = v
        self._add_rk(s, rk[nr])
        return bytes(s)


_AES_INST = None


def _aes_inst():
    global _AES_INST
    if _AES_INST is None:
        _AES_INST = _PureAES()
    return _AES_INST


def _gcm_decrypt(key, iv, ct):
    """AES-GCM 解密。装了 cryptography 就用它，没有走纯 Python 计数器模式。"""
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return AESGCM(key).decrypt(iv, ct, None)
    except Exception:
        pass
    try:
        data = ct[:-16]
        if not data:
            return b""
        a = _aes_inst()
        rk = a.expand_key(key)
        j0 = iv + b"\x00\x00\x00\x01"
        out = bytearray()
        ctr = 2
        for i in range(0, len(data), 16):
            ks = a.encrypt_block(j0[:12] + ctr.to_bytes(4, "big"), rk)
            chunk = data[i:i + 16]
            out += bytes(x ^ y for x, y in zip(chunk, ks))
            ctr = (ctr + 1) & 0xFFFFFFFF
        return bytes(out)
    except Exception:
        return b""


# ──────────────────── 本机图片服务（解完密再回给壳） ────────────────────

_IMG_SRV = {"srv": None, "port": 0, "spider": None}


def _start_img_server(spider):
    """在 127.0.0.1 上起个只读小服务，壳来取封面时现场解密返回"""
    try:
        if _IMG_SRV.get("port"):
            _IMG_SRV["spider"] = spider
            return _IMG_SRV["port"]
        from http.server import BaseHTTPRequestHandler, HTTPServer
        try:
            from http.server import ThreadingHTTPServer as _Srv
        except Exception:
            import socketserver as _ss

            class _Srv(_ss.ThreadingMixIn, HTTPServer):
                daemon_threads = True

        class _H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                return

            def do_GET(self):
                try:
                    q = urlparse(self.path).query
                    args = {}
                    for kv in q.split("&"):
                        if "=" in kv:
                            k, v = kv.split("=", 1)
                            args[k] = unquote(v)
                    raw = args.get("u") or ""
                    url = raw
                    if raw and not raw.startswith("http"):
                        try:
                            url = base64.urlsafe_b64decode(
                                raw + "=" * (-len(raw) % 4)).decode("utf-8")
                        except Exception:
                            url = ""
                    sp = _IMG_SRV.get("spider")
                    data = sp._cover_bytes(url) if (sp and url) else b""
                    if not data:
                        self.send_response(404)
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", sp._img_ct(data))
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "max-age=86400")
                    self.end_headers()
                    self.wfile.write(data)
                except Exception:
                    try:
                        self.send_response(500)
                        self.end_headers()
                    except Exception:
                        pass

        srv = _Srv(("127.0.0.1", 0), _H)
        _IMG_SRV["srv"] = srv
        _IMG_SRV["port"] = srv.server_address[1]
        _IMG_SRV["spider"] = spider
        th = threading.Thread(target=srv.serve_forever)
        try:
            th.daemon = True
        except Exception:
            pass
        th.start()
        return _IMG_SRV["port"]
    except Exception as e:
        try:
            print("img server error:", e)
        except Exception:
            pass
        return 0


class Spider(_BaseSpider):
    host = "https://www.semao473.xyz"

    UA = ("Mozilla/5.0 (Linux; Android 13; Pixel 7) "
          "AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/120.0.0.0 Mobile Safari/537.36")

    PAGE_SIZE = 12

    # 首页导航的分类（站点改名/换 id 时以首页实测为准，这里做兜底）
    CATS = [
        {"type_name": "全部", "type_id": "0"},
        {"type_name": "国产精品", "type_id": "96"},
        {"type_name": "网曝黑料", "type_id": "97"},
        {"type_name": "真实乱伦", "type_id": "103"},
        {"type_name": "直播裸聊", "type_id": "135"},
        {"type_name": "国产传媒", "type_id": "106"},
        {"type_name": "糖心vlog", "type_id": "132"},
        {"type_name": "少女萝莉", "type_id": "142"},
        {"type_name": "熟女少妇", "type_id": "143"},
        {"type_name": "国产自拍", "type_id": "123"},
        {"type_name": "群P换妻", "type_id": "139"},
        {"type_name": "酒店探花", "type_id": "144"},
        {"type_name": "偷拍视频", "type_id": "141"},
        {"type_name": "综合强片", "type_id": "136"},
        {"type_name": "醉酒强奸", "type_id": "140"},
        {"type_name": "户外野战", "type_id": "138"},
        {"type_name": "巨乳诱惑", "type_id": "137"},
        {"type_name": "明星换脸", "type_id": "131"},
        {"type_name": "日韩中字", "type_id": "114"},
        {"type_name": "日韩无码", "type_id": "113"},
        {"type_name": "无码素人", "type_id": "133"},
        {"type_name": "无码破解", "type_id": "130"},
        {"type_name": "欧美视频", "type_id": "121"},
    ]

    def __init__(self):
        self.host = Spider.host
        self._s = None
        self._home_cache = (0, "")
        self._detail_cache = {}
        self.filters = {}
        self._img_cache = {}
        self._img_cfg_cache = None
        self._img_srv_port = 0
        self._pic_mode = "auto"

    # ──────────────────── 基础方法 ────────────────────

    def getName(self):
        return "色猫视频"

    def getDependence(self):
        return []

    def init(self, extend=""):
        try:
            e = {}
            if isinstance(extend, str) and extend.strip().startswith("{"):
                e = json.loads(extend)
            elif isinstance(extend, dict):
                e = extend
            h = str(e.get("host") or "").strip().rstrip("/")
            if h.startswith("http"):
                self.host = h
            pm = str(e.get("picmode") or e.get("pic") or "").strip().lower()
            if pm in ("proxy", "local", "auto"):
                self._pic_mode = pm
        except Exception:
            pass
        self.filters = {}
        return None

    def _session(self):
        if self._s is None:
            if requests is None:
                return None
            self._s = requests.Session()
            try:
                self._s.verify = False
            except Exception:
                pass
        return self._s

    def _headers(self, referer=None, extra=None):
        h = {
            "User-Agent": self.UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": referer or (self.host + "/"),
        }
        if extra:
            h.update(extra)
        return h

    def _get(self, url, referer=None, timeout=20, retry=2):
        if url.startswith("/"):
            url = self.host + url
        sess = self._session()
        for _ in range(max(int(retry), 1)):
            try:
                if sess is not None:
                    r = sess.get(url, headers=self._headers(referer), timeout=timeout)
                    return r.text if r.text else ""
                req = urllib.request.Request(url, headers=self._headers(referer))
                r = urllib.request.urlopen(req, timeout=timeout)
                raw = r.read()
                try:
                    return raw.decode("utf-8", "replace")
                except Exception:
                    return raw.decode("latin-1", "replace")
            except Exception:
                time.sleep(0.5)
        return ""

    # ──────────────────── 封面解密 ────────────────────

    _IMG_KEY_B64 = "ptXaGxC0/RVDC1PDq3e/lgkJHYOUK0IBT9se3J1NqsI="
    _IMG_TOKEN = "a8K7mP3xQ9vL2nR5"

    def _img_cfg(self):
        """从页面内联脚本里读密钥/令牌（站方会换），读不到用内置的"""
        if self._img_cfg_cache:
            return self._img_cfg_cache
        key_b64, token = self._IMG_KEY_B64, self._IMG_TOKEN
        try:
            h = self._home() or ""
            m = re.search(r'KEY_BASE64\s*=\s*"([^"]+)"', h)
            if m:
                key_b64 = m.group(1).strip()
            m = re.search(r'DECRYPT_TOKEN\s*=\s*"([^"]+)"', h)
            if m:
                token = m.group(1).strip()
        except Exception:
            pass
        self._img_cfg_cache = (key_b64, token)
        return self._img_cfg_cache

    def _get_bin(self, url, referer=None, timeout=20):
        if url.startswith("/"):
            url = self.host + url
        hd = self._headers(referer)
        hd["Accept"] = "*/*"
        sess = self._session()
        try:
            if sess is not None:
                r = sess.get(url, headers=hd, timeout=timeout)
                return r.content if r.status_code == 200 and r.content else b""
            req = urllib.request.Request(url, headers=hd)
            r = urllib.request.urlopen(req, timeout=timeout)
            return r.read()
        except Exception:
            return b""

    @staticmethod
    def _is_img(head):
        if not head:
            return False
        return (head[:2] == b"\xff\xd8" or head[:8] == b"\x89PNG\r\n\x1a\n"
                or head[:4] == b"RIFF" or head[:6] in (b"GIF87a", b"GIF89a"))

    @staticmethod
    def _img_ct(data):
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return "image/png"
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return "image/webp"
        if data[:6] in (b"GIF87a", b"GIF89a"):
            return "image/gif"
        return "image/jpeg"

    def _cover_bytes(self, u):
        """拿封面真图：页面上的 .jpg 是占位图，真图在 .enc（AES-GCM），这里解开"""
        u = str(u or "").strip()
        if not u:
            return b""
        if u.startswith("//"):
            u = "https:" + u
        if not u.startswith("http"):
            return b""
        now = time.time()
        hit = self._img_cache.get(u)
        if hit and now - hit[1] < 1800:
            return hit[0]

        data = b""
        try:
            if ".enc" in u:
                enc_url = u
            else:
                enc_url = re.sub(r"\.(?:jpg|jpeg|png|webp|gif)(?=($|[?#]))",
                                 ".enc", u, flags=re.I)
                _kb, token = self._img_cfg()
                enc_url = enc_url + ("&" if "?" in enc_url else "?") + "decrypt=" + token

            raw = self._get_bin(enc_url)
            if raw and self._is_img(raw[:8]):
                data = raw
            elif raw and len(raw) > 28:
                key_b64, _tk = self._img_cfg()
                keys = []
                try:
                    keys.append(base64.b64decode(key_b64))
                except Exception:
                    pass
                try:
                    keys.append(base64.b64decode(self._IMG_KEY_B64))
                except Exception:
                    pass
                for k in keys:
                    if len(k) not in (16, 24, 32):
                        continue
                    pt = _gcm_decrypt(k, raw[:12], raw[12:])
                    if pt and self._is_img(pt[:8]):
                        data = pt
                        break
            if not data:
                # 兜底：老图可能没加密，直接拿原链
                raw2 = self._get_bin(u)
                if raw2 and self._is_img(raw2[:8]):
                    data = raw2
        except Exception as e:
            try:
                print("cover error:", e)
            except Exception:
                pass

        if data:
            self._img_cache[u] = (data, now)
            if len(self._img_cache) > 300:
                try:
                    self._img_cache.clear()
                except Exception:
                    pass
        return data

    def _pic(self, u):
        """给壳的封面地址：走本机小服务解密后再回给壳"""
        u = str(u or "").strip()
        if not u:
            return ""
        if u.startswith("//"):
            u = "https:" + u
        if not u.startswith("http"):
            return u
        if u.startswith("http://127.0.0.1"):
            return u
        if self._pic_mode == "proxy":
            return "proxy://do=py&url=" + quote(u, safe="")
        try:
            if not self._img_srv_port:
                self._img_srv_port = _start_img_server(self)
            if self._img_srv_port:
                b = base64.urlsafe_b64encode(u.encode("utf-8")).decode("ascii").rstrip("=")
                return "http://127.0.0.1:%d/img?u=%s" % (self._img_srv_port, b)
        except Exception as e:
            try:
                print("pic error:", e)
            except Exception:
                pass
        return "proxy://do=py&url=" + quote(u, safe="")

    # ──────────────────── 解析工具 ────────────────────

    @staticmethod
    def _clean(s):
        if not s:
            return ""
        s = re.sub(r"<[^>]+>", "", s)
        s = _html.unescape(s)
        s = re.sub(r"\s+", " ", s).strip()
        return s

    def _parse_list(self, page_html):
        """解析页面里的视频卡片 → [vod item]"""
        out = []
        seen = set()
        if not page_html:
            return out
        # 每张卡片是一个 <li class="content-item ..."> ... </li>
        blocks = re.findall(
            r'<li[^>]*class="[^"]*content-item[^"]*"[^>]*>(.*?)</li>',
            page_html, re.S)
        for b in blocks:
            m = re.search(r'/index\.php/vod/detail/id/(\d+)\.html', b)
            if not m:
                continue
            vid = m.group(1)
            if vid in seen:
                continue

            pic = ""
            mp = re.search(r'(?:data-src|data-original|src)="([^"]+\.(?:jpg|jpeg|png|webp|gif)[^"]*)"', b)
            if mp:
                pic = _html.unescape(mp.group(1)).strip()
                if pic.startswith("//"):
                    pic = "https:" + pic

            name = ""
            mn = re.search(r'<h5[^>]*>(.*?)</h5>', b, re.S) or \
                re.search(r'class="[^"]*video-title[^"]*"[^>]*>(.*?)</a>', b, re.S)
            if mn:
                name = self._clean(mn.group(1))
            if not name:
                # 兜底：卡片里 title 属性
                mt = re.search(r'title="([^"]+)"', b)
                if mt:
                    name = self._clean(mt.group(1))
            if not name:
                continue

            note = ""
            mnot = re.search(r'<span[^>]*class="[^"]*note[^"]*"[^>]*>(.*?)</span>', b, re.S)
            if mnot:
                note = self._clean(mnot.group(1))

            seen.add(vid)
            out.append({
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": self._pic(pic),
                "vod_remarks": note,
            })
        return out

    def _page_count(self, page_html, pg):
        """从分页条里取最大页码"""
        mx = 0
        for n in re.findall(r'page/(\d+)\.html', page_html or ""):
            try:
                v = int(n)
                if v > mx:
                    mx = v
            except Exception:
                pass
        if mx <= 0:
            # 没有分页条：当前页有 12 条就认为还有下一页
            n_items = len(re.findall(r'class="[^"]*content-item', page_html or ""))
            return pg + 1 if n_items >= self.PAGE_SIZE else max(pg, 1)
        return max(mx, pg)

    def _cats(self):
        """首页导航 → 分类列表（抓不到就用内置的）"""
        h = self._home()
        cats = []
        if h:
            try:
                # 导航菜单里的 type 链接
                for m in re.finditer(
                        r'<a[^>]*href="[^"]*/vod/type/id/(\d+)\.html"[^>]*>(.*?)</a>',
                        h, re.S):
                    tid = m.group(1)
                    name = self._clean(m.group(2))
                    if not name or len(name) > 12:
                        continue
                    if any(c["type_id"] == tid for c in cats):
                        continue
                    cats.append({"type_name": name, "type_id": tid})
            except Exception:
                cats = []
        if len(cats) < 3:
            cats = [dict(x) for x in self.CATS]
        else:
            # 前面加个「全部」
            if not any(c["type_id"] == "0" for c in cats):
                cats.insert(0, {"type_name": "全部", "type_id": "0"})
        return cats

    # ──────────────────── 首页 ────────────────────

    def _home(self):
        now = time.time()
        ts, h = self._home_cache
        if h and now - ts < 300:
            return h
        h = self._get(self.host + "/")
        if h:
            self._home_cache = (now, h)
        return h

    def homeContent(self, filter=None):
        lst = self.homeVideoContent().get("list", [])
        return {"class": self._cats(), "filters": self.filters, "list": lst}

    def homeVideoContent(self):
        tags = ["最新视频", "最新更新", "推荐"]
        h = self._home()
        out = []
        if h:
            # 优先只取「最新视频」那一块，取不到就全页扫
            seg = h
            for t in tags:
                i = h.find(t)
                if i >= 0:
                    seg = h[i:]
                    break
            out = self._parse_list(seg)
            if not out:
                out = self._parse_list(h)
        return {"list": out}

    # ──────────────────── 分类 ────────────────────

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        tid = str(tid or "0").strip()
        try:
            pg = max(int(pg or 1), 1)
        except Exception:
            pg = 1
        try:
            url = "%s/index.php/vod/type/id/%s/page/%d.html" % (self.host, tid, pg)
            h = self._get(url, referer=self.host + "/")
            lst = self._parse_list(h)
            if not lst and pg == 1:
                # 有些 id 的首页格式不同，退回不带 page 的地址
                h = self._get("%s/index.php/vod/type/id/%s.html" % (self.host, tid))
                lst = self._parse_list(h)
            pc = self._page_count(h, pg)
            return {"list": lst, "page": pg, "pagecount": pc,
                    "limit": len(lst) or self.PAGE_SIZE, "total": 99999}
        except Exception as e:
            try:
                print("categoryContent error:", e)
            except Exception:
                pass
            return {"list": [], "page": pg, "pagecount": pg, "limit": 12, "total": 0}

    # ──────────────────── 搜索 ────────────────────

    def _search_url(self, kw, pg):
        q = quote(kw, safe="")
        if pg <= 1:
            return "%s/index.php/vod/search/wd/%s.html" % (self.host, q)
        return "%s/index.php/vod/search/page/%d/wd/%s.html" % (self.host, pg, q)

    def searchContent(self, key, quick=False, pg="1"):
        out = {"list": [], "page": 1, "pagecount": 1, "limit": 12, "total": 0}
        try:
            kw = str(key or "").strip()
            if not kw:
                return out
            page = max(int(pg or 1), 1)
            h = self._get(self._search_url(kw, page),
                          referer=self.host + "/")
            lst = self._parse_list(h)
            pc = self._page_count(h, page) if lst else 1
            out["list"] = lst
            out["page"] = page
            out["limit"] = 12
            out["pagecount"] = max(pc, page) if lst else 1
            out["total"] = 99999 if lst else 0
        except Exception as e:
            try:
                print("searchContent error:", e)
            except Exception:
                pass
        return out

    def searchContentPage(self, key, quick=False, pg="1", size="20"):
        return self.searchContent(key, quick, pg)

    # ──────────────────── 详情 ────────────────────

    def _detail(self, vid):
        vid = str(vid or "").strip()
        if not vid:
            return None
        now = time.time()
        hit = self._detail_cache.get(vid)
        if hit and now - hit[0] < 600:
            return hit[1]
        url = "%s/index.php/vod/detail/id/%s.html" % (self.host, vid)
        h = self._get(url, referer=self.host + "/")
        if not h:
            return None
        d = {"vod_id": vid, "_html": h}
        self._detail_cache[vid] = (now, d)
        return d

    def _detail_parse(self, vid, h):
        name = ""
        m = re.search(r'<div[^>]*class="[^"]*detail-info[^"]*"[^>]*>.*?<h[1-5][^>]*>(.*?)</h[1-5]>',
                      h, re.S)
        if m:
            name = self._clean(m.group(1))
        if not name:
            m = re.search(r'<h[1-5][^>]*>(.*?)</h[1-5]>', h, re.S)
            if m:
                name = self._clean(m.group(1))
        if not name:
            m = re.search(r'<title>(.*?)</title>', h, re.S)
            if m:
                name = self._clean(m.group(1)).split("-")[0].strip()

        pic = ""
        mp = re.search(r'<div[^>]*class="[^"]*detail-cover[^"]*"[^>]*>.*?data-src="([^"]+)"', h, re.S)
        if not mp:
            mp = re.search(r'<img[^>]*class="[^"]*encrypted-image[^"]*"[^>]*data-src="([^"]+)"', h, re.S)
        if not mp:
            mp = re.search(r'<img[^>]*data-src="([^"]+\.(?:jpg|jpeg|png|webp|gif)[^"]*)"', h, re.S)
        if mp:
            pic = _html.unescape(mp.group(1)).strip()
            if pic.startswith("//"):
                pic = "https:" + pic

        cls = ""
        mb = re.search(r'class="cat_pos_l"(.*?)</div>', h, re.S)
        if mb:
            links = re.findall(r'<a[^>]*>(.*?)</a>', mb.group(1), re.S)
            for t in links:
                t = self._clean(t)
                if t and t not in ("首页",) and len(t) <= 16:
                    cls = t

        # 播放页链接（去重）
        plays = []
        seen = set()
        for m in re.finditer(r'href="(/index\.php/vod/play/id/\d+/sid/\d+/nid/\d+\.html)"', h):
            u = m.group(1)
            if u in seen:
                continue
            seen.add(u)
            plays.append(self.host + u)

        remark = ""
        mr = re.search(r'<span[^>]*class="[^"]*note[^"]*"[^>]*>(.*?)</span>', h, re.S)
        if mr:
            remark = self._clean(mr.group(1))

        return name, pic, cls, plays, remark

    def detailContent(self, ids):
        out = []
        try:
            raw = ""
            if isinstance(ids, (list, tuple)) and ids:
                raw = str(ids[0])
            elif ids is not None:
                raw = str(ids)
            vid = raw.strip()
            m = re.search(r'/id/(\d+)\.html', vid)
            if m:
                vid = m.group(1)
            if not vid:
                return {"list": []}
            d = self._detail(vid)
            if not d:
                return {"list": []}
            h = d.get("_html") or ""
            name, pic, cls, plays, remark = self._detail_parse(vid, h)
            if not name:
                return {"list": []}

            if plays:
                segs = []
                for i, u in enumerate(plays):
                    nm = "正片" if len(plays) == 1 else ("第%d集" % (i + 1))
                    segs.append("%s$%s" % (nm, u))
                play_from = "色猫线路"
                play_url = "#".join(segs)
            else:
                play_from = ""
                play_url = ""

            info = {
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": self._pic(pic),
                "vod_remarks": remark,
                "vod_class": cls,
                "vod_content": cls,
                "vod_play_from": play_from,
                "vod_play_url": play_url,
            }
            out.append(info)
        except Exception as e:
            try:
                print("detailContent error:", e)
            except Exception:
                pass
        return {"list": out}

    # ──────────────────── 播放 ────────────────────

    @staticmethod
    def _play_url(page_html):
        """从播放页里取 player_aaaa 的 url（明文 m3u8）"""
        if not page_html:
            return ""
        i = page_html.find("player_aaaa")
        if i < 0:
            return ""
        j = page_html.find("{", i)
        if j < 0:
            return ""
        try:
            obj, _end = json.JSONDecoder().raw_decode(page_html[j:])
        except Exception:
            # 兜底用正则
            m = re.search(r'"url"\s*:\s*"([^"]+)"', page_html[j:j + 3000])
            if m:
                try:
                    return json.loads('"%s"' % m.group(1))
                except Exception:
                    return m.group(1).replace("\\/", "/")
            return ""
        if not isinstance(obj, dict):
            return ""
        u = str(obj.get("url") or "").strip()
        if u and u.startswith("//"):
            u = "https:" + u
        return u

    def playerContent(self, flag, id, vipFlags=None):
        header = {"User-Agent": self.UA, "Referer": self.host + "/"}
        result = {"parse": 0, "jx": 0, "playUrl": "", "url": "", "header": header}
        try:
            raw = str(id or "").strip()
            if not raw:
                return result
            # 壳可能把 "正片$xxx" 整段传进来
            if "$" in raw and not raw.startswith("http"):
                tail = raw.rsplit("$", 1)[-1].strip()
                if tail:
                    raw = tail

            low = raw.lower()
            # 已经是直链
            if low.startswith("http") and ("/vod/play/" not in low):
                result["url"] = raw
                result["format"] = "application/x-mpegURL" if ".m3u8" in low else "video/mp4"
                return result

            if raw.startswith("/"):
                raw = self.host + raw

            h = self._get(raw, referer=self.host + "/")
            u = self._play_url(h)
            if not u:
                result["url"] = ""
                return result

            ulow = u.lower()
            result["url"] = u
            result["format"] = "application/x-mpegURL" if (".m3u8" in ulow or ulow.endswith(".m3u8")) else "video/mp4"
            return result
        except Exception as e:
            try:
                print("playerContent error:", e)
            except Exception:
                pass
            return result

    # ──────────────────── 本地代理（备用） ────────────────────

    def proxy(self, param=None):
        result = self.localProxy(param)
        if isinstance(result, (list, tuple)) and len(result) >= 4:
            return [result[0], result[1], result[2]]
        return result

    def localProxy(self, param):
        try:
            if isinstance(param, str):
                t = param.strip()
                if t.startswith("{") or t.startswith("["):
                    try:
                        param = json.loads(t)
                    except Exception:
                        param = dict()
                else:
                    try:
                        param = dict(parse_qsl(t.lstrip("?")))
                    except Exception:
                        param = dict()
            if isinstance(param, (list, tuple)):
                param = param[0] if param else dict()
            if not isinstance(param, dict):
                return [404, "text/plain", b"", dict()]

            def _one(v):
                if isinstance(v, (list, tuple)):
                    return v[0] if v else ""
                return v

            raw = str(_one(param.get("url") or param.get("u") or "") or "")
            if not raw:
                return [404, "text/plain", b"", dict()]
            if not raw.startswith("http"):
                try:
                    raw = unquote(raw)
                except Exception:
                    pass
            if not raw.startswith("http"):
                # 可能是 base64 过的地址
                try:
                    b2 = base64.urlsafe_b64decode(
                        raw + "=" * (-len(raw) % 4)).decode("utf-8")
                    if b2.startswith("http"):
                        raw = b2
                except Exception:
                    pass
            if not raw.startswith("http"):
                return [404, "text/plain", b"", dict()]

            # 站点封面：解密后再给壳
            low = raw.lower()
            looks_pic = ("imagekk" in low or ".enc" in low
                         or (self.host.split("//")[-1].split("/")[0] not in low
                             and re.search(r"\.(?:jpg|jpeg|png|webp|gif)(?:$|[?#])", low) is not None))
            if looks_pic:
                data = self._cover_bytes(raw)
                if data:
                    return [200, self._img_ct(data), data,
                            {"Access-Control-Allow-Origin": "*"}]

            hd = {
                "User-Agent": self.UA,
                "Referer": self.host + "/",
                "Accept": "*/*",
            }
            sess = self._session()
            if sess is not None:
                r = sess.get(raw, headers=hd, timeout=20)
                ct = r.headers.get("Content-Type", "application/octet-stream")
                return [r.status_code, ct, r.content, {"Access-Control-Allow-Origin": "*"}]
            req = urllib.request.Request(raw, headers=hd)
            r = urllib.request.urlopen(req, timeout=20)
            return [200, r.headers.get("Content-Type", "application/octet-stream"), r.read(),
                    {"Access-Control-Allow-Origin": "*"}]
        except Exception as e:
            try:
                print("localProxy error:", e)
            except Exception:
                pass
            return [404, "text/plain", b"", dict()]

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return ".m3u8" in u or ".mp4" in u or ".flv" in u or ".ts" in u

    def manualVideoCheck(self):
        return False

    def action(self, action):
        return dict()

    def destroy(self):
        return None
