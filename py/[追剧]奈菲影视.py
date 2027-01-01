# -*- coding: utf-8 -*-
# 奈菲影视 TVBox Spider
# 作者：海豚佬
"""
nfys.pro 实测（2027-01-01，免登录直连）：
- 4 个一级分类（电影 /movie、电视剧 /tv、动漫 /anime、综艺 /variety），
  分类页是榜单板块、无二级筛选与分页，按规矩不硬凑二级。
- 卡片 /play/<id>，标题 img alt，封面 i.mji.rip / 站内 uploads。
- 详情即播放页：episodeManager 给线路名与集数，选集带 data-line/
  data-episode/dataid，带主演/类型/地区/上映/剧情简介。
- 播放地址由页面 WASM 签名生成（与 4k影视同款 nbmovie），签名公式
  未逆出，播放走 parse:1 嗅探播放页。真机未验嗅探是否成功。
- 搜索 /search?q=<关键词>。
"""
import sys
import re
import json
import base64
import html as _html
from urllib.parse import quote, unquote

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


class Spider(_BaseSpider):
    AUTHOR = "海豚佬"
    name = "奈菲影视"
    host = "https://nfys.pro"
    header = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-S9080) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0.0.0 Mobile Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": "https://nfys.pro/",
    }
    CLASSES = [("movie", "电影"), ("tv", "电视剧"),
               ("anime", "动漫"), ("variety", "综艺")]
    _sess = None

    def __init__(self, *args, **kwargs):
        try:
            super().__init__(*args, **kwargs)
        except Exception:
            pass
        self.name = "奈菲影视"
        self.headers = self.header
        if requests is not None:
            try:
                self._sess = requests.Session()
            except Exception:
                self._sess = None

    def init(self, extend=""):
        if isinstance(extend, dict) and extend.get("host"):
            self.host = str(extend["host"]).rstrip("/")
        return self

    def destroy(self, *args, **kwargs):
        return None

    def _get(self, path):
        url = path if path.startswith("http") else self.host + path
        for _ in range(4):
            try:
                if self._sess is not None:
                    r = self._sess.get(url, headers=self.header, timeout=25)
                    if r.status_code == 200 and r.text:
                        return r.text
                else:
                    import urllib.request
                    req = urllib.request.Request(url, headers=self.header)
                    with urllib.request.urlopen(req, timeout=25) as resp:
                        return resp.read().decode("utf-8", "ignore")
            except Exception:
                continue
        return ""

    def _items(self, text):
        out, seen = [], set()
        for m in re.finditer(
                r'<a href="/play/([a-z0-9]+)"[^>]*>(.*?)</a>',
                text or "", re.S):
            vid, body = m.group(1), m.group(2)
            if vid in seen:
                continue
            alts = [a for a in re.findall(r'alt="([^"]*)"', body)
                    if a and not a.isdigit()]
            pics = [p for p in re.findall(
                r'(?:src|data-src)="([^"]+)"', body)
                if p.startswith("http")]
            if not alts:
                continue
            seen.add(vid)
            out.append({"vod_id": vid,
                        "vod_name": _html.unescape(alts[-1]).strip(),
                        "vod_pic": _html.unescape(pics[-1]) if pics else "",
                        "vod_remarks": ""})
        return out

    TV_SUBS = [("", "全部"), ("韩剧", "韩剧"), ("美剧", "美剧"),
               ("英剧", "英剧")]

    def homeContent(self, filter=None, *args, **kwargs):
        return {"class": [{"type_id": t, "type_name": n}
                           for t, n in self.CLASSES],
                "filters": {"tv": [{
                    "key": "tid", "name": "分类",
                    "value": [{"n": n, "v": v} for v, n in self.TV_SUBS]}]},
                "list": self._items(self._get("/"))}

    def homeVideoContent(self, *args, **kwargs):
        return {"list": self._items(self._get("/"))}

    def categoryContent(self, tid, pg=1, filter=None, extend=None,
                        *args, **kwargs):
        items = []
        if int(pg) <= 1:
            text = self._get("/" + str(tid))
            sub = str((extend or {}).get("tid") or "")
            if str(tid) == "tv" and sub:
                # 电视剧页按热播韩剧/美剧/英剧板块切分作二级分类
                heads = [(m.start(), m.group(1)) for m in re.finditer(
                    r"<h[12][^>]*>\s*热播(韩剧|美剧|英剧)\s*</h[12]>", text)]
                for i, (pos, name) in enumerate(heads):
                    if name == sub:
                        end = heads[i + 1][0] if i + 1 < len(heads) \
                            else len(text)
                        text = text[pos:end]
                        break
            items = self._items(text)
            if str(tid) == "tv" and sub:
                items = items[:16]  # 板块每组 16 条，尾部推荐不算
        return {"list": items, "page": int(pg), "pagecount": 1,
                "limit": len(items), "total": len(items)}

    def _meta(self, text):
        plain = re.sub(r"<[^>]+>", " ", text or "")
        plain = _html.unescape(plain).replace("\xa0", " ")
        plain = re.sub(r"[ \t]+", " ", plain)

        def grab(label, stops):
            m = re.search(label + r"[:：]?\s*(.+?)(?=" + stops + r"|$)",
                          plain, re.S)
            return m.group(1).strip(" /\n") if m else ""

        return {
            "vod_actor": grab("主演", r"导演|类型|地区")[:300],
            "vod_director": "",
            "vod_area": grab("地区", r"上映|剧情简介")[:50],
            "vod_year": grab("上映", r"剧情简介")[:10],
            "type_name": grab("类型", r"地区")[:50],
            "vod_content": grab("剧情简介", r"选集|相关推荐")[:2000],
        }

    def detailContent(self, ids, *args, **kwargs):
        vid = ids[0] if isinstance(ids, (list, tuple)) else ids
        vid = str(vid).strip().strip("/")
        text = self._get("/play/" + vid)
        if not text:
            return {"list": []}
        mt = re.search(r'property="og:title" content="([^"]+)"', text) or \
            re.search(r"<title>([^<]+)", text)
        title = _html.unescape(mt.group(1)).strip() if mt else vid
        title = re.sub(r"\s*-\s*第\d+集.*$", "", title)
        mp = re.search(r'property="og:image" content="([^"]+)"', text)
        line_names = re.findall(r"lineName:\s*'([^']+)'", text)
        lines = {}
        for lm in re.finditer(
                r'href="/play/([a-z0-9]+)"[^>]*data-line="(\d+)"'
                r' data-episode="(\d+)"', text):
            sid, nid = int(lm.group(2)), int(lm.group(3))
            lines.setdefault(sid, {})[nid] = "第%d集$%s" % (nid, lm.group(1))
        if not lines:
            lines = {1: {1: "播放$" + vid}}
        froms, urls = [], []
        for i, sid in enumerate(sorted(lines)):
            froms.append(line_names[i] if i < len(line_names)
                         else "线路%d" % sid)
            urls.append("#".join(lines[sid][k] for k in sorted(lines[sid])))
        return {"list": [{
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": _html.unescape(mp.group(1)) if mp else "",
            "vod_remarks": "",
            **self._meta(text),
            "vod_play_from": "$$$".join(froms),
            "vod_play_url": "$$$".join(urls),
        }]}

    def searchContent(self, key, quick=False, pg="1", *args, **kwargs):
        items = self._items(self._get(
            "/search?q=" + quote(str(key or "")))) if int(pg) <= 1 else []
        return {"list": items, "page": int(pg), "pagecount": 1,
                "limit": len(items), "total": len(items)}

    def playerContent(self, flag, id, vipFlags=None, *args, **kwargs):
        # 播放地址由页面 WASM 签名生成，交给壳嗅探播放页取流
        return {"parse": 1,
                "url": "%s/play/%s" % (self.host, str(id or "")),
                "header": {"User-Agent": self.header["User-Agent"],
                           "Referer": self.host + "/"}}

    def localProxy(self, param=None, *args, **kwargs):
        return [404, "text/plain", b"", None]
