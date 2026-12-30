# -*- coding: utf-8 -*-
"""
免费短剧 TVBox 插件
站点：https://a51f30d509.huangls.site
说明：站点整页内容被 AES-128-CBC 加密后放在 <div id="app"> 里，
      插件内置纯 Python AES 解密，不依赖任何第三方库，盒子上可直接跑。
"""
import sys
import re
import json
import time
import base64
import urllib.parse
import urllib.request

sys.path.append('..')
try:
    from base.spider import Spider as BaseSpider
except Exception:
    try:
        from spider import Spider as BaseSpider
    except Exception:
        class BaseSpider(object):
            def getDc(self):
                return {}

SITE = "https://a51f30d509.huangls.site"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

# ---- 站点加密用的固定 key / iv（十六进制） ----
_AES_KEY = bytes.fromhex("31323334353637383938383832323232")
_AES_IV = bytes.fromhex("384e4f4e77794a74486573797357704d")

# ============ 纯 Python AES-128-CBC 解密 ============
_SBOX = [
    0x63,0x7c,0x77,0x7b,0xf2,0x6b,0x6f,0xc5,0x30,0x01,0x67,0x2b,0xfe,0xd7,0xab,0x76,
    0xca,0x82,0xc9,0x7d,0xfa,0x59,0x47,0xf0,0xad,0xd4,0xa2,0xaf,0x9c,0xa4,0x72,0xc0,
    0xb7,0xfd,0x93,0x26,0x36,0x3f,0xf7,0xcc,0x34,0xa5,0xe5,0xf1,0x71,0xd8,0x31,0x15,
    0x04,0xc7,0x23,0xc3,0x18,0x96,0x05,0x9a,0x07,0x12,0x80,0xe2,0xeb,0x27,0xb2,0x75,
    0x09,0x83,0x2c,0x1a,0x1b,0x6e,0x5a,0xa0,0x52,0x3b,0xd6,0xb3,0x29,0xe3,0x2f,0x84,
    0x53,0xd1,0x00,0xed,0x20,0xfc,0xb1,0x5b,0x6a,0xcb,0xbe,0x39,0x4a,0x4c,0x58,0xcf,
    0xd0,0xef,0xaa,0xfb,0x43,0x4d,0x33,0x85,0x45,0xf9,0x02,0x7f,0x50,0x3c,0x9f,0xa8,
    0x51,0xa3,0x40,0x8f,0x92,0x9d,0x38,0xf5,0xbc,0xb6,0xda,0x21,0x10,0xff,0xf3,0xd2,
    0xcd,0x0c,0x13,0xec,0x5f,0x97,0x44,0x17,0xc4,0xa7,0x7e,0x3d,0x64,0x5d,0x19,0x73,
    0x60,0x81,0x4f,0xdc,0x22,0x2a,0x90,0x88,0x46,0xee,0xb8,0x14,0xde,0x5e,0x0b,0xdb,
    0xe0,0x32,0x3a,0x0a,0x49,0x06,0x24,0x5c,0xc2,0xd3,0xac,0x62,0x91,0x95,0xe4,0x79,
    0xe7,0xc8,0x37,0x6d,0x8d,0xd5,0x4e,0xa9,0x6c,0x56,0xf4,0xea,0x65,0x7a,0xae,0x08,
    0xba,0x78,0x25,0x2e,0x1c,0xa6,0xb4,0xc6,0xe8,0xdd,0x74,0x1f,0x4b,0xbd,0x8b,0x8a,
    0x70,0x3e,0xb5,0x66,0x48,0x03,0xf6,0x0e,0x61,0x35,0x57,0xb9,0x86,0xc1,0x1d,0x9e,
    0xe1,0xf8,0x98,0x11,0x69,0xd9,0x8e,0x94,0x9b,0x1e,0x87,0xe9,0xce,0x55,0x28,0xdf,
    0x8c,0xa1,0x89,0x0d,0xbf,0xe6,0x42,0x68,0x41,0x99,0x2d,0x0f,0xb0,0x54,0xbb,0x16]
_ISBOX = [0] * 256
for _i, _v in enumerate(_SBOX):
    _ISBOX[_v] = _i
_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36, 0x6c, 0xd8, 0xab, 0x4d]


