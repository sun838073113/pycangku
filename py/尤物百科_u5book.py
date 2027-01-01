# -*- coding: utf-8 -*-
# 尤物百科 (u5book.com) TVBox type 3 Python 源
# 分类 / 搜索 / 详情（单视频与多视频合集）/ 播放（m3u8 直链解析）
# 换域名时可在 ext 里传 {"host": "https://新域名"} 覆盖默认站点。
import re
import json
import time
import html as _html
import urllib.parse

try:
    import requests as _requests
except Exception:
    _requests = None


class Spider:
    def __init__(self):
        self.site = "https://u5book.com"
        self.name = "尤物百科"
        self.header = {
            "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-S9080) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
            "Referer": self.site + "/",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
        self.s = self.session = self.sess = _requests.Session() if _requests else None
        self._extend = {}
        self._home = None
        # type_id, 显示名, 列表路径
        self.cats = [
            ("latest", "最新", "/"),
            ("hot", "尤物热门", "/sort/hot/"),
            ("today", "今日更新", "/sort/today/"),
            ("twitter", "推特", "/category/twitter/"),
            ("onlyfans", "onlyfans", "/category/onlyfans/"),
            ("tangxin", "糖心vlog", "/category/tangxin/"),
            ("madou", "麻豆女神", "/category/madou/"),
            ("duanju", "尤物短剧", "/category/duanju/"),
            ("hunjian", "尤物混剪", "/category/hunjian/"),
            ("chigua", "尤物吃瓜", "/category/chigua/"),
        ]

    # ---------- TVBox 基础接口 ----------
    def getDependence(self):
        return []

    def manualVideoCheck(self):
        return False

    def isVideoFormat(self, url):
        if not url:
            return False
        u = str(url).lower()
        return u.endswith((".m3u8", ".mp4", ".flv", ".mkv", ".ts", ".avi")) or "m3u8" in u

    def destroy(self):
        pass

    def action(self, action):
        return {}

    def init(self, extend=""):
        self._extend = {}
        if isinstance(extend, dict):
            self._extend = extend
        elif isinstance(extend, str) and extend.strip():
            try:
                e = json.loads(extend)
                if isinstance(e, dict):
                    self._extend = e
            except Exception:
                pass
        host = ""
        for k in ("host", "site", "url", "domain"):
            if self._extend.get(k):
                host = str(self._extend[k]).strip()
                break
        if host:
            if not host.startswith("http"):
                host = "https://" + host
            self.site = host.rstrip("/")
            self.header["Referer"] = self.site + "/"
            self._home = None

    # ---------- 网络 ----------
    def _get(self, url, referer=None):
        h = dict(self.header)
        if referer:
            h["Referer"] = referer
        for _ in range(2):
            text, status = "", 0
            if self.s is not None:
                try:
                    r = self.s.get(url, headers=h, timeout=15, allow_redirects=True)
                    status = r.status_code
                    r.encoding = "utf-8"
                    text = r.text or ""
                except Exception:
                    text = ""
            if not text:
                try:
                    import urllib.request
                    req = urllib.request.Request(url, headers=h, method="GET")
                    with urllib.request.urlopen(req, timeout=15) as resp:
                        status = resp.status
                        text = resp.read().decode("utf-8", "ignore")
                except Exception as e:
                    try:
                        text = e.read().decode("utf-8", "ignore")
                        status = getattr(e, "code", 0)
                    except Exception:
                        text = ""
            if text and status < 400:
                return text
            if status and status < 400:
                return text or ""
        return ""

    def _u(self, u):
        if not u:
            return ""
        u = _html.unescape(str(u)).strip()
        if u.startswith("//"):
            return "https:" + u
        if u.startswith("http"):
            return u
        if u.startswith("/"):
            return self.site + u
        return self.site + "/" + u.lstrip("/")

    def _clean(self, s):
        if not s:
            return ""
        s = re.sub(r"<script[\s\S]*?</script>", "", str(s))
        s = re.sub(r"<style[\s\S]*?</style>", "", s)
        s = re.sub(r"<[^>]+>", "", s)
        return re.sub(r"\s+", " ", _html.unescape(s)).strip()

    # ---------- 列表解析 ----------
    def _items(self, html):
        out, seen = [], set()
        if not html:
            return out
        for bm in re.finditer(r'<li class="post-list-item">([\s\S]*?)</li>', html):
            block = bm.group(1)
            hm = re.search(r'href="(/archives/(\d+)/)"', block)
            if not hm:
                continue
            vid = self._u(hm.group(1))
            if vid in seen:  # 热门/今日页有移动+PC 双份列表，去重
                continue
            # 列表页标题是 h2，搜索页是 h3.search-post__title
            tm = re.search(r"<h[23][^>]*>([\s\S]{0,300}?)</h[23]>", block)
            title = self._clean(tm.group(1)) if tm else ""
            if not title:
                continue
            pic = ""
            for im in re.finditer(r'<img[^>]+data-src="([^"]+)"', block):
                src = im.group(1).strip()
                if "loading.png" in src or "avatar" in src:
                    continue
                pic = self._u(src)
                break  # 第一张是封面，后面是作者头像
            remarks = []
            dm = re.search(r'<time[^>]*datetime="(\d{4}-\d{2}-\d{2})', block)
            if dm:
                remarks.append(dm.group(1))
            vm = re.search(r"data-views-count>([^<]{1,20})<", block)
            if vm:
                remarks.append(vm.group(1).strip() + "观看")
            seen.add(vid)
            out.append({
                "vod_id": vid,
                "vod_name": title,
                "vod_pic": pic,
                "vod_remarks": " · ".join(remarks),
                "vod_year": dm.group(1)[:4] if dm else "",
            })
        return out

    def _pagecount(self, html):
        if not html:
            return 1
        m = re.search(r'id="jump-input"[^>]*max="(\d+)"', html)
        if m:
            try:
                return max(1, int(m.group(1)))
            except Exception:
                pass
        nums = [int(n) for n in re.findall(r"/page/(\d+)/", html)]
        return max(nums) if nums else 1

    def _home_html(self):
        if self._home is None:
            self._home = self._get(self.site + "/")
        return self._home or ""

    def homeContent(self, filter=None):
        cats = [{"type_id": tid, "type_name": name} for tid, name, _ in self.cats]
        return {"class": cats, "filters": {}, "list": self._items(self._home_html())}

    def homeVideoContent(self):
        return {"list": self._items(self._home_html())}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        base = "/"
        for cid, _name, path in self.cats:
            if cid == str(tid):
                base = path
                break
        else:
            # 未知 tid 时按分类 slug 兜底
            base = "/category/%s/" % urllib.parse.quote(str(tid))
        url = self.site + base
        if pg > 1:
            url = url.rstrip("/") + "/page/%d/" % pg
        html = self._get(url)
        items = self._items(html)
        return {"list": items, "page": pg, "pagecount": self._pagecount(html),
                "limit": len(items) or 20, "total": 0}

    def searchContent(self, key, quick=False, pg="1"):
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        kw = urllib.parse.quote(str(key).strip())
        url = self.site + "/posts/search/" + kw + "/"
        if pg > 1:
            url += "page/%d/" % pg
        html = self._get(url)
        items = self._items(html)
        return {"list": items, "page": pg, "pagecount": self._pagecount(html),
                "limit": len(items) or 20, "total": 0}

    # ---------- Dean Edwards packer 解包 ----------
    def _unpack(self, js):
        """站点播放器脚本用 eval(p,a,c,k,e,d) 打包，解开后才能拿到
        /api/player/<token>/ 与 m3u8 地址。"""
        if not js or "eval(function(p,a,c,k,e,d)" not in js:
            return js or ""
        out = []
        pos = 0
        while True:
            i = js.find("eval(function(p,a,c,k,e,d)", pos)
            if i < 0:
                out.append(js[pos:])
                break
            out.append(js[pos:i])
            start = js.find("}('", i)
            if start < 0:
                break
            start += 3
            m = re.search(r"',(\d+),(\d+),'", js[start:])
            if not m:
                break
            payload = js[start:start + m.start()]
            radix, count = int(m.group(1)), int(m.group(2))
            kstart = start + m.end()
            kend = js.find("'.split('|')", kstart)
            if kend < 0:
                break
            keywords = js[kstart:kend].split("|")
            pos = kend + len("'.split('|')")
            # JS 单引号字符串反转义（保留中文）
            try:
                payload = payload.encode("utf-8").decode("unicode_escape") \
                                 .encode("latin1").decode("utf-8", "ignore")
            except Exception:
                payload = payload.replace("\\'", "'").replace("\\\\", "\\")

            def enc(n, a=radix):
                if n < a:
                    r = n
                    return chr(r + 29) if r > 35 else (str(r) if r < 10 else chr(r - 10 + 97))
                r = n % a
                return enc(n // a, a) + (chr(r + 29) if r > 35 else (str(r) if r < 10 else chr(r - 10 + 97)))

            table = {}
            for idx in range(count):
                word = keywords[idx] if idx < len(keywords) else ""
                table[enc(idx)] = word or enc(idx)
            out.append(re.sub(r"\b\w+\b", lambda mm: table.get(mm.group(0), mm.group(0)), payload))
        return "".join(out)

    def _player_tokens(self, html):
        """详情页每个视频对应一个 /api/player/<token>/ 配置脚本，按出现顺序返回。"""
        tokens, seen = [], set()
        if not html:
            return tokens
        plain = self._unpack(html)
        for m in re.finditer(r"/api/player/([A-Za-z0-9_\-]+)/", plain):
            tok = m.group(1)
            if tok not in seen:
                seen.add(tok)
                tokens.append(tok)
        return tokens

    # ---------- 详情 ----------
    def detailContent(self, ids):
        vid = ids
        if isinstance(ids, (list, tuple)):
            vid = ids[0] if ids else ""
        vid = str(vid or "").strip()
        if not vid:
            return {"list": []}
        url = vid if vid.startswith("http") else self._u(vid)
        html = self._get(url)
        if not html:
            return {"list": []}

        meta = {}
        mm = re.search(r'data-sdk-post="([^"]+)"', html)
        if mm:
            try:
                meta = json.loads(_html.unescape(mm.group(1)))
            except Exception:
                meta = {}

        title = self._clean(meta.get("post_title") or "")
        if not title:
            tm = re.search(r"<h1[^>]*>([\s\S]{0,300}?)</h1>", html)
            title = self._clean(tm.group(1)) if tm else ""
        if not title:
            tm = re.search(r"<title>([^<]+)</title>", html)
            title = self._clean(tm.group(1)).split(" - ")[0] if tm else ""

        pic = ""
        im = re.search(r'property="og:image" content="\s*([^"]+)"', html)
        if im:
            pic = self._u(im.group(1))
        if not pic or "/og/img/" in pic:
            am = re.search(r'<section class="article"[\s\S]*?<img[^>]+data-src="([^"]+)"', html)
            if am:
                pic = self._u(am.group(1))

        desc = ""
        dm = re.search(r'property="og:description" content="([^"]+)"', html)
        if dm:
            desc = self._clean(dm.group(1))
        if not desc:
            am = re.search(r'<section class="article"[^>]*>([\s\S]*?)</section>', html)
            if am:
                desc = self._clean(am.group(1))[:500]

        year = ""
        ts = meta.get("post_create_time")
        if ts:
            try:
                year = time.strftime("%Y", time.localtime(int(ts)))
            except Exception:
                pass

        tokens = self._player_tokens(html)
        eps = []
        if tokens:
            for i, tok in enumerate(tokens):
                name = "播放" if len(tokens) == 1 else "第%d集" % (i + 1)
                # 集地址存配置接口，播放时再取带时效的 m3u8，避免过期
                eps.append("%s$%s/api/player/%s" % (name, self.site, tok))
        else:
            eps.append("播放$" + url)

        return {"list": [{
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": pic,
            "vod_actor": self._clean(meta.get("post_user_nick") or ""),
            "vod_director": "",
            "vod_year": year,
            "vod_area": "",
            "vod_remarks": self._clean(meta.get("post_type_name") or ""),
            "vod_content": desc,
            "vod_play_from": self.name,
            "vod_play_url": "#".join(eps),
        }]}

    # ---------- 播放 ----------
    def _resolve_player_api(self, api_url, referer=None):
        """GET /api/player/<token>/<bucket>，bucket=int(now/2000)，
        返回脚本里是打包过的 DPlayer 配置，解包后取 video.url (m3u8)。"""
        base = api_url.rstrip("/")
        # 去掉已有的 bucket 尾巴，重新按当前时间拼
        base = re.sub(r"/\d{6,}$", "", base)
        bucket = int(time.time() // 2000)
        for b in (bucket, bucket - 1, bucket + 1):
            js = self._get("%s/%d" % (base, b), referer=referer or self.site + "/")
            if not js:
                continue
            plain = re.sub(r"\\+/", "/", self._unpack(js)).replace('\\"', '"')
            m = re.search(r'"url"\s*:\s*"([^"]+\.m3u8[^"]*)"', plain)
            if not m:
                m = re.search(r"([^\s\"'<>\\]+\.m3u8[^\s\"'<>\\]*)", plain)
            if m:
                return self._u(m.group(1).strip().replace("\\", ""))
        return ""

    def playerContent(self, flag, ids, vipFlags=None):
        url = ids
        if isinstance(ids, (list, tuple)):
            url = ids[0] if ids else ""
        url = str(url or "").strip()
        play_header = {"User-Agent": self.header["User-Agent"], "Referer": self.site + "/"}
        if not url:
            return {"parse": 0, "url": "", "header": play_header}
        if not url.startswith("http"):
            url = self._u(url)
        low = url.lower()
        if ".m3u8" in low or low.endswith((".mp4", ".flv", ".mkv")):
            return {"parse": 0, "url": url, "header": play_header}
        found = ""
        if "/api/player/" in url:
            found = self._resolve_player_api(url)
        elif "/archives/" in url:
            html = self._get(url)
            tokens = self._player_tokens(html)
            if tokens:
                found = self._resolve_player_api(
                    "%s/api/player/%s" % (self.site, tokens[0]), referer=url)
        if not found:
            # 解析失败时交给客户端嗅探详情页，不直接报错
            return {"parse": 1, "url": url, "header": dict(self.header)}
        return {"parse": 0, "url": found, "header": play_header}

    def localProxy(self, param):
        u = param.get("url", "") if isinstance(param, dict) else ""
        if not u:
            return [403, "text/plain", b"", None]
        h = dict(self.header)
        if self.s is not None:
            try:
                r = self.s.get(u, headers=h, timeout=15)
                return [200, r.headers.get("Content-Type", "application/octet-stream"), r.content, None]
            except Exception:
                pass
        try:
            import urllib.request
            req = urllib.request.Request(u, headers=h)
            with urllib.request.urlopen(req, timeout=15) as resp:
                return [200, resp.headers.get("Content-Type", "application/octet-stream"), resp.read(), None]
        except Exception:
            return [403, "text/plain", b"", None]
