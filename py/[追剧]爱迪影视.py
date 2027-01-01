# -*- coding: utf-8 -*-
# 爱迪影视 TVBox Spider
# 作者：海豚佬
"""
aidi2.com 实测（2027-01-01）：站点 MacCMS 采集接口免登录直连
/api.php/provide/vod/?ac=detail|detail，t=分类 id、pg=页、wd=搜索词，
每页 20 条。详情 vod_play_url 为 m3u8 直链（样本播放列表 200），
带主演/导演/地区/年份/类型/简介。网页端线路标 VIP，接口直链可取。
一级：电影/连续剧/动漫/韩国电影/纪录片/综艺，均带二级分类。
"""
import sys
import re
import json
import html as _html
from urllib.parse import quote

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
    name = "爱迪影视"
    host = "https://aidi2.com"
    header = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-S9080) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0.0.0 Mobile Safari/537.36",
        "Accept": "application/json,text/html,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": "https://aidi2.com/",
    }
    # 一级 -> [(二级 id, 名称)]，id 为接口 type_id，实测
    CLASSES = [
        ("movie", "电影", [("6", "动作片"), ("7", "喜剧片"),
                           ("8", "爱情片"), ("9", "科幻片"),
                           ("10", "恐怖片"), ("11", "剧情片"),
                           ("12", "战争片"), ("23", "传记")]),
        ("tv", "连续剧", [("13", "国产剧"), ("14", "港台剧"),
                           ("15", "韩剧"), ("16", "美剧"),
                           ("21", "日剧"), ("25", "英剧"),
                           ("36", "泰剧"), ("40", "其他剧")]),
        ("anime", "动漫", [("31", "日韩动漫"), ("32", "动漫电影"),
                            ("35", "欧美动漫"), ("4", "樱花动漫")]),
        ("korean", "韩国电影", [("20", "韩国电影")]),
        ("doc", "纪录片", [("24", "纪录片")]),
        ("variety", "综艺", [("3", "综艺"), ("33", "韩国综艺"),
                              ("38", "港台综艺"), ("39", "欧美综艺")]),
    ]
    _sess = None

    def __init__(self, *args, **kwargs):
        try:
            super().__init__(*args, **kwargs)
        except Exception:
            pass
        self.name = "爱迪影视"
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

    def _api(self, params):
        url = self.host + "/api.php/provide/vod/?" + params
        for _ in range(4):
            try:
                if self._sess is not None:
                    r = self._sess.get(url, headers=self.header, timeout=25)
                    if r.status_code == 200:
                        return r.json()
                else:
                    import urllib.request
                    req = urllib.request.Request(url, headers=self.header)
                    with urllib.request.urlopen(req, timeout=25) as resp:
                        return json.loads(resp.read().decode(
                            "utf-8", "ignore"))
            except Exception:
                continue
        return {}

    def _vod(self, v):
        return {"vod_id": str(v.get("vod_id") or ""),
                "vod_name": _html.unescape(str(v.get("vod_name") or "")),
                "vod_pic": str(v.get("vod_pic") or ""),
                "vod_remarks": str(v.get("vod_remarks") or "")}

    def homeContent(self, filter=None, *args, **kwargs):
        classes, filters = [], {}
        for tid, tname, subs in self.CLASSES:
            classes.append({"type_id": tid, "type_name": tname})
            if len(subs) > 1:
                filters[tid] = [{
                    "key": "tid", "name": "分类",
                    "value": [{"n": "全部", "v": ""}] +
                             [{"n": n, "v": v} for v, n in subs]}]
        data = self._api("ac=detail&pg=1")
        return {"class": classes, "filters": filters,
                "list": [self._vod(v) for v in data.get("list") or []]}

    def homeVideoContent(self, *args, **kwargs):
        data = self._api("ac=detail&pg=1")
        return {"list": [self._vod(v) for v in data.get("list") or []]}

    def categoryContent(self, tid, pg=1, filter=None, extend=None,
                        *args, **kwargs):
        pg = int(pg)
        subs = dict((t, s) for t, _, s in self.CLASSES).get(str(tid), [])
        sub = str((extend or {}).get("tid") or "")
        if sub:
            data = self._api("ac=detail&t=%s&pg=%d" % (sub, pg))
            return {"list": [self._vod(v) for v in data.get("list") or []],
                    "page": pg, "pagecount": int(data.get("pagecount") or pg),
                    "limit": 20, "total": int(data.get("total") or 0)}
        # 全部：合并各二级第一页起的条目（接口无父分类查询）
        items, seen = [], set()
        for sid, _ in subs:
            data = self._api("ac=detail&t=%s&pg=%d" % (sid, pg))
            for v in data.get("list") or []:
                if v.get("vod_id") not in seen:
                    seen.add(v.get("vod_id"))
                    items.append(self._vod(v))
        return {"list": items, "page": pg, "pagecount": pg + 1,
                "limit": len(items), "total": len(items)}

    def detailContent(self, ids, *args, **kwargs):
        vid = ids[0] if isinstance(ids, (list, tuple)) else ids
        m = re.search(r"(\d+)", str(vid))
        vid = m.group(1) if m else str(vid)
        data = self._api("ac=detail&ids=" + vid)
        rows = data.get("list") or []
        if not rows:
            return {"list": []}
        v = rows[0]
        froms = str(v.get("vod_play_from") or "").split("$$$")
        names = {"vip": "VIP线路", "adysmp4": "蓝光直链",
                 "yidongyun": "移动云"}
        froms = [names.get(f, f) for f in froms if f]
        return {"list": [{
            "vod_id": vid,
            "vod_name": _html.unescape(str(v.get("vod_name") or vid)),
            "vod_pic": str(v.get("vod_pic") or ""),
            "vod_remarks": str(v.get("vod_remarks") or ""),
            "vod_actor": str(v.get("vod_actor") or "")[:300],
            "vod_director": str(v.get("vod_director") or "")[:100],
            "vod_area": str(v.get("vod_area") or "")[:50],
            "vod_year": str(v.get("vod_year") or "")[:10],
            "type_name": str(v.get("vod_class") or v.get("type_name")
                             or "")[:50],
            "vod_content": re.sub(r"<[^>]+>", " ",
                                  str(v.get("vod_content") or ""))[:2000],
            "vod_play_from": "$$$".join(froms),
            "vod_play_url": str(v.get("vod_play_url") or ""),
        }]}

    def searchContent(self, key, quick=False, pg="1", *args, **kwargs):
        data = self._api("ac=detail&wd=%s&pg=%d" % (
            quote(str(key or "")), int(pg)))
        return {"list": [self._vod(v) for v in data.get("list") or []],
                "page": int(pg),
                "pagecount": int(data.get("pagecount") or pg),
                "limit": 20, "total": int(data.get("total") or 0)}

    def playerContent(self, flag, id, vipFlags=None, *args, **kwargs):
        url = str(id or "")
        return {"parse": 0 if url.startswith("http") else 1,
                "url": url,
                "header": {"User-Agent": self.header["User-Agent"],
                           "Referer": self.host + "/"}}

    def localProxy(self, param=None, *args, **kwargs):
        return [404, "text/plain", b"", None]
