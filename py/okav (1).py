# -*- coding: utf-8 -*-
try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        pass

import base64
import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from urllib.parse import quote, urljoin

import requests

try:
    import urllib3

    urllib3.disable_warnings()
except Exception:
    pass


class Spider(BaseSpider):
    name = "OK视频"
    RAW_SITE = "https://dcl55hgeh.okav0.vip"
    UA = (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
        "Mobile/15E148 Safari/604.1"
    )
    FALLBACK_TYPES = [
        ("71", "Ai短剧"), ("73", "国产精品"), ("72", "无码日本"),
        ("74", "欧美大片"), ("66", "诱惑主播"), ("76", "Ai剧情"),
        ("75", "美女主播"), ("52", "国产视频"), ("55", "日本无码"),
        ("64", "重口激情"), ("56", "欧美无码"), ("57", "激情动漫"),
        ("67", "AV解说"), ("63", "SM调教"), ("61", "网红头条"),
        ("60", "女优明星"), ("54", "日本有码"), ("51", "中文字幕"),
        ("69", "女同性恋"),
    ]
    SKIP_TYPE_IDS = {"65"}
    # 站点每页只有 8 条，壳里一页合并抓 5 个站点页，约 40 条。
    PAGES_PER_CALL = 5
    SKIP_WORDS = (
        "萝莉", "幼女", "未成年", "loli", "正太", "shota", "小学生",
        "初中生", "儿童", "幼儿园", "未发育", "强奸", "乱伦", "偷拍",
        "盗摄", "换脸", "迷奸", "轮奸", "人兽",
    )

    def __init__(self):
        self.siteUrl = self.RAW_SITE
        self.session = None
        self.headers = {}
        self._cache = {}

    def getName(self):
        return "OK视频"

    def getDependence(self):
        return []

    def init(self, extend=""):
        proxy = ""
        try:
            if isinstance(extend, str) and extend.strip().startswith("http"):
                self.siteUrl = extend.strip().rstrip("/")
            elif isinstance(extend, str) and extend.strip().startswith("{"):
                cfg = json.loads(extend)
                if cfg.get("host"):
                    self.siteUrl = str(cfg["host"]).rstrip("/")
                proxy = str(cfg.get("proxy") or "")
            elif isinstance(extend, dict):
                if extend.get("host"):
                    self.siteUrl = str(extend["host"]).rstrip("/")
                proxy = str(extend.get("proxy") or "")
        except Exception:
            pass
        self.headers = {
            "User-Agent": self.UA,
            "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Accept-Encoding": "gzip, deflate",
            "Referer": self.siteUrl + "/",
        }
        try:
            self.session = requests.Session()
            self.session.headers.update(self.headers)
            if proxy:
                self.session.proxies.update({"http": proxy, "https": proxy})
        except Exception:
            self.session = None
        return ""

    def _ensure(self):
        if self.session is None:
            self.init("")

    def _skip(self, text):
        value = str(text or "").lower()
        return any(w.lower() in value for w in self.SKIP_WORDS)

    def _fix(self, url):
        return urljoin(self.siteUrl + "/", unescape(str(url or "")).strip())

    def _unpack(self, text):
        # 站点公开页面以 base64 的字节数组打包 HTML，浏览器解码后 document.write。
        # 这里做同样的公开内容解码，不涉及登录、验证或付费绕过。
        try:
            m = re.search(r'atob\("([A-Za-z0-9+/=]+)"\)', text or "")
            if not m:
                return text or ""
            data = json.loads(base64.b64decode(m.group(1)).decode("utf-8"))
            return bytes(data).decode("utf-8", "ignore")
        except Exception:
            return text or ""

    def _get(self, path, no_cache=False):
        self._ensure()
        url = path if str(path).startswith("http") else self.siteUrl + path
        if not no_cache and url in self._cache:
            ts, text = self._cache[url]
            if time.time() - ts < 60:
                return text
        for attempt in range(3):
            try:
                r = self.session.get(url, headers=self.headers, timeout=20)
                r.encoding = "utf-8"
                if r.status_code == 200 and r.text:
                    text = self._unpack(r.text)
                    if not no_cache:
                        self._cache[url] = (time.time(), text)
                    return text
            except Exception:
                pass
            if attempt < 2:
                time.sleep(0.5 * (attempt + 1))
        return ""

    def _classes(self, html):
        classes, seen = [], set()
        for m in re.finditer(
            r'href="/vodtype/(\d+)\.html"[^>]*>(.*?)</a>', html or "", re.S
        ):
            tid = m.group(1)
            name = unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
            if (
                not name or tid in seen or tid in self.SKIP_TYPE_IDS
                or self._skip(name)
            ):
                continue
            seen.add(tid)
            classes.append({"type_id": tid, "type_name": name})
        if not classes:
            classes = [
                {"type_id": t, "type_name": n} for t, n in self.FALLBACK_TYPES
            ]
        return classes

    def _parse_list(self, html):
        items, seen = [], set()
        for block in re.findall(
            r'<div class="vod-box">(.*?)(?=<div class="vod-box">|</div>\s*</div>\s*<div class="page|$)',
            html or "",
            re.S,
        ):
            m = re.search(
                r'<a class="vod" href="/voddetail/(\d+)\.html"[^>]*title="([^"]*)"',
                block,
            )
            if not m:
                m2 = re.search(r'href="/voddetail/(\d+)\.html"', block)
                if not m2:
                    continue
                vid, name = m2.group(1), ""
            else:
                vid, name = m.group(1), unescape(m.group(2)).strip()
            if vid in seen:
                continue
            pic = ""
            img = re.search(r'<img[^>]+data-src="([^"]+)"', block)
            if not img:
                img = re.search(r'<img[^>]+src="(https?://[^"]+)"', block)
            if img:
                pic = self._fix(img.group(1))
            if not name:
                alt = re.search(r'<img[^>]+alt="([^"]*)"', block)
                name = unescape(alt.group(1)).strip() if alt else "视频" + vid
            if self._skip(name):
                continue
            seen.add(vid)
            items.append(
                {"vod_id": vid, "vod_name": name, "vod_pic": pic, "vod_remarks": ""}
            )
        return items

    def _fetch_merged(self, paths):
        # 并发抓多个站点页并按页序合并去重，返回 (合并条目, 第一页 HTML)。
        htmls = [""] * len(paths)
        try:
            with ThreadPoolExecutor(max_workers=len(paths)) as pool:
                for idx, html in enumerate(pool.map(self._get, paths)):
                    htmls[idx] = html or ""
        except Exception:
            for idx, path in enumerate(paths):
                try:
                    htmls[idx] = self._get(path) or ""
                except Exception:
                    htmls[idx] = ""
        items, seen = [], set()
        for html in htmls:
            for item in self._parse_list(html):
                if item["vod_id"] in seen:
                    continue
                seen.add(item["vod_id"])
                items.append(item)
        return items, (htmls[0] if htmls else "")

    def homeContent(self, filter=False):
        try:
            html = self._get("/")
            return {
                "class": self._classes(html),
                "filters": {},
                "list": self._parse_list(html),
            }
        except Exception:
            return {
                "class": [
                    {"type_id": t, "type_name": n}
                    for t, n in self.FALLBACK_TYPES
                ],
                "filters": {},
                "list": [],
            }

    def homeVideoContent(self):
        try:
            return {"list": self._parse_list(self._get("/"))}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg="1", filter=False, extend=None):
        page = int(pg) if str(pg).isdigit() else 1
        result = {"page": page, "pagecount": page, "limit": 40, "total": 0, "list": []}
        tid = str(tid or "")
        if tid in self.SKIP_TYPE_IDS or not tid.isdigit():
            return result
        try:
            start = (page - 1) * self.PAGES_PER_CALL + 1
            paths = []
            for site_page in range(start, start + self.PAGES_PER_CALL):
                paths.append(
                    "/vodtype/%s.html" % tid
                    if site_page == 1
                    else "/vodtype/%s-%d.html" % (tid, site_page)
                )
            items, html = self._fetch_merged(paths)
            nums = [
                int(x)
                for x in re.findall(r"/vodtype/%s-(\d+)\.html" % tid, html or "")
            ]
            site_pagecount = max(nums) if nums else start
            pagecount = max(
                page, int(math.ceil(site_pagecount / float(self.PAGES_PER_CALL)))
            )
            result.update(
                {
                    "pagecount": pagecount,
                    "limit": len(items) or 40,
                    "total": site_pagecount * 8,
                    "list": items,
                }
            )
        except Exception:
            pass
        return result

    def detailContent(self, ids):
        result = {"list": []}
        id_list = list(ids) if isinstance(ids, (list, tuple)) else [ids]
        for raw in id_list:
            m = re.search(r"(\d+)", str(raw or ""))
            if not m:
                continue
            vid = m.group(1)
            try:
                html = self._get("/voddetail/%s.html" % vid)
                if not html:
                    continue
                h = re.search(r"<h3><a[^>]*>(.*?)</a></h3>", html, re.S)
                name = (
                    unescape(re.sub(r"<[^>]+>", "", h.group(1))).strip()
                    if h
                    else "视频" + vid
                )
                if self._skip(name):
                    continue
                pic_m = re.search(r'class="vod-cover"[^>]*|src="([^"]+)"[^>]*class="vod-cover"', html)
                pic = ""
                img = re.search(r'<img\s+src="([^"]+)"[^>]*class="vod-cover"', html, re.S)
                if img:
                    pic = self._fix(img.group(1))
                tabs = re.findall(
                    r'class="tab-btn[^"]*"\s+data-target="line-(\d+)">([^<]+)<',
                    html,
                )
                lines = []
                groups = re.findall(
                    r'id="line-(\d+)"[^>]*>(.*?)(?=id="line-\d+"|</div>\s*</div>\s*</div>\s*<script|$)',
                    html,
                    re.S,
                )
                group_map = {g[0]: g[1] for g in groups}
                if tabs:
                    for sid, source in tabs:
                        block = group_map.get(sid, "")
                        eps = []
                        for href, ep in re.findall(
                            r'href="(/vodplay/%s-\d+-\d+\.html)"[^>]*>([^<]*)</a>'
                            % vid,
                            block,
                        ):
                            eps.append("%s$%s" % (unescape(ep).strip() or "正片", href))
                        if eps:
                            lines.append((unescape(source).strip(), "#".join(eps)))
                if not lines:
                    eps = []
                    for href, ep in re.findall(
                        r'href="(/vodplay/%s-\d+-\d+\.html)"[^>]*class="playlist-item"[^>]*>([^<]*)</a>'
                        % vid,
                        html,
                    ):
                        eps.append("%s$%s" % (unescape(ep).strip() or "正片", href))
                    if eps:
                        lines = [("线路1", "#".join(eps))]
                if not lines:
                    continue
                result["list"].append(
                    {
                        "vod_id": vid,
                        "vod_name": name,
                        "vod_pic": pic,
                        "type_name": "",
                        "vod_remarks": "",
                        "vod_content": "",
                        "vod_play_from": "$$$".join(x[0] for x in lines),
                        "vod_play_url": "$$$".join(x[1] for x in lines),
                    }
                )
            except Exception:
                continue
        return result

    def searchContent(self, key, quick=False, pg="1"):
        page = int(pg) if str(pg).isdigit() else 1
        result = {"list": [], "page": page, "pagecount": page, "limit": 40, "total": 0}
        keyword = str(key or "").strip()
        if not keyword or self._skip(keyword):
            return result
        try:
            start = (page - 1) * self.PAGES_PER_CALL + 1
            paths = []
            for site_page in range(start, start + self.PAGES_PER_CALL):
                if site_page == 1:
                    paths.append("/vod/search.html?wd=%s" % quote(keyword, safe=""))
                else:
                    paths.append(
                        "/vod/search/page/%d/wd/%s.html"
                        % (site_page, quote(keyword, safe=""))
                    )
            items, html = self._fetch_merged(paths)
            nums = [
                int(x)
                for x in re.findall(r"/vod/search/page/(\d+)/wd/", html or "")
            ]
            site_pagecount = max(nums) if nums else start
            pagecount = max(
                page, int(math.ceil(site_pagecount / float(self.PAGES_PER_CALL)))
            )
            result.update(
                {
                    "list": items,
                    "pagecount": pagecount,
                    "limit": len(items) or 40,
                    "total": site_pagecount * 8,
                }
            )
        except Exception:
            pass
        return result

    def _probe_media(self, url):
        if not str(url).startswith("http"):
            return "bad"
        self._ensure()
        headers = dict(self.headers)
        headers["Range"] = "bytes=0-2047"
        try:
            r = self.session.get(url, headers=headers, timeout=12, stream=True)
        except Exception:
            return "unknown"
        try:
            data = next(r.iter_content(2048), b"")
            ctype = (r.headers.get("Content-Type") or "").lower()
            if not r.ok:
                return "bad"
            if b"#EXTM3U" in data or "mpegurl" in ctype or "video/" in ctype:
                return "ok"
            if data[:1] == b"<" or "text/html" in ctype:
                return "bad"
            return "unknown"
        except Exception:
            return "unknown"
        finally:
            try:
                r.close()
            except Exception:
                pass

    def playerContent(self, flag, id, vipFlags=None):
        play_id = str(id or "")
        page_url = play_id if play_id.startswith("http") else self._fix(play_id)
        headers = {
            "User-Agent": self.UA,
            "Referer": self.siteUrl + "/",
            "Origin": self.siteUrl,
        }
        if ".m3u8" in play_id or ".mp4" in play_id:
            return {"parse": 0, "jx": 0, "url": play_id, "header": headers}
        try:
            html = self._get(page_url, no_cache=True)
            url = ""
            m = re.search(
                r'<textarea id="bfz-data"[^>]*>(.*?)</textarea>', html or "", re.S
            )
            if m:
                data = unescape(m.group(1)).strip()
                if "$" in data:
                    url = data.split("$", 1)[1].strip()
                else:
                    url = data
            if not url:
                mm = re.search(
                    r"https?://[^\s\"'<>]+\.(?:m3u8|mp4)[^\s\"'<>]*", html or ""
                )
                url = mm.group(0) if mm else ""
            if not url or self._probe_media(url) == "bad":
                return {"parse": 1, "jx": 1, "url": page_url, "header": headers}
            return {"parse": 0, "jx": 0, "url": url, "header": headers}
        except Exception:
            return {"parse": 1, "jx": 1, "url": page_url, "header": headers}

    def isVideoFormat(self, url):
        value = str(url or "").lower()
        return ".m3u8" in value or ".mp4" in value

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return [404, "text/plain", ""]

    def destroy(self):
        try:
            if self.session:
                self.session.close()
        except Exception:
            pass
        return ""
