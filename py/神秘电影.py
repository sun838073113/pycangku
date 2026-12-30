import html as _html
import json
import re
import ssl
import urllib.parse
import urllib.request

try:
    from base.spider import BaseSpider
except Exception:
    class BaseSpider:
        pass

HOSTS = [
    "https://www.sm303.vip",
    "https://cc93em.sm303.vip",
    "https://cc94em.sm303.vip",
    "https://cc92em.sm303.vip",
    "https://cc91em.sm303.vip",
    "https://cc90em.sm303.vip",
    "https://cc89em.sm303.vip",
    "https://cc88em.sm303.vip",
    "https://cc95em.sm303.vip",
    "https://cc96em.sm303.vip",
    "https://cc97em.sm303.vip",
    "https://cc98em.sm303.vip",
    "https://jx.faqwfgdfh.top",
    "https://tq.fhakhqnd.top",
]
HOST = "https://www.sm303.vip"
UA = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36"
SIZE = 16
CATS = [
    ("0", "精选"),
    ("1", "国产"),
    ("2", "日本"),
    ("3", "韩国"),
    ("4", "欧美"),
    ("5", "三级"),
    ("6", "动漫"),
]
PLAY_PREFIX = "https://38.je:38/"
PLAY_SUFFIX = "/index.m3u8"
IMG_BASE = "https://36.je:36/"


def _dec(raw):
    return "".join(chr(ord(c) ^ 128) for c in str(raw or ""))


def _clean(text):
    text = _html.unescape(str(text or ""))
    text = re.sub(r"[­​-‏﻿]", "", text)
    return re.sub(r"\s+", " ", text).strip()