def _xtime(a):
    a <<= 1
    if a & 0x100:
        a ^= 0x11b
    return a & 0xff


def _mul(a, b):
    r = 0
    for _ in range(8):
        if b & 1:
            r ^= a
        b >>= 1
        a = _xtime(a)
    return r


def _expand_key(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_SBOX[b] for b in t]
            t[0] ^= _RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return w, nr


def _decrypt_block(block, w, nr):
    s = [[block[r + 4 * c] for c in range(4)] for r in range(4)]

    for c in range(4):
        k = w[nr * 4 + c]
        for r in range(4):
            s[r][c] ^= k[r]

    for rnd in range(nr - 1, -1, -1):
        for r in range(1, 4):                      # InvShiftRows
            s[r] = s[r][-r:] + s[r][:-r]
        for r in range(4):                         # InvSubBytes
            for c in range(4):
                s[r][c] = _ISBOX[s[r][c]]
        for c in range(4):                         # AddRoundKey
            k = w[rnd * 4 + c]
            for r in range(4):
                s[r][c] ^= k[r]
        if rnd:                                    # InvMixColumns
            for c in range(4):
                a = [s[r][c] for r in range(4)]
                s[0][c] = _mul(a[0], 14) ^ _mul(a[1], 11) ^ _mul(a[2], 13) ^ _mul(a[3], 9)
                s[1][c] = _mul(a[0], 9) ^ _mul(a[1], 14) ^ _mul(a[2], 11) ^ _mul(a[3], 13)
                s[2][c] = _mul(a[0], 13) ^ _mul(a[1], 9) ^ _mul(a[2], 14) ^ _mul(a[3], 11)
                s[3][c] = _mul(a[0], 11) ^ _mul(a[1], 13) ^ _mul(a[2], 9) ^ _mul(a[3], 14)

    out = []
    for c in range(4):
        for r in range(4):
            out.append(s[r][c])
    return bytes(out)


def _cbc_decrypt(key, iv, data):
    w, nr = _expand_key(key)
    prev = iv
    out = bytearray()
    for i in range(0, len(data) - len(data) % 16, 16):
        blk = data[i:i + 16]
        dec = _decrypt_block(blk, w, nr)
        out += bytes(x ^ y for x, y in zip(dec, prev))
        prev = blk
    return bytes(out)


def _decrypt_page(html):
    """把页面里 <div id="app"> 的密文解出来，返回明文 HTML；解不开就原样返回。"""
    m = re.search(r'<div id="app"[^>]*>(.*?)</div>', html, re.S)
    if not m:
        return html
    ct = re.sub(r'\s+', '', m.group(1))
    if not ct:
        return html
    try:
        raw = base64.b64decode(ct)
        data = _cbc_decrypt(_AES_KEY, _AES_IV, raw)
        if data:
            pad = data[-1]
            if 1 <= pad <= 16:
                data = data[:-pad]
        txt = data.decode('utf-8', 'ignore')
        if '</html>' in txt or '<body' in txt or len(txt) > 200:
            return txt
    except Exception:
        pass
    return html


