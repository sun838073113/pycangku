# coding=utf-8
"""
阅妹阁聚合（阅姝阁 APK 站群）· TVBox Python 插件 · 纯标准库（不需要 requests / pycryptodome）
=====================================================================================
挂法： {"name":"🔞阅妹阁聚合","type":3,"api":"阅妹阁聚合-TVBox.py"}
      extend 可传 {"sites":"kanpian41,kanpian89","off":"kanpian96","timeout":20}

【修复记录 · 2026-12-28】
  1) 站点跳转链第 2 跳页面改版（原来 decode("...").split("|"), channel="..."，
     现在换成 var D = "<base64 JSON 数组>"，里面是 [入口, 路径, channel, bm]）
     —— 两种格式都认，新格式优先。
  2) 配置里的 api_url 换成了 nsm-api.wieuc.com（部分网络会 403），
     video_play_url_list 也变成了带 hosts 列表的结构 —— 解析新结构，
     接口域自动逐个回落（nsm-api → sm-api → 默认）。
  3) 旧线路1 hm-vip.hdstfb.com 已经死了（连接直接卡死 30 秒）——
     线路全部改成从 CONFIG 的 video_play_url_list 动态取，
     playerContent 里再加一层探测：当前线不通就自动换下一条可用线。
  4) 封面/详情/搜索/分类全部按站点各自解析出来的 api 域和 site_id 走。
"""

import base64
import gzip
import hashlib
import hmac
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

try:
    from http.server import BaseHTTPRequestHandler, HTTPServer
except Exception:
    from BaseHTTPServer import BaseHTTPRequestHandler, HTTPServer

try:
    from base.spider import Spider as _Spider
except Exception:
    class _Spider(object):
        pass

# ============================================================ 常量
UA = ('Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/131.0.0.0 Mobile Safari/537.36')
PER = 24
FERNET_KEY = 'NyGRG56A8i5J2JMqh7da83r2MMfgbM7Ppw1aCF8YnAY='   # 本族通用信封钥匙（三站同一把）
DEF_API = 'nsm-api.wieuc.com'
ALT_API = ('sm-api.wieuc.com',)
DEF_IMG = 'hm-txvip.hdstfb.com'
LINE_NAME = ['线路1', '线路2', '海外专线']
LINE_HOST = ['hm-txvip.hdstfb.com', 'hm-img.hdstfb.com', 'hm-img.aa66cc.live']

# ------------------------------------------------------------ 站点表（数据驱动）
SITES = [
    {'key': 'kanpian41', 'name': '41看片', 'family': 'wieuc', 'site': 6, 'chan': 'gj-41',
     'entrance': 'https://asdon.417712.xyz:8283/?nb=gj&bm=41&ml=kp', 'group': '看片站群'},
    {'key': 'kanpian89', 'name': '89看片', 'family': 'wieuc', 'site': 2, 'chan': 'gj-89',
     'entrance': 'https://traxks.894402.xyz:8283/?nb=gj&bm=89&ml=kp', 'group': '看片站群'},
    {'key': 'kanpian96', 'name': '96看片', 'family': 'wieuc', 'site': 18, 'chan': 'gj-96',
     'entrance': 'https://ygfsop.964870.xyz:8283/?nb=gj&bm=96&ml=kp', 'group': '看片站群'},
]

GW_SITES = [
    {'key': 'gw_dsp91', 'name': 'DSP91', 'mod': 'dsp91', 'host': 'api3.gdapi1.com', 'path': 'api.php'},
    {'key': 'gw_qp', 'name': 'Qp站', 'mod': 'qp', 'host': 'api1.gdapi1.com', 'path': 'api.php'},
    {'key': 'gw_mimei', 'name': '迷妹漫画', 'mod': 'mimei', 'host': 'api3.zpcapiz3.com', 'path': 'api.php'},
    {'key': 'gw_xjsp', 'name': '香蕉视频', 'mod': 'xjsp', 'host': 'api2.zpcapiz2.com', 'path': 'api.php'},
    {'key': 'gw_byfm', 'name': 'ByFm', 'mod': 'byfm', 'host': 'api2.kpsvvkl.cc', 'path': ''},
    {'key': 'gw_xbk', 'name': 'Xbk', 'mod': 'xbk', 'host': 'api2.piifvly.com', 'path': 'api.php'},
    {'key': 'gw_cgw', 'name': '吃瓜网', 'mod': 'cgw', 'host': 'sapi02.gg-gv.com', 'path': 'api.php'},
    {'key': 'gw_hxsp', 'name': 'HxSp', 'mod': 'hxsp', 'host': 'api1.bmvjxkdfz.cc', 'path': 'pwa.php'},
    {'key': 'gw_qysq', 'name': 'QySq', 'mod': 'qysq', 'host': 'api3.rcbvmajq.cc', 'path': 'pwa.php'},
]


# ============================================================ AES-128-CBC（运行时建表，纯标准库）
def _mk_tables():
    exp = [0] * 512
    log = [0] * 256
    x = 1
    for i in range(255):
        exp[i] = x
        log[x] = i
        hi = x & 0x80
        t = ((x << 1) & 0xFF) ^ (0x1B if hi else 0)
        x = x ^ t
    for i in range(255, 512):
        exp[i] = exp[i - 255]

    def mul(a, b):
        if a == 0 or b == 0:
            return 0
        return exp[log[a] + log[b]]

    def inv(a):
        return 0 if a == 0 else exp[255 - log[a]]

    def rotl(v, n):
        return ((v << n) | (v >> (8 - n))) & 0xFF

    sbox = [0] * 256
    for i in range(256):
        v = inv(i)
        sbox[i] = (v ^ rotl(v, 1) ^ rotl(v, 2) ^ rotl(v, 3) ^ rotl(v, 4) ^ 0x63) & 0xFF
    rsbox = [0] * 256
    for i, v in enumerate(sbox):
        rsbox[v] = i

    def gmul(a, b):
        if a == 0 or b == 0:
            return 0
        return exp[log[a] + log[b]]

    return sbox, rsbox, gmul