class Spider(BaseSpider):
    def __init__(self):
        self.host = HOSTS[0]
        self.ext = {}

    def getName(self):
        return "神秘电影"

    def getDependence(self):
        return []

    def init(self, extend=""):
        try:
            if isinstance(extend, str) and extend.strip().startswith("{"):
                self.ext = json.loads(extend) or {}
            elif isinstance(extend, dict):
                self.ext = extend
        except Exception:
            self.ext = {}
        return None

    def destroy(self):
        return None

    def _fetch(self, path, data=None):
        last = ""
        hosts = [self.host] + [h for h in HOSTS if h != self.host]
        for host in hosts[:5]:
            try:
                headers = {
                    "User-Agent": UA,
                    "Accept": "text/html,application/xhtml+xml,*/*",
                    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                    "Referer": host + "/",
                }
                body = None
                if data is not None:
                    body = urllib.parse.urlencode(data).encode("utf-8")
                    headers["Content-Type"] = "application/x-www-form-urlencoded"
                req = urllib.request.Request(host + path, data=body, headers=headers)
                ctx = ssl._create_unverified_context()
                with urllib.request.urlopen(req, timeout=15, context=ctx) as r:
                    text = r.read().decode("utf-8", "ignore")
                    final = r.geturl()
                if "Just a moment" in text and len(text) < 15000:
                    last = "shield"
                    continue
                if "vodbox" not in text and "/vid/" not in text and "bfz" not in text:
                    last = "unexpected page"
                    continue
                m = re.match(r"(https?://[^/]+)", final or "")
                if m:
                    self.host = m.group(1)
                else:
                    self.host = host
                return text
            except Exception as e:
                last = str(e)
        raise RuntimeError(last or "fetch failed")

    def _cards(self, text):
        out = []
        seen = set()
        for m in re.finditer(r'<a\b[^>]*href=["\']/vid/(\d+)\.html["\'][^>]*>(.*?)</a>', text or "", re.S):
            vid = m.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            inner = m.group(2)
            img = re.search(r'data-src=["\']([^"\']+)["\']', inner) or re.search(r'<img\b[^>]*src=["\']([^"\']+)["\']', inner)
            pic = _html.unescape(img.group(1)) if img else IMG_BASE + vid + ".jpg"
            if pic.startswith("//"):
                pic = "https:" + pic
            tm = re.search(r"document\.write\(\s*l\(\s*(['\"])(.*?)\1\s*\)\s*\)", inner, re.S)
            name = _clean(_dec(tm.group(2).replace("\\'", "'").replace('\\"', '"'))) if tm else ""
            out.append({
                "vod_id": vid,
                "vod_name": name or ("视频 " + vid),
                "vod_pic": pic,
                "vod_remarks": "",
            })
        return out

    def _list_page(self, text, pg):
        cards = self._cards(text)
        has_next = bool(re.search(r'<a\b[^>]*href=["\'][^"\']*["\'][^>]*>\s*下一页\s*</a>', text or ""))
        pages = pg + 1 if has_next else pg
        return {"list": cards, "page": pg, "pagecount": pages, "limit": SIZE, "total": pages * SIZE}

    def _diag(self, msg):
        return [{"vod_id": "diag", "vod_name": "站点暂时无法访问: " + str(msg)[:60], "vod_pic": "", "vod_remarks": "稍后重试"}]

    def homeContent(self, filter=False):
        result = {"class": [{"type_id": cid, "type_name": name} for cid, name in CATS], "filters": {}}
        try:
            result["list"] = self._cards(self._fetch("/"))
        except Exception:
            result["list"] = []
        return result

    def homeVideoContent(self):
        try:
            return {"list": self._cards(self._fetch("/"))}
        except Exception as e:
            return {"list": self._diag(e)}

    def categoryContent(self, tid, pg=1, filter=False, extend=None):
        try:
            pg = int(pg or 1)
        except Exception:
            pg = 1
        try:
            tid = str(tid or "0")
            if tid == "0":
                return self._list_page(self._fetch("/"), 1)
            path = "/list/%s.html" % tid if pg <= 1 else "/list/%s/%d.html" % (tid, pg)
            return self._list_page(self._fetch(path), pg)
        except Exception as e:
            return {"list": self._diag(e), "page": pg, "pagecount": pg, "limit": SIZE, "total": 0}

    def detailContent(self, ids):
        vid = str(ids[0] if isinstance(ids, (list, tuple)) else ids)
        try:
            text = self._fetch("/vid/%s.html" % urllib.parse.quote(vid))
            rm = re.search(r'id=["\']vid["\'][^>]*data-id=["\'](\d+)["\']', text)
            real = rm.group(1) if rm else vid
            name = ""
            dm = re.search(r"document\.title\s*=\s*(.*?)</script>", text, re.S)
            if dm:
                parts = re.findall(r'"([^"]*)"|\'([^\']*)\'', dm.group(1))
                name = _clean("".join("-" if (a or b) == "-" else _dec(a or b) for a, b in parts))
                name = re.sub(r"^\s*正在播放\s*[:：]?\s*", "", name)
                name = re.sub(r"[-—\s]*神秘电影\s*$", "", name).strip(" -—")
            tpl = re.search(r"bfz\s*=\s*(['\"])(.*?)\1\s*\+\s*vid\.dataset\.id\s*\+\s*(['\"])(.*?)\3", text, re.S)
            prefix = tpl.group(2) if tpl and tpl.group(2) else PLAY_PREFIX
            suffix = tpl.group(4) if tpl else PLAY_SUFFIX
            play_id = prefix + real + suffix
            vod = {
                "vod_id": real,
                "vod_name": name or ("视频 " + real),
                "vod_pic": IMG_BASE + real + ".jpg",
                "vod_content": "",
                "vod_remarks": "",
                "vod_play_from": "神秘电影",
                "vod_play_url": "播放$" + play_id,
            }
            return {"list": [vod]}
        except Exception as e:
            return {"list": [{"vod_id": vid, "vod_name": "详情加载失败: " + str(e)[:60], "vod_pic": IMG_BASE + vid + ".jpg", "vod_play_from": "神秘电影", "vod_play_url": "播放$" + PLAY_PREFIX + vid + PLAY_SUFFIX}]}

    def searchContent(self, key, quick=False, pg=1):
        try:
            pg = int(pg or 1)
        except Exception:
            pg = 1
        try:
            kw = str(key or "").strip()
            if pg <= 1:
                text = self._fetch("/so.html", data={"wd": kw})
            else:
                text = self._fetch("/so/%s/%d.html" % (urllib.parse.quote(kw), pg))
            return self._list_page(text, pg)
        except Exception as e:
            return {"list": self._diag(e), "page": pg, "pagecount": pg, "limit": SIZE, "total": 0}

    def playerContent(self, flag, id, vipFlags=None):
        url = str(id or "")
        if url.isdigit():
            url = PLAY_PREFIX + url + PLAY_SUFFIX
        return {"parse": 0, "url": url, "header": {"User-Agent": UA, "Referer": self.host + "/"}}

    def localProxy(self, param):
        try:
            if isinstance(param, str):
                param = dict(urllib.parse.parse_qsl(param))
            url = (param or {}).get("url") or (param or {}).get("u") or ""
            if not url:
                return [404, "text/plain", "not found"]
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": self.host + "/"})
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=25, context=ctx) as r:
                raw = r.read()
                ctype = r.headers.get("Content-Type") or "application/octet-stream"
            return [200, ctype, raw]
        except Exception:
            return [502, "text/plain", "proxy error"]

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4|flv|mkv|ts)(\?|$)", str(url), re.I))

    def manualVideoCheck(self):
        return False

    def action(self, action):
        return {}