class Spider(BaseSpider):

    # ---------- 基础请求 ----------
    def __init__(self):
        try:
            super(Spider, self).__init__()
        except Exception:
            pass
        self.site = SITE

    def getName(self):
        return "免费短剧"

    def init(self, extend=""):
        ext = {}
        try:
            if isinstance(extend, dict):
                ext = extend
            elif isinstance(extend, str) and extend.strip():
                ext = json.loads(extend)
        except Exception:
            ext = {}
        base = (ext.get('base') or '').strip().rstrip('/')
        if base.startswith('http'):
            self.site = base
        else:
            self.site = SITE
        return self

    def _raw(self, url, referer=None):
        for _ in range(3):
            try:
                req = urllib.request.Request(url)
                req.add_header('User-Agent', UA)
                req.add_header('Referer', referer or (self.site + '/'))
                with urllib.request.urlopen(req, timeout=20) as r:
                    data = r.read()
                return data
            except Exception:
                time.sleep(0.6)
        return b''

    def _html(self, path):
        url = path if path.startswith('http') else self.site + path
        raw = self._raw(url)
        if not raw:
            return ''
        txt = raw.decode('utf-8', 'ignore')
        return _decrypt_page(txt)

    # ---------- 列表解析 ----------
    @staticmethod
    def _clean(t):
        t = re.sub(r'<[^>]+>', '', t or '')
        t = t.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&quot;', '"')
        return re.sub(r'\s+', ' ', t).strip()

    def _parse_list(self, html):
        vods = []
        seen = set()
        parts = html.split('<div class="vod_box">')
        for p in parts[1:]:
            m = re.search(r'href="(/index\.php/vod/play/id/(\d+)/sid/(\d+)/nid/(\d+)\.html)"', p)
            if not m:
                continue
            vid, sid, nid = m.group(2), m.group(3), m.group(4)
            if vid in seen:
                continue
            seen.add(vid)
            title = ''
            mt = re.search(r'title="([^"]{2,200})"', p)
            if mt:
                title = self._clean(mt.group(1))
            if not title:
                mt = re.search(r'<h4[^>]*>(.*?)</h4>', p, re.S)
                if mt:
                    title = self._clean(mt.group(1))
            cov = ''
            mc = re.search(r'background-image:\s*url\(\s*[\'"]?([^\'")]+)', p)
            if mc:
                cov = mc.group(1).strip()
                if cov.startswith('//'):
                    cov = 'https:' + cov
                elif cov.startswith('/'):
                    cov = self.site + cov
            cat = ''
            spans = re.findall(r'<span[^>]*>(.*?)</span>', p, re.S)
            for s in spans:
                s2 = self._clean(s)
                if s2 and '播放' not in s2 and '今日' not in s2:
                    cat = s2
            remark = ''
            mr = re.search(r'播放：\s*([\d\.]+万?)', p)
            if mr:
                remark = '播放 ' + mr.group(1)
            vods.append({
                "vod_id": vid + '|' + sid + '|' + nid,
                "vod_name": title,
                "vod_pic": cov,
                "vod_remarks": remark,
                "vod_content": cat,
            })
        return vods

    @staticmethod
    def _last_page(html):
        m = re.search(r'page/(\d+)\.html"[^>]*>\s*尾页', html)
        if m:
            try:
                return int(m.group(1))
            except Exception:
                pass
        nums = re.findall(r'page/(\d+)\.html', html)
        if nums:
            return max(int(n) for n in nums)
        return 1

    # ---------- 播放地址处理 ----------
    def _resolve_m3u8(self, url):
        """master 列表里有多个码率/相对路径时，挑码率最高的一路拼成绝对地址。"""
        if not url:
            return url
        raw = self._raw(url)
        if not raw:
            return url
        try:
            txt = raw.decode('utf-8', 'ignore')
        except Exception:
            return url
        if '#EXT-X-STREAM-INF' not in txt:
            return url
        lines = [l.strip() for l in txt.splitlines()]
        best = None
        best_bw = -1
        for i, l in enumerate(lines):
            if l.startswith('#EXT-X-STREAM-INF'):
                mb = re.search(r'BANDWIDTH=(\d+)', l)
                bw = int(mb.group(1)) if mb else 0
                j = i + 1
                while j < len(lines) and (not lines[j] or lines[j].startswith('#')):
                    j += 1
                if j < len(lines) and bw >= best_bw:
                    best_bw = bw
                    best = lines[j]
        if not best:
            return url
        if best.startswith('http'):
            return best
        if best.startswith('/'):
            m = re.match(r'(https?://[^/]+)', url)
            return (m.group(1) if m else self.site) + best
        return url.rsplit('/', 1)[0] + '/' + best

    # ---------- TVBox 接口 ----------
    def homeContent(self, filter):
        cats = [
            {"type_id": "home", "type_name": "🔥 首页最新"},
            {"type_id": "20", "type_name": "视频一区"},
            {"type_id": "29", "type_name": "视频二区"},
            {"type_id": "38", "type_name": "视频三区"},
            {"type_id": "47", "type_name": "视频四区"},
            {"type_id": "21", "type_name": "AI短剧"},
            {"type_id": "22", "type_name": "AI换脸"},
            {"type_id": "23", "type_name": "吃瓜黑料"},
            {"type_id": "24", "type_name": "国产自拍"},
            {"type_id": "25", "type_name": "日韩无码"},
            {"type_id": "26", "type_name": "欧美明星"},
            {"type_id": "27", "type_name": "传媒剧情"},
            {"type_id": "28", "type_name": "动漫激情"},
            {"type_id": "30", "type_name": "国产主播"},
            {"type_id": "31", "type_name": "韩国主播"},
            {"type_id": "32", "type_name": "主播诱惑"},
            {"type_id": "33", "type_name": "偷拍偷窥"},
            {"type_id": "34", "type_name": "三级伦理"},
            {"type_id": "35", "type_name": "玩偶姐姐"},
            {"type_id": "36", "type_name": "探花约炮"},
            {"type_id": "37", "type_name": "人妖系列"},
            {"type_id": "39", "type_name": "制服诱惑"},
            {"type_id": "40", "type_name": "女优明星"},
            {"type_id": "41", "type_name": "AV解说"},
            {"type_id": "42", "type_name": "SM调教"},
            {"type_id": "43", "type_name": "萝莉少女"},
            {"type_id": "44", "type_name": "极品媚黑"},
            {"type_id": "45", "type_name": "女同性恋"},
            {"type_id": "46", "type_name": "网红头条"},
            {"type_id": "48", "type_name": "国产视频"},
            {"type_id": "49", "type_name": "中文字幕"},
            {"type_id": "50", "type_name": "国产传媒"},
            {"type_id": "51", "type_name": "强奸乱伦"},
        ]
        # 站内热门关键词（走站内搜索）
        tags = ["自拍", "91", "丝袜", "极品", "乳摇", "长腿", "美腿", "女神", "同事",
                "学生", "空姐", "模特", "护士", "萝莉", "尤物", "御姐", "网红", "主播",
                "大学", "高中", "校花", "老婆", "18岁", "同学", "母子", "制服", "黑丝",
                "女仆装", "圣诞", "体位", "声音", "教室", "酒店", "户外", "野外", "公交",
                "家中", "大秀", "传媒", "麻豆", "蜜桃", "天美", "糖心", "星空", "精东",
                "水果", "皇家", "兔子", "杏吧"]
        for t in tags:
            cats.append({"type_id": "kw_" + t, "type_name": "🏷 " + t})
        return {"class": cats}

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg) if str(pg).isdigit() else 1
        if tid == "home":
            html = self._html("/index.php/vod/type/id/20/page/%d.html" % pg)
        elif str(tid).startswith("kw_"):
            kw = urllib.parse.quote(str(tid)[3:])
            if pg <= 1:
                html = self._html("/index.php/vod/search/wd/%s.html" % kw)
            else:
                html = self._html("/index.php/vod/search/wd/%s/page/%d.html" % (kw, pg))
        else:
            if pg <= 1:
                html = self._html("/index.php/vod/type/id/%s.html" % tid)
            else:
                html = self._html("/index.php/vod/type/id/%s/page/%d.html" % (tid, pg))
        vods = self._parse_list(html)
        # 搜索页没有“尾页”标记，但确实能翻页，给个大页数让它一直翻到空页为止
        if tid == "home":
            pagecount = self._last_page(html)
        elif str(tid).startswith("kw_"):
            pagecount = 999 if vods else pg
        else:
            pagecount = self._last_page(html)
        return {
            "list": vods,
            "page": pg,
            "pagecount": pagecount,
            "limit": len(vods),
            "total": 999999,
        }

    def detailContent(self, ids):
        vid = str(ids[0])
        parts = vid.split('|')
        vid = parts[0]
        sid = parts[1] if len(parts) > 1 else '1'
        nid = parts[2] if len(parts) > 2 else '1'
        path = "/index.php/vod/play/id/%s/sid/%s/nid/%s.html" % (vid, sid, nid)
        html = self._html(path)
        if not html:
            return {"list": []}

        title = ''
        mt = re.search(r'<div class="player_title">.*?<h1[^>]*>(.*?)</h1>', html, re.S)
        if mt:
            title = self._clean(mt.group(1))
        if not title:
            mt = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.S)
            title = self._clean(mt.group(1)) if mt else ('影片' + vid)

        cat = ''
        mc = re.search(r'<a class="my_play_class"[^>]*title="([^"]*)"', html)
        if mc:
            cat = mc.group(1).strip()

        data = {}
        mp = re.search(r'var\s+player_aaaa\s*=\s*(\{.*?\})\s*</script>', html, re.S)
        if mp:
            try:
                data = json.loads(mp.group(1))
            except Exception:
                data = {}
        play_url = data.get('url') or ''
        pic = ''
        if play_url:
            pic = play_url.rsplit('/', 1)[0] + '/1.jpg'

        # 选集：同 id 下 sid/nid 全列出来
        eps = []
        for s, n, t in re.findall(
                r'href="/index\.php/vod/play/id/%s/sid/(\d+)/nid/(\d+)\.html"\s+title="([^"]*)"' % vid,
                html):
            u = "/index.php/vod/play/id/%s/sid/%s/nid/%s.html" % (vid, s, n)
            name = (t or ('第%s集' % n)).strip()
            if u not in [e[0] for e in eps]:
                eps.append((u, name))
        if not eps:
            eps = [(path, '正片')]
        try:
            eps.sort(key=lambda x: int(re.search(r'nid/(\d+)\.html', x[0]).group(1)))
        except Exception:
            pass

        play_from = '免费短剧'
        play_url_str = '#'.join(['%s$%s' % (n, u) for u, n in eps])

        vod = {
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": pic,
            "type_name": cat,
            "vod_year": '',
            "vod_area": '',
            "vod_remarks": '共%d集' % len(eps) if len(eps) > 1 else 'HD',
            "vod_actor": '',
            "vod_director": '',
            "vod_content": (cat + ' · ' + title) if cat else title,
            "vod_play_from": play_from,
            "vod_play_url": play_url_str,
        }
        return {"list": [vod]}

    def playerContent(self, flag, id, vipFlags):
        path = id
        if not path.startswith('http'):
            path = self.site + path
        html = self._html(path)
        url = ''
        body = html if html.startswith('http') else html
        mp = re.search(r'var\s+player_aaaa\s*=\s*(\{.*?\})\s*</script>', html, re.S)
        if mp:
            try:
                data = json.loads(mp.group(1))
                url = data.get('url') or ''
            except Exception:
                url = ''
        if not url:
            mu = re.search(r'"url":"(https?:\\?/\\?/[^"]+)"', html)
            if mu:
                url = mu.group(1).replace('\\/', '/')
        url = self._resolve_m3u8(url)
        return {
            "parse": 0,
            "playUrl": '',
            "url": url,
            "header": {"User-Agent": UA},
        }

    def searchContent(self, key, quick, pg="1"):
        pg = int(pg) if str(pg).isdigit() else 1
        kw = urllib.parse.quote(key)
        if pg <= 1:
            html = self._html("/index.php/vod/search/wd/%s.html" % kw)
        else:
            html = self._html("/index.php/vod/search/wd/%s/page/%d.html" % (kw, pg))
        vods = self._parse_list(html)
        return {"list": vods, "page": pg, "pagecount": 999 if vods else pg, "limit": len(vods)}

    def isVideoFormat(self, url):
        return any(x in (url or '') for x in ('.m3u8', '.mp4', '.ts'))

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return None

    def destroy(self):
        return 'ok'


if __name__ == '__main__':
    sp = Spider().init("")
    home = sp.homeContent(False)
    print("分类数:", len(home['class']))
    r = sp.categoryContent("21", 1, False, {})
    print("AI短剧首页条数:", len(r['list']), "总页:", r['pagecount'])
    print("示例:", r['list'][0] if r['list'] else None)
    r2 = sp.categoryContent("21", 2, False, {})
    print("第2页条数:", len(r2['list']))
    r3 = sp.categoryContent("kw_学生", 1, False, {})
    print("标签-学生:", len(r3['list']), "总页:", r3['pagecount'])
    r4 = sp.searchContent("巨乳", False, "1")
    print("搜索-巨乳:", len(r4['list']), "总页:", r4['pagecount'])
    if r['list']:
        vid = r['list'][0]['vod_id']
        d = sp.detailContent([vid])
        v = d['list'][0]
        print("详情:", v['vod_name'], "| 集数:", v['vod_remarks'], "| 封面:", v['vod_pic'])
        first = v['vod_play_url'].split('#')[0]
        u = first.split('$')[-1]
        p = sp.playerContent('免费短剧', u, [])
        print("播放地址:", p['url'][:110])
