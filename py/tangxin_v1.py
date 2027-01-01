# -*- coding: utf-8 -*-
# 糖心Vlog TVBox py 爬虫 v1（由 plugin.ts 转）
import re, sys, json, html
sys.path.append('..')
from base.spider import Spider as BaseSpider
from urllib.parse import quote

class Spider(BaseSpider):
    BASE = "https://tangxinvlog.app"
    UA = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"
    CATS = ["featured","中文字幕","剧情","人妻","制服","丝袜","主播","偷情","国产"]
    BLOCKED = re.compile(r"未成年|萝莉|幼女|少女|高中生|初中生|学生妹|\bJK\b", re.I)

    def getName(self): return "糖心Vlog"
    def init(self, extend=""): pass
    def isVideoFormat(self, url): return False
    def manualVideoCheck(self): return False
    def destroy(self): pass

    def _get(self, path, referer=None):
        try:
            r = self.fetch(self.BASE + path, headers={"User-Agent": self.UA, "Referer": referer or self.BASE + "/"}, timeout=20)
            return r.text if r else ""
        except Exception:
            return ""

    @staticmethod
    def _clean(s):
        return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", "", s or ""))).strip()

    def _extract(self, body, pat):
        m = re.search(pat, body, re.S)
        return self._clean(m.group(1)) if m else ""

    @staticmethod
    def _cover(vid, cover=""):
        return cover if cover.startswith("https://t.5gcdn.xyz/") else "https://t.5gcdn.xyz/videos/%s/cover.jpg" % vid

    def _parse_list(self, body):
        vids, seen = [], set()
        for card in re.findall(r'<article class="card"[^>]*>(.*?)</article>', body, re.S):
            m = re.search(r'href="/v/([A-Za-z0-9]+)/"', card)
            if not m or m.group(1) in seen: continue
            vid = m.group(1)
            title = self._extract(card, r'<h3 class="title"[^>]*>\s*<a[^>]*>(.*?)</a>') or self._extract(card, r'<img[^>]*\balt="([^"]*)"')
            if not title or self.BLOCKED.search(title): continue
            cover = self._extract(card, r'<img[^>]*\bsrc="([^"]+)"')
            author = self._extract(card, r'<a class="nickname"[^>]*>(.*?)</a>').lstrip("@")
            dur = self._extract(card, r'<span class="duration"[^>]*>(.*?)</span>')
            vids.append({"vod_id": vid, "vod_name": title, "vod_pic": self._cover(vid, cover),
                         "vod_remarks": " · ".join(x for x in [author, dur] if x)})
            seen.add(vid)
        return vids

    def _list_cat(self, tid, pg):
        cat = tid if tid in self.CATS else "featured"
        pg = max(1, int(pg or 1))
        path = ("/featured/" + (str(pg) if pg > 1 else "")) if cat == "featured" else "/tag/%s/%s" % (quote(cat), pg if pg > 1 else "")
        return self._parse_list(self._get(path))

    def homeContent(self, filter):
        return {"class": [{"type_id": c, "type_name": "精选" if c == "featured" else c} for c in self.CATS],
                "list": self._list_cat("featured", 1)}

    def homeVideoContent(self):
        return {"list": self._list_cat("featured", 1)}

    def categoryContent(self, tid, pg, filter, extend):
        vids = self._list_cat(tid, pg)
        return {"list": vids, "page": int(pg), "pagecount": 999, "limit": 60, "total": 99999}

    def detailContent(self, ids):
        vid = ids[0]
        body = self._get("/v/%s/" % vid)
        title = self._extract(body, r"<h1\b[^>]*>(.*?)</h1>") or vid
        cover = self._extract(body, r'<meta\s[^>]*property="og:image"[^>]*content="([^"]*)"')
        desc = self._extract(body, r'<meta\s[^>]*property="og:description"[^>]*content="([^"]*)"') or title
        return {"list": [{"vod_id": vid, "vod_name": title, "vod_pic": self._cover(vid, cover),
                          "vod_content": desc, "vod_play_from": "糖心Vlog",
                          "vod_play_url": "播放$%s" % vid}]}

    def searchContent(self, key, quick, pg="1"):
        try:
            index = json.loads(self._get("/search-index.json", self.BASE + "/search/") or "[]")
        except Exception:
            index = []
        needle = key.lower(); hits = []
        for row in index if isinstance(index, list) else []:
            if not isinstance(row, list) or len(row) < 2: continue
            if self.BLOCKED.search(str(row[1])): continue
            tags = row[3] if len(row) > 3 and isinstance(row[3], list) else []
            hay = ("%s %s %s" % (row[1], row[2] if len(row) > 2 else "", " ".join(map(str, tags)))).lower()
            if needle not in hay: continue
            hits.append({"vod_id": str(row[0]), "vod_name": self._clean(str(row[1])),
                         "vod_pic": self._cover(str(row[0])),
                         "vod_remarks": " · ".join(str(x) for x in [row[2] if len(row)>2 else "", row[4] if len(row)>4 else ""] if x)})
        pg = max(1, int(pg or 1)); start = (pg - 1) * 30
        return {"list": hits[start:start+30], "page": pg, "pagecount": 999, "limit": 30, "total": len(hits)}

    def playerContent(self, flag, id, vipFlags):
        return {"parse": 0, "url": "https://t.5gcdn.xyz/videos/%s/index.m3u8" % id,
                "header": {"User-Agent": self.UA, "Referer": "%s/v/%s/" % (self.BASE, id)}}
