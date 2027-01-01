# -*- coding: utf-8 -*-
# MoYuBox直播 TVBox Spider
# 作者：海豚佬
"""
由爸爸提供的海阔小程序 rule.json（MoYuBox直播）转成蜘蛛 py（2026-12-31）。
数据源与小程序一致：https://myds.momo.xx.kg/box/data/channels.json
（助手实测 200，14 个分组、约 4600 个频道，含央卫/港澳/台湾/影视等）。
分组作一级分类，频道列表分页 60 条，详情按线路选集，播放直链
带 Referer/UA 头。原小程序的本地代理线路在壳里走不了，只保留直链。
"""
import sys
import re
import time
import json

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
    name = "MoYuBox直播"
    host = "https://myds.momo.xx.kg"
    page_url = host + "/box/index.php"
    json_url = host + "/box/data/channels.json"
    header = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 13; Pixel 7) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0.0.0 Mobile Safari/537.36",
        "Accept": "application/json,text/plain,*/*",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": page_url,
    }
    _data = None
    _data_t = 0
    _sess = None

    def __init__(self, *args, **kwargs):
        try:
            super().__init__(*args, **kwargs)
        except Exception:
            pass
        self.name = "MoYuBox直播"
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

    def _load(self):
        now = time.time()
        if self._data and now - self._data_t < 1800:
            return self._data
        text = ""
        for _ in range(3):
            try:
                if self._sess is not None:
                    r = self._sess.get(self.json_url, headers=self.header,
                                       timeout=30)
                    if r.status_code == 200:
                        text = r.text
                        break
                else:
                    import urllib.request
                    req = urllib.request.Request(self.json_url,
                                                 headers=self.header)
                    with urllib.request.urlopen(req, timeout=30) as resp:
                        text = resp.read().decode("utf-8", "ignore")
                        break
            except Exception:
                continue
        try:
            raw = json.loads(text)
        except Exception:
            return self._data or {"groups": [], "by_id": {}}
        groups, by_id = [], {}
        for g in raw.get("groups", []):
            gid = str(g.get("id", ""))
            gname = str(g.get("name") or gid)
            chans = []
            for c in g.get("channels", []):
                if not c.get("id"):
                    continue
                srcs = []
                for i, x in enumerate(c.get("sources", [])):
                    u = str(x.get("url") or x.get("play_url") or "")
                    if u:
                        srcs.append((str(x.get("name") or
                                         "线路%d" % (i + 1)), u))
                item = {"id": str(c["id"]),
                        "name": str(c.get("name") or c["id"]),
                        "logo": str(c.get("logo") or ""),
                        "group": gname, "sources": srcs}
                chans.append(item)
                by_id[item["id"]] = item
            if chans:
                groups.append({"id": gid, "name": gname, "channels": chans})
        self._data = {"groups": groups, "by_id": by_id}
        self._data_t = now
        return self._data

    def _card(self, c):
        return {"vod_id": c["id"], "vod_name": c["name"],
                "vod_pic": c["logo"],
                "vod_remarks": "%s · %d线" % (c["group"], len(c["sources"]))}

    def homeContent(self, filter=None, *args, **kwargs):
        data = self._load()
        classes = [{"type_id": g["id"], "type_name": g["name"]}
                   for g in data["groups"]]
        first = data["groups"][0]["channels"][:60] if data["groups"] else []
        return {"class": classes, "list": [self._card(c) for c in first]}

    def homeVideoContent(self, *args, **kwargs):
        data = self._load()
        first = data["groups"][0]["channels"][:60] if data["groups"] else []
        return {"list": [self._card(c) for c in first]}

    def categoryContent(self, tid, pg=1, filter=None, extend=None,
                        *args, **kwargs):
        data = self._load()
        pg = max(int(pg), 1)
        chans = []
        for g in data["groups"]:
            if g["id"] == str(tid):
                chans = g["channels"]
                break
        total = len(chans)
        pagecount = max((total + 59) // 60, 1)
        items = chans[(pg - 1) * 60:pg * 60]
        return {"list": [self._card(c) for c in items], "page": pg,
                "pagecount": pagecount, "limit": 60, "total": total}

    def detailContent(self, ids, *args, **kwargs):
        vid = ids[0] if isinstance(ids, (list, tuple)) else ids
        data = self._load()
        c = data["by_id"].get(str(vid))
        if not c:
            return {"list": []}
        play_from, play_url = [], []
        for i, (sname, _u) in enumerate(c["sources"]):
            play_from.append(sname)
            play_url.append("播放$%s|%d" % (c["id"], i))
        if not play_url:
            play_from, play_url = ["MoYuBox直播"], ["播放$%s|0" % c["id"]]
        return {"list": [{
            "vod_id": c["id"], "vod_name": c["name"], "vod_pic": c["logo"],
            "vod_remarks": c["group"], "vod_content": "",
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    def searchContent(self, key, quick=False, pg="1", *args, **kwargs):
        data = self._load()
        kw = re.sub(r"[\s\-_·]", "", str(key or "")).lower()
        hits = []
        for g in data["groups"]:
            for c in g["channels"]:
                name = re.sub(r"[\s\-_·]", "", c["name"]).lower()
                if kw and kw in name:
                    hits.append(c)
        pg = max(int(pg), 1)
        total = len(hits)
        pagecount = max((total + 59) // 60, 1)
        items = hits[(pg - 1) * 60:pg * 60]
        return {"list": [self._card(c) for c in items], "page": pg,
                "pagecount": pagecount, "limit": 60, "total": total}

    def playerContent(self, flag, id, vipFlags=None, *args, **kwargs):
        data = self._load()
        parts = str(id or "").rsplit("|", 1)
        c = data["by_id"].get(parts[0])
        idx = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
        url = ""
        if c and c["sources"]:
            url = c["sources"][min(idx, len(c["sources"]) - 1)][1]
        return {"parse": 0, "url": url,
                "header": {"User-Agent": self.header["User-Agent"],
                           "Referer": self.page_url}}

    def localProxy(self, param=None, *args, **kwargs):
        return [404, "text/plain", b"", None]