_SBOX, _RSBOX, _gmul = _mk_tables()
_RCON = (0x00, 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36)


def _key_expand(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_SBOX[b] for b in t]
            t[0] ^= _RCON[i // nk]
        elif nk > 6 and i % nk == 4:
            t = [_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return w, nr


def _aes_cbc_decrypt(data, key, iv):
    if len(key) not in (16, 24, 32):
        raise ValueError('bad key len %d' % len(key))
    if len(iv) != 16 or not data or len(data) % 16:
        raise ValueError('bad iv/ct len')
    w, nr = _key_expand(key)
    out = bytearray()
    prev = iv
    for off in range(0, len(data), 16):
        blk = data[off:off + 16]
        st = [[blk[r + 4 * c] for c in range(4)] for r in range(4)]
        for c in range(4):
            for r in range(4):
                st[r][c] ^= w[nr * 4 + c][r]
        for rnd in range(nr - 1, 0, -1):
            for r in range(1, 4):
                st[r] = st[r][-r:] + st[r][:-r]
            for r in range(4):
                for c in range(4):
                    st[r][c] = _RSBOX[st[r][c]]
            for c in range(4):
                for r in range(4):
                    st[r][c] ^= w[rnd * 4 + c][r]
            for c in range(4):
                a = [st[r][c] for r in range(4)]
                st[0][c] = _gmul(a[0], 14) ^ _gmul(a[1], 11) ^ _gmul(a[2], 13) ^ _gmul(a[3], 9)
                st[1][c] = _gmul(a[0], 9) ^ _gmul(a[1], 14) ^ _gmul(a[2], 11) ^ _gmul(a[3], 13)
                st[2][c] = _gmul(a[0], 13) ^ _gmul(a[1], 9) ^ _gmul(a[2], 14) ^ _gmul(a[3], 11)
                st[3][c] = _gmul(a[0], 11) ^ _gmul(a[1], 13) ^ _gmul(a[2], 9) ^ _gmul(a[3], 14)
        for r in range(1, 4):
            st[r] = st[r][-r:] + st[r][:-r]
        for r in range(4):
            for c in range(4):
                st[r][c] = _RSBOX[st[r][c]]
        for c in range(4):
            for r in range(4):
                st[r][c] ^= w[c][r]
        dec = bytes(st[r][c] for c in range(4) for r in range(4))
        out.extend(bytes(dec[i] ^ prev[i] for i in range(16)))
        prev = blk
    pad = out[-1]
    if 1 <= pad <= 16 and out[-pad:] == bytes([pad]) * pad:
        out = out[:-pad]
    return bytes(out)


# ============================================================ 信封
def _b64d(s):
    s = str(s or '').strip().replace('-', '+').replace('_', '/')
    s += '=' * (-len(s) % 4)
    return base64.b64decode(s)


def _fernet(tok, key_b64=None):
    """解 Fernet：验 HMAC-SHA256 → AES-128-CBC。失败一律空串，不抛。"""
    try:
        key = _b64d(key_b64 or FERNET_KEY)
        raw = _b64d(tok)
        if not raw or (raw[0] & 0xFF) != 0x80 or len(raw) < 57 or len(key) < 32:
            return ''
        if not hmac.compare_digest(hmac.new(key[:16], raw[:-32], hashlib.sha256).digest(), raw[-32:]):
            return ''
        return _aes_cbc_decrypt(raw[25:-32], key[16:32], raw[9:25]).decode('utf-8', 'replace')
    except Exception:
        return ''


def _mime_of(b):
    if not b or len(b) < 4:
        return 'application/octet-stream'
    if b[0:2] == b'\xff\xd8':
        return 'image/jpeg'
    if b[0:4] == b'\x89PNG':
        return 'image/png'
    if b[0:4] == b'RIFF' and b[8:12] == b'WEBP':
        return 'image/webp'
    if b[0:3] == b'GIF':
        return 'image/gif'
    if b[0:2] == b'BM':
        return 'image/bmp'
    return 'application/octet-stream'


def _unbundle(b):
    """解封面封装：返回 (mime, 字节)；裸图按魔数透传；解不出 (None, None)"""
    if not b or len(b) < 16:
        return None, None
    if b[0:4] != b'gAAA':
        m = _mime_of(b)
        return (m, b) if m.startswith('image/') else (None, None)
    sep = b.find(b'@@@', 4)
    if sep <= 0:
        return None, None
    try:
        head = _fernet(b[:sep].decode('latin-1'))
        if not head.startswith('data:'):
            return None, None
        semi = head.find(';')
        comma = head.find('base64,')
        if semi < 6 or comma < 6:
            return None, None
        img = base64.b64decode(head[comma + 7:].encode('latin-1') + b[sep + 3:])
        if len(img) < 64:
            return None, None
        return (head[5:semi] or _mime_of(img)), img
    except Exception:
        return None, None


# ============================================================ 封面中继
class _Relay(object):
    """本机回环图床：取原图 → 解 Fernet 封装 → 按真 MIME 回给壳（壳自己解不了这层）"""

    def __init__(self, sp):
        self.sp = sp
        self.port = 0
        self.hits = 0
        self.fails = 0

    def ensure(self):
        if self.port:
            return self.port
        try:
            relay = self

            class _H(BaseHTTPRequestHandler):
                protocol_version = 'HTTP/1.1'

                def log_message(self, *a):
                    pass

                def do_GET(self):
                    relay.serve(self, False)

                def do_HEAD(self):
                    relay.serve(self, True)

            srv = HTTPServer(('127.0.0.1', 0), _H)
            srv.daemon_threads = True
            th = threading.Thread(target=srv.serve_forever, kwargs={'poll_interval': 0.5})
            th.daemon = True
            th.start()
            self.port = int(srv.server_address[1])
            self.sp._log('图床中继 127.0.0.1:%d' % self.port)
        except Exception as e:
            self.sp._log('图床中继起不来 %s' % str(e)[:100])
            return 0
        return self.port

    def img_url(self, pic, sid='', vid=''):
        p = self.ensure()
        if not p or not pic:
            return pic or ''
        q = base64.urlsafe_b64encode(str(pic).encode('utf-8')).decode('ascii').rstrip('=')
        return 'http://127.0.0.1:%d/img?u=%s&s=%s&v=%s' % (p, q, urllib.parse.quote(str(sid or '')), vid)

    def serve(self, h, head=False):
        try:
            u = urllib.parse.urlparse(h.path)
            qs = urllib.parse.parse_qs(u.query)
            if u.path != '/img':
                self._send(h, 404, 'text/plain', b'bad path', head)
                return
            q = (qs.get('u') or [''])[0]
            q += '=' * (-len(q) % 4)
            url = base64.urlsafe_b64decode(q.encode('ascii')).decode('utf-8', 'replace')
            sid = (qs.get('s') or [''])[0]
            vid = (qs.get('v') or [''])[0]
            raw = self.sp.fetch_bytes(url) if url.startswith('http') else None
            if not raw and vid and sid:
                fresh = self.sp.fresh_pic(sid, vid)
                if fresh and fresh != url:
                    raw = self.sp.fetch_bytes(fresh)
            if not raw:
                self.fails += 1
                self._send(h, 502, 'text/plain', b'img fail', head)
                return
            mime, img = _unbundle(raw)
            if img is None:
                self.fails += 1
                self._send(h, 502, 'text/plain', b'decode fail', head)
                return
            self.hits += 1
            self._send(h, 200, mime, img, head)
        except Exception as e:
            self.fails += 1
            try:
                self._send(h, 500, 'text/plain', ('err %s' % str(e)[:60]).encode('utf-8'), head)
            except Exception:
                pass

    def _send(self, h, code, mime, body, head=False):
        body = body or b''
        try:
            h.send_response(code)
            h.send_header('Content-Type', mime)
            h.send_header('Content-Length', str(len(body)))
            h.send_header('Cache-Control', 'no-store')
            h.end_headers()
            if not head:
                h.wfile.write(body)
        except Exception:
            pass
        h.close_connection = True


# ============================================================ 主类
class Spider(_Spider):

    def __init__(self, *args, **kwargs):
        self.timeout = 20
        self.api = DEF_API
        self.img = DEF_IMG
        self.lines = list(LINE_HOST)
        self.gwkey = ''
        self.sites = [dict(s) for s in SITES]
        self._relay = None
        self._cls = {}
        self._grp = {}
        self._flt = {}
        self._item_cache = {}
        self._host_dead = {}
        self._lock = threading.Lock()
        self._resolved = {}
        self._api_good = ''
        self._api_bad = {}
        self._host_pool = list(LINE_HOST)
        self._good_probe = {}
        self._bad_probe = {}
        self._last_good_host = ''
        try:
            import ssl
            self._ctx = ssl.create_default_context()
            self._ctx.check_hostname = False
            self._ctx.verify_mode = ssl.CERT_NONE
        except Exception:
            self._ctx = None

    # ---------------- 基础 ----------------
    def init(self, extend=''):
        ext = {}
        if extend:
            try:
                ext = json.loads(extend) if str(extend).strip().startswith('{') else {}
            except Exception:
                ext = {}
        if ext.get('api'):
            self.api = str(ext['api']).replace('https://', '').replace('http://', '').split('/')[0]
        if ext.get('gwkey'):
            self.gwkey = str(ext['gwkey']).strip()
        if ext.get('timeout'):
            try:
                self.timeout = max(6, int(ext['timeout']))
            except Exception:
                pass
        on = str(ext.get('sites') or '').strip()
        off = str(ext.get('off') or '').strip()
        if on:
            want = set(x.strip() for x in on.split(',') if x.strip())
            self.sites = [s for s in self.sites if s['key'] in want]
        if off:
            bad = set(x.strip() for x in off.split(',') if x.strip())
            self.sites = [s for s in self.sites if s['key'] not in bad]
        if self.gwkey:
            for g in GW_SITES:
                d = dict(g)
                d['family'] = 'maccms'
                d['group'] = '采集网关'
                self.sites.append(d)
        self._log('站点表 %d 站：%s' % (len(self.sites), ','.join(s['name'] for s in self.sites)))

    def getName(self):
        return '阅妹阁聚合'

    def destroy(self):
        self._cls.clear()
        self._grp.clear()

    def isVideoFormat(self, url):
        u = str(url or '').lower()
        return '.m3u8' in u or '.mp4' in u

    def manualVideoCheck(self):
        return False

    def _log(self, m):
        pass

    # ---------------- HTTP ----------------
    def _http(self, url, want='text', timeout=None, headers=None):
        h = {'User-Agent': UA, 'Accept': '*/*', 'Accept-Encoding': 'gzip'}
        if want == 'img':
            h['Accept'] = 'image/avif,image/webp,image/*,*/*;q=0.8'
        if headers:
            h.update(headers)
        raw = b''
        last = None
        for attempt in (0, 1):
            try:
                req = urllib.request.Request(url, headers=h)
                try:
                    r = urllib.request.urlopen(req, timeout=timeout or self.timeout, context=self._ctx)
                except TypeError:
                    r = urllib.request.urlopen(req, timeout=timeout or self.timeout)
                raw = r.read()
                if raw[:2] == b'\x1f\x8b':
                    try:
                        raw = gzip.decompress(raw)
                    except Exception:
                        pass
                break
            except Exception as e:
                last = e
                raw = b''
                if attempt == 0:
                    time.sleep(0.4)
        if not raw:
            self._log('http %s %s' % (str(last)[:70], str(url)[:90]))
            return b'' if want == 'bytes' else ''
        if want == 'bytes':
            return raw
        return raw.decode('utf-8', 'replace')

    def fetch_bytes(self, url):
        return self._http(url, 'bytes', 12) or None

    # ---------------- 接口域回落 ----------------
    def _api_hosts(self, api=None):
        out = []
        for h in [self._api_good, api, self.api, DEF_API] + list(ALT_API):
            h = str(h or '').strip().replace('https://', '').replace('http://', '').split('/')[0]
            if not h or h in out:
                continue
            t = self._api_bad.get(h)
            if t and time.time() - t < 300:
                continue
            out.append(h)
        if not out:
            out = [DEF_API] + list(ALT_API)
        return out

    def api_get(self, path, sid=None, api=None):
        """打内容接口并撕信封；接口域挂了自动换下一个；全失败返回 {}"""
        if str(path).startswith('http'):
            urls = [str(path)]
        else:
            urls = ['https://' + h + path for h in self._api_hosts(api)]
        for url in urls:
            t = self._http(url)
            if not t or len(t) < 8:
                continue
            try:
                o = json.loads(t)
            except Exception:
                # 403/HTML 网关页 —— 记下这个域（5 分钟后重试），换下一个
                try:
                    host = urllib.parse.urlsplit(url).netloc
                    if host:
                        self._api_bad[host] = time.time()
                except Exception:
                    pass
                continue
            if not isinstance(o, dict):
                continue
            try:
                host = urllib.parse.urlsplit(url).netloc
                if host:
                    self._api_bad.pop(host, None)
                    self._api_good = host
            except Exception:
                pass
            x = o.get('x-data') or o.get('data')
            if not x or not isinstance(x, str) or not x.startswith('gAAAAA'):
                return o
            p = _fernet(x, self.gwkey or None)
            if not p:
                return {}
            try:
                return json.loads(p)
            except Exception:
                return {}
        return {}

    @staticmethod
    def _items(r):
        d = (r or {}).get('data')
        if isinstance(d, list):
            return d
        if isinstance(d, dict):
            return d.get('items') or []
        return []

    @staticmethod
    def _data(r):
        d = (r or {}).get('data')
        return d if isinstance(d, dict) else (r or {})

    # ---------------- 入口解析（跳转链） ----------------
    @staticmethod
    def _b64text(s):
        s = str(s or '').strip().replace('-', '+').replace('_', '/')
        s += '=' * (-len(s) % 4)
        try:
            return base64.b64decode(s).decode('utf-8', 'replace')
        except Exception:
            return ''

    def _hop0(self, b):
        """跳转链第一跳：atob(...) / 页面数组里的 base64 下一跳"""
        if not b:
            return ''
        m = re.search(r'atob\(\s*["\']([A-Za-z0-9+/=_-]{16,})["\']\s*\)', b)
        if not m:
            m = re.search(r'\[[^\]]*["\']([A-Za-z0-9+/=_-]{20,})["\'][^\]]*\]', b)
        if not m:
            return ''
        nxt = self._b64text(m.group(1)).strip()
        return nxt if nxt.startswith('http') else ''

    def _hop1(self, b):
        """跳转链第二跳：返回候选 home 地址列表（兼容新旧两种写法）"""
        out = []
        if not b:
            return out
        # 新格式：var D = "<base64 json 数组>"  → [host, path, channel, bm]
        for m in re.finditer(r'=\s*["\']([A-Za-z0-9+/=]{80,})["\']', b):
            arr = None
            try:
                arr = json.loads(self._b64text(m.group(1)))
            except Exception:
                arr = None
            if isinstance(arr, list):
                for it in arr:
                    try:
                        if not isinstance(it, (list, tuple)) or len(it) < 3:
                            continue
                        host = str(it[0]).strip().rstrip('/')
                        if not host.startswith('http'):
                            continue
                        path = str(it[1] or 'home').strip().strip('/')
                        chan = str(it[2])
                        u = host + '/' + path
                        u += ('&' if '?' in u else '?') + 'channel=' + urllib.parse.quote(chan)
                        if u not in out:
                            out.append(u)
                    except Exception:
                        continue
        # 旧格式：decode("...").split("|"), channel = "..."
        m = re.search(r'decode\(\s*["\']([A-Za-z0-9+/=]+)["\']\s*\)\s*\.split\(\s*["\']\|["\']\s*\)'
                      r'\s*,\s*channel\s*=\s*["\']([^"\']+)["\']', b)
        if m:
            host = self._b64text(m.group(1)).split('|')[0].strip().rstrip('/')
            if host.startswith('http'):
                u = host + '/home?channel=' + urllib.parse.quote(m.group(2))
                if u not in out:
                    out.append(u)
        return out

    def _default_lines(self):
        ls = []
        for i, h in enumerate(LINE_HOST):
            ls.append({'name': LINE_NAME[i] if i < len(LINE_NAME) else ('线路%d' % (i + 1)),
                       'hosts': [h]})
        return ls

    def _resolve(self, st):
        """跑一遍跳转链拿真配置：入口 → 下一跳 → /home?channel= → Fernet(CONFIG)"""
        k = st.get('key') or st.get('entrance')
        if k in self._resolved:
            return self._resolved[k]
        out = {'api': self.api, 'site': int(st.get('site') or 0),
               'img': self.img, 'lines': self._default_lines(),
               'hosts': list(LINE_HOST), 'name': st.get('name') or '',
               'ok': False}
        try:
            b = self._http(st["entrance"], timeout=8)
            nxt = self._hop0(b)
            if not nxt:
                raise ValueError('hop0')
            b1 = self._http(nxt, timeout=8)
            homes = self._hop1(b1)
            if not homes:
                raise ValueError('hop1')
            b2, cfg = '', None
            for hu in homes[:2]:
                b2 = self._http(hu, timeout=8)
                m3 = re.search(r"window\.CONFIG\s*=\s*['\"]([^'\"]+)['\"]", b2 or '')
                if not m3:
                    continue
                p = _fernet(m3.group(1))
                if not p:
                    continue
                try:
                    cfg = json.loads(p)
                    break
                except Exception:
                    cfg = None
            if not isinstance(cfg, dict):
                raise ValueError('config')
            api = str(cfg.get('api_url') or '').strip()
            api = api.replace('https://', '').replace('http://', '').split('/')[0]
            if api:
                out['api'] = api
            img = str(cfg.get('video_img_url') or '').strip()
            img = img.replace('https://', '').replace('http://', '').split('/')[0]
            if img:
                out['img'] = img
            sid = int(cfg.get('site_id') or 0)
            if sid > 0:
                out['site'] = sid
            if cfg.get('site_name'):
                out['name'] = str(cfg.get('site_name')).strip()
            # 线路表（新结构 video_play_url_list 带 hosts 列表）
            lines, hosts = [], []
            for it in (cfg.get('video_play_url_list') or []):
                if not isinstance(it, dict):
                    continue
                nm = str(it.get('name') or '').strip() or ('线路%d' % (len(lines) + 1))
                hs = []
                for x in (it.get('url') or []):
                    if isinstance(x, str) and x.strip():
                        h = x.strip().replace('https://', '').replace('http://', '').split('/')[0]
                        if h and h not in hs:
                            hs.append(h)
                if not hs:
                    hs = [out['img']] if out.get('img') else list(LINE_HOST)
                lines.append({'name': nm, 'hosts': hs})
                for h in hs:
                    if h not in hosts:
                        hosts.append(h)
            if lines:
                out['lines'] = lines
                out['hosts'] = hosts or list(LINE_HOST)
            out['ok'] = True
        except Exception as e:
            self._log('入口解析失败 %s %s' % (st.get('key'), str(e)[:60]))
        if out.get('hosts'):
            with self._lock:
                for h in out['hosts']:
                    if h not in self._host_pool:
                        self._host_pool.append(h)
        self._resolved[k] = out
        return out

    def site_of(self, key):
        for s in self.sites:
            if s['key'] == key:
                return s
        return None

    def cfg_of(self, st):
        if st.get('family') == 'wieuc':
            return self._resolve(st)
        return {'api': st.get('host'), 'site': 0, 'img': '', 'lines': [],
                'hosts': [], 'ok': True}

    # ---------------- 分类 ----------------
    def _ensure_classes(self):
        if self._cls:
            return
        cls, flt, grp = [], {}, {}
        wsites = [st for st in self.sites if st.get('family') == 'wieuc']
        cfs, tgs = {}, {}
        if wsites:
            def _r(st):
                try:
                    cfs[st['key']] = self.cfg_of(st)
                except Exception:
                    cfs[st['key']] = {}
            ths = [threading.Thread(target=_r, args=(st,)) for st in wsites]
            for t in ths:
                t.daemon = True
                t.start()
            for t in ths:
                t.join(timeout=self.timeout + 6)

            def _g(st):
                cf = cfs.get(st['key']) or {}
                try:
                    tgs[st['key']] = self._items(
                        self.api_get('/api/vod/tag_group?site_id=%d' % int(cf.get('site') or 0),
                                     api=cf.get('api')))
                except Exception:
                    tgs[st['key']] = []
            ths = [threading.Thread(target=_g, args=(st,)) for st in wsites]
            for t in ths:
                t.daemon = True
                t.start()
            for t in ths:
                t.join(timeout=self.timeout + 6)
        for st in wsites:
            k = st['key']
            cf = cfs.get(k) or {'ok': False, 'site': int(st.get('site') or 0)}
            cls.append({'type_name': ('🟢' if cf.get('ok') else '🟡') + st['name'], 'type_id': k})
            vals = [{'n': '全部', 'v': ''}]
            items = tgs.get(k) or []
            for o in items:
                if not isinstance(o, dict):
                    continue
                if int(o.get('purpose') or 0) == 8 or int(o.get('tag_type') or 1) in (2, 3):
                    continue
                nm = str(o.get('name') or '').strip()
                tags = [t for t in (o.get('tag') or [])
                        if isinstance(t, dict) and int(t.get('id') or 0) > 0]
                if not nm or not tags:
                    continue
                gid = 'g%s' % o.get('id')
                grp[(k, gid)] = ','.join(str(t['id']) for t in tags)
                vals.append({'n': '%s · 全部' % nm, 'v': gid})
                for t in tags[:40]:
                    vals.append({'n': '%s · %s' % (nm, t.get('name') or ''), 'v': 't%s' % t['id']})
            if len(vals) > 1:
                flt[k] = [{'key': 'tag', 'name': '分类', 'value': vals}]
        if cls:
            cls.insert(0, {'type_name': '🔥全站聚合·最新', 'type_id': 'all'})
            cls.insert(1, {'type_name': '💥全站聚合·热门', 'type_id': 'hots'})
        with self._lock:
            self._cls = cls
            self._grp = grp
            self._flt = flt

    # ---------------- 卡片 ----------------
    def _card(self, st, it, cf):
        if not isinstance(it, dict):
            return None
        vid = str(it.get('id') or '').strip()
        nm = str(it.get('name') or '').strip()
        if not vid or not nm:
            return None
        try:
            if len(self._item_cache) < 800:
                self._item_cache[vid] = it
        except Exception:
            pass
        pic = str(it.get('pic') or '')
        if pic and not pic.startswith('http'):
            pic = 'https://' + (cf.get('img') or self.img) + pic
        if pic:
            if self._relay is None:
                self._relay = _Relay(self)
            pic = self._relay.img_url(pic, st['key'], vid)
        parts = []
        dur = int(it.get('duration') or 0)
        if dur > 0:
            parts.append('%02d:%02d' % (dur // 60, dur % 60))
        for t in (it.get('tag') or [])[:2]:
            if isinstance(t, dict) and t.get('name'):
                parts.append(str(t['name']))
        if int(it.get('is_paid') or 0) == 1:
            parts.append('💎')
        parts.append(st['name'])
        return {'vod_id': '%s|%s' % (st['key'], vid), 'vod_name': nm,
                'vod_pic': pic, 'vod_remarks': ' · '.join(parts)}

    def _cards(self, st, r, cf):
        out = []
        for it in self._items(r):
            c = self._card(st, it, cf)
            if c:
                out.append(c)
        return out

    # ---------------- 取数 ----------------
    def _list(self, st, tid, page, tag):
        cf = self.cfg_of(st)
        if st.get('family') == 'wieuc':
            q = '/api/vod/video?page=%d&per_page=%d&site_id=%d' % (page, PER, cf['site'])
            if tid == 'hot':
                q = '/api/vod/video/top/hits?site_id=%d' % cf['site']
            if tag:
                q += '&tag=' + urllib.parse.quote(str(tag))
            return self._cards(st, self.api_get(q, api=cf.get('api')), cf)
        return []

    def homeContent(self, filter=False):
        self._ensure_classes()
        root = {'class': list(self._cls)}
        if filter:
            root['filters'] = dict(getattr(self, '_flt', {}) or {})
        root['list'] = self._mix(1, 30)
        return root

    def _mix(self, page, cap):
        seen, out = set(), []
        for st in self.sites:
            if st.get('family') != 'wieuc':
                continue
            for c in self._list(st, 'new', page, ''):
                if c['vod_name'] in seen:
                    continue
                seen.add(c['vod_name'])
                out.append(c)
                if len(out) >= cap:
                    return out
        return out

    def homeVideoContent(self):
        return {'list': self._mix(1, 30)}

    def categoryContent(self, tid, pg, filter, extend):
        self._ensure_classes()
        try:
            page = max(1, int(str(pg or '1').strip()))
        except Exception:
            page = 1
        tid = str(tid or '')
        tag = ''
        if isinstance(extend, dict):
            v = str(extend.get('tag') or '').strip()
            if v.startswith('t') and len(v) > 1:
                tag = v[1:]
            elif v.startswith('g') and len(v) > 1:
                tag = self._grp.get((tid, v), '') or ''
        if tid in ('all', 'hots'):
            seen, out = set(), []
            for st in self.sites:
                if st.get('family') != 'wieuc':
                    continue
                for c in self._list(st, 'hot' if tid == 'hots' else 'new', page, ''):
                    if c['vod_name'] in seen:
                        continue
                    seen.add(c['vod_name'])
                    out.append(c)
            n = len([s for s in self.sites if s.get('family') == 'wieuc'])
            return {'page': page, 'pagecount': 9999 if len(out) >= n * PER else page,
                    'limit': len(out), 'total': 106019 * max(n, 1), 'list': out}
        st = self.site_of(tid)
        if not st:
            return {'page': page, 'pagecount': page, 'limit': 0, 'total': 0, 'list': []}
        if tag and not tag.isdigit():
            tag = self._grp.get((tid, tag), '') or ''
        cf = self.cfg_of(st)
        if st.get('family') == 'wieuc':
            q = '/api/vod/video?page=%d&per_page=%d&site_id=%d' % (page, PER, cf['site'])
            if tag:
                q += '&tag=' + urllib.parse.quote(str(tag))
            r = self.api_get(q, api=cf.get('api'))
            lst = self._cards(st, r, cf)
            d = self._data(r)
            pages = int(d.get('pages') or 0) or (page + 1 if len(lst) >= PER else page)
            total = int(d.get('total') or 0) or len(lst)
            return {'page': page, 'pagecount': min(pages, 5000), 'limit': len(lst),
                    'total': total, 'list': lst}
        return {'page': page, 'pagecount': page, 'limit': 0, 'total': 0, 'list': []}

    # ---------------- 详情 ----------------
    def _find_item(self, st, cf, vid):
        key = str(vid)
        it = self._item_cache.get(key)
        if it:
            return it
        for page in (1, 2):
            r = self.api_get('/api/vod/video?page=%d&per_page=%d&site_id=%d' %
                             (page, PER, cf['site']), api=cf.get('api'))
            for x in self._items(r):
                if isinstance(x, dict) and str(x.get('id')) == key:
                    self._item_cache[key] = x
                    return x
        return None

    def _pic_url(self, cf, pic, skey, vid):
        if pic and not pic.startswith('http'):
            pic = 'https://' + (cf.get('img') or self.img) + pic
        if pic:
            if self._relay is None:
                self._relay = _Relay(self)
            pic = self._relay.img_url(pic, skey, vid)
        return pic

    def detailContent(self, ids):
        target = ''
        if isinstance(ids, (list, tuple)) and ids:
            target = str(ids[0] or '').strip()
        else:
            target = str(ids or '').strip()
        if ',' in target and '|' not in target:
            target = target.split(',')[0]
        if '|' not in target:
            return {'list': []}
        skey, vid = target.split('|', 1)
        vid = ''.join(c for c in vid if c.isdigit())[:12]
        st = self.site_of(skey)
        if not st or not vid:
            return {'list': []}
        cf = self.cfg_of(st)
        if st.get('family') != 'wieuc':
            return {'list': []}
        d = self._data(self.api_get('/api/vod/video/%s?site_id=%d' % (vid, cf['site']),
                                    api=cf.get('api')))
        if (not isinstance(d, dict)) or not d.get('id') or not d.get('play_url'):
            # 详情接口对刚入库的片子偶尔回空 —— 退回列表里的原始条目
            alt = self._find_item(st, cf, vid)
            if alt:
                d = alt
        if not isinstance(d, dict) or not d:
            return {'list': []}
        nm = str(d.get('name') or '').strip() or (st['name'] + ' ' + vid)
        pic = self._pic_url(cf, str(d.get('pic') or ''), skey, vid)
        tags = ' '.join('#' + str((t or {}).get('name') or '') for t in (d.get('tag') or [])
                        if isinstance(t, dict) and t.get('name'))
        dur = int(d.get('duration') or 0)
        play = str(d.get('play_url') or '').strip()
        vod = {'vod_id': target, 'vod_name': nm, 'vod_pic': pic,
               'vod_remarks': '%s · %s' % (st['name'], st.get('group') or ''),
               'vod_year': str(d.get('pubdate') or '')[:4],
               'type_name': tags,
               'vod_content': ('【站源】阅妹阁聚合 · %s（族：%s）\n'
                               '【取数】接口信封 Fernet，源内已解；游客身份直取，无登录/会员校验\n'
                               '【取流】HLS 标准 AES-128（enc.key 明文，非 DRM）\n' % (st['name'], st.get('family'))
                               + ('【时长】%02d:%02d\n' % (dur // 60, dur % 60) if dur else '')
                               + ('【标签】%s\n' % tags.strip() if tags.strip() else '')
                               + ('【简介】%s' % str(d.get('description') or '')))}
        if play:
            froms, urls, seen = [], [], set()
            lines = cf.get('lines') or self._default_lines()
            host_pool = []
            for h in (cf.get('hosts') or []):
                if h and h not in host_pool:
                    host_pool.append(h)
            for h in LINE_HOST:
                if h not in host_pool:
                    host_pool.append(h)
            self._host_pool = host_pool
            for i, ln in enumerate(lines):
                hs = [h for h in (ln.get('hosts') or []) if h] or host_pool
                if not hs:
                    continue
                host = hs[0]
                if play.startswith('http'):
                    u = play
                else:
                    u = 'https://' + host + (play if play.startswith('/') else ('/' + play))
                if u in seen:
                    continue
                seen.add(u)
                froms.append(ln.get('name') or ('线路%d' % (i + 1)))
                urls.append('正片$' + u)
            if not froms:
                froms = ['线路1']
                urls = ['正片$https://' + (host_pool[0] if host_pool else DEF_IMG) + play]
            vod['vod_play_from'] = '$$$'.join(froms)
            vod['vod_play_url'] = '$$$'.join(urls)
        else:
            vod['vod_play_from'] = '暂无'
            vod['vod_play_url'] = '空$https://' + (cf.get('api') or self.api) + '/api/vod/video/' + vid
        return {'list': [vod]}

    # ---------------- 搜索 ----------------
    def searchContent(self, key, quick, pg='1'):
        kw = str(key or '').strip()
        if not kw:
            return {'list': []}
        try:
            page = max(1, int(str(pg or '1').strip()))
        except Exception:
            page = 1
        res, seen, tot = [], set(), [0]
        lock = threading.Lock()

        def worker(st):
            cf = self.cfg_of(st)
            if st.get('family') != 'wieuc':
                return
            q = '/search/vod/?search=%s&page=%d&per_page=%d&site_id=%d' % (
                urllib.parse.quote(kw), page, PER, cf['site'])
            r = self.api_get(q, api=cf.get('api'))
            try:
                t = int(self._data(r).get('total') or 0)
                with lock:
                    if t > tot[0]:
                        tot[0] = t
            except Exception:
                pass
            for c in self._cards(st, r, cf):
                with lock:
                    if c['vod_name'] in seen:
                        continue
                    seen.add(c['vod_name'])
                    res.append(c)

        ths = [threading.Thread(target=worker, args=(s,)) for s in self.sites
               if s.get('family') == 'wieuc']
        for t in ths:
            t.daemon = True
            t.start()
        for t in ths:
            t.join(timeout=self.timeout + 4)
        return {'page': page, 'pagecount': page + 1 if len(res) >= PER else page,
                'limit': len(res), 'total': tot[0] or len(res), 'list': res[:120]}

    def fresh_pic(self, skey, vid):
        st = self.site_of(skey)
        if not st or st.get('family') != 'wieuc':
            return ''
        cf = self.cfg_of(st)
        d = self._data(self.api_get('/api/vod/video/%s?site_id=%d' % (str(vid), cf['site']),
                                    api=cf.get('api')))
        p = str(d.get('pic') or '')
        if p and not p.startswith('http'):
            p = 'https://' + (cf.get('img') or self.img) + p
        return p

    # ---------------- 播放地址探测/换线 ----------------
    def _referer(self):
        return 'https://' + (self.img or DEF_IMG) + '/'

    def _swap_host(self, url, host):
        try:
            p = urllib.parse.urlsplit(url)
            return urllib.parse.urlunsplit((p.scheme or 'https', host, p.path, p.query, ''))
        except Exception:
            return url

    def _probe(self, url):
        """探这条播放地址通不通（连不上 / 返回空 / 网页壳 都算不通）"""
        if self._good_probe.get(url):
            return True
        if self._bad_probe.get(url):
            return False
        try:
            host = urllib.parse.urlsplit(url).netloc
        except Exception:
            host = ''
        dead = self._host_dead.get(host)
        if dead and time.time() - dead < 600:
            self._bad_probe[url] = True
            return False
        ok = False
        try:
            req = urllib.request.Request(url, headers={
                'User-Agent': UA, 'Accept': '*/*',
                'Range': 'bytes=0-1023',
                'Referer': self._referer()})
            try:
                r = urllib.request.urlopen(req, timeout=5, context=self._ctx)
            except TypeError:
                r = urllib.request.urlopen(req, timeout=5)
            code = int(getattr(r, 'status', 200) or 200)
            b = b''
            if code < 400:
                try:
                    b = r.read(1024)
                except Exception:
                    b = b''
            low = url.lower().split('?')[0]
            if low.endswith('.m3u8'):
                ok = b'#EXTM3U' in b
            else:
                ok = (code < 400) and bool(b)
        except urllib.error.HTTPError as e:
            ok = False
            if e.code == 416:
                ok = True
        except Exception:
            ok = False
        if ok:
            self._good_probe[url] = True
            if host:
                self._last_good_host = host
                self._host_dead.pop(host, None)
        else:
            self._bad_probe[url] = True
            if host:
                self._host_dead[host] = time.time()
        return ok

    def _pick_url(self, url):
        """当前线路通就直接用；不通就按候选域名换一条能播的"""
        if not url or not url.startswith('http'):
            return url
        try:
            cur = urllib.parse.urlsplit(url).netloc
        except Exception:
            return url
        if self._good_probe.get(url):
            return url
        hosts = []
        for h in [cur, getattr(self, '_last_good_host', '')] + list(self._host_pool or []) + LINE_HOST:
            h = str(h or '').strip().split('/')[0]
            if h and h not in hosts:
                hosts.append(h)
        for h in hosts:
            cand = self._swap_host(url, h)
            if cand == url and self._bad_probe.get(url):
                continue
            if self._probe(cand):
                if h != cur:
                    self._log('换线 %s -> %s' % (cur, h))
                return cand
        return url

    def playerContent(self, flag, id, vipFlags=None):
        u = str(id or '').strip()
        if '$' in u:
            u = u.split('$')[-1].strip()
        if u.startswith('http'):
            u = self._pick_url(u)
            return {'parse': 0, 'playUrl': '', 'url': u,
                    'header': json.dumps({'User-Agent': UA, 'Referer': self._referer()})}
        if '|' in u:
            skey, vid = u.split('|', 1)
            st = self.site_of(skey)
            if st and st.get('family') == 'wieuc':
                cf = self.cfg_of(st)
                d = self._data(self.api_get('/api/vod/video/%s?site_id=%d' %
                                            (''.join(c for c in vid if c.isdigit())[:12], cf['site']),
                                            api=cf.get('api')))
                p = str(d.get('play_url') or '').strip()
                if p:
                    hs = cf.get('hosts') or LINE_HOST
                    full = p if p.startswith('http') else ('https://' + hs[0] + p)
                    full = self._pick_url(full)
                    return {'parse': 0, 'playUrl': '', 'url': full,
                            'header': json.dumps({'User-Agent': UA, 'Referer': self._referer()})}
        return {'parse': 0, 'playUrl': '', 'url': u,
                'header': json.dumps({'User-Agent': UA, 'Referer': self._referer()})}

    def localProxy(self, param):
        try:
            u = ''
            if isinstance(param, dict):
                u = str(param.get('u') or param.get('url') or '')
            if not u and isinstance(param, str):
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(param).query)
                u = (qs.get('u') or [''])[0]
            if not u.startswith('http'):
                return {'code': 404, 'content': ''}
            mime, img = _unbundle(self.fetch_bytes(u) or b'')
            if img is None:
                return {'code': 502, 'content': ''}
            return {'code': 200, 'content-type': mime, 'content': base64.b64encode(img).decode('ascii')}
        except Exception as e:
            self._log('localProxy %s' % str(e)[:70])
            return {'code': 500, 'content': ''}

    # ---------------- 自检 ----------------
    def check(self):
        line = []
        aes = _aes_check()
        line.append('AES表=%s' % ('OK' if aes else ('无crypto库可跳过' if aes is None else 'FAIL')))
        line.append('站点表=%d' % len(self.sites))
        ok = 0
        for st in self.sites:
            if st.get('family') != 'wieuc':
                continue
            cf = self._resolve(st)
            r = self.api_get('/api/vod/video?page=1&per_page=1&site_id=%d' % cf['site'],
                             api=cf.get('api'))
            d = self._data(r)
            tot = int(d.get('total') or 0)
            if tot > 0:
                ok += 1
            line.append('%s[%s]site=%d api=%s total=%d' % (
                st['name'], '链通' if cf.get('ok') else '回落', cf['site'], cf.get('api'), tot))
        line.append('可用 %d 站' % ok)
        return ' · '.join(line)


def _aes_check():
    try:
        from cryptography.fernet import Fernet as _F
        tok = _F(FERNET_KEY.encode()).encrypt(b'{"ok":1}')
        return json.loads(_fernet(tok.decode())).get('ok') == 1
    except Exception:
        return None


# ====兼容增强层(自动注入)====
def _zx():
    C = globals().get('Spider')
    if not isinstance(C, type):
        return

    def _o(u):
        try:
            from urllib.parse import urlsplit
            s = urlsplit(u) if isinstance(u, str) and '://' in u else None
            return s.scheme + '://' + s.netloc + '/' if s and s.netloc else ''
        except Exception:
            return ''

    def _h(m, u):
        b = ''
        for k in ('base', 'host', 'baseUrl', 'hostUrl', 'domain', 'siteUrl', 'url'):
            v = getattr(m, k, None)
            if isinstance(v, str) and v.startswith('http'):
                b = v
                break
        d = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36'}
        r = b or _o(u)
        if r:
            d['Referer'] = r
        return d

    P = getattr(C, 'playerContent', None)
    if callable(P) and not getattr(P, '_zx', 0):
        def playerContent(self, flag, id, vipFlags=None):
            r = None
            for a in ((flag, id, vipFlags), (flag, id), (flag,)):
                try:
                    r = P(self, *a)
                    break
                except TypeError:
                    continue
                except Exception:
                    break
            if not isinstance(r, dict):
                r = {}
            u = r.get('url') or r.get('playUrl') or ''
            if not u and isinstance(id, str):
                t = id.split('$')[-1].strip()
                if t[:4].lower() == 'http' or t[:6].lower() == 'ftp://':
                    u = t
            hd = r.get('header')
            if not isinstance(hd, dict):
                hd = r.get('headers') if isinstance(r.get('headers'), dict) else {}
            hd = dict(hd or {})
            lo = set(str(k).lower() for k in hd)
            df = _h(self, u)
            if 'user-agent' not in lo:
                hd['User-Agent'] = df['User-Agent']
            if 'referer' not in lo and df.get('Referer'):
                hd['Referer'] = df['Referer']
            o = {'parse': int(r.get('parse') or 0), 'playUrl': r.get('playUrl') or '',
                 'url': u, 'header': hd}
            for k, v in r.items():
                if k not in o:
                    o[k] = v
            return o

        playerContent._zx = 1
        C.playerContent = playerContent

    def g(n, e):
        F = getattr(C, n, None)
        if not callable(F) or getattr(F, '_zx', 0):
            return

        def w(self, *a, **k):
            try:
                r = F(self, *a, **k)
                return r if isinstance(r, (dict, list)) else e()
            except TypeError:
                try:
                    r = F(self, *a)
                    return r if isinstance(r, (dict, list)) else e()
                except Exception:
                    return e()
            except Exception:
                return e()

        w._zx = 1
        setattr(C, n, w)

    g('homeContent', lambda: {'class': []})
    g('categoryContent', lambda: {'list': [], 'page': 1, 'pagecount': 1, 'limit': 20, 'total': 0})
    g('detailContent', lambda: {'list': []})
    g('searchContent', lambda: {'list': []})
    I = getattr(C, 'init', None)
    if callable(I) and not getattr(I, '_zx', 0):
        def init(self, *a, **k):
            try:
                r = I(self, *a, **k)
            except TypeError:
                try:
                    r = I(self)
                except TypeError:
                    r = None
            return r if r is not None else self

        init._zx = 1
        C.init = init


try:
    _zx()
except Exception:
    pass
# ====增强层结束====
