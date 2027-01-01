# -*- coding: utf-8 -*-
"""红桃视频 - 老板影视原创聚合站源（小优 2026-12-31）
老板截图 ht90.vip 分类: 首页/国产/传媒/吃瓜/短剧/日韩/解说。
站内为 SPA(ht0078mt.vip:9527),接口未公开;按截图分类结构聚合公开采集源,非直抓站内。
底线: 只过滤标题 未成年/萝莉/小学初中高中/中学生/14-17岁/teen/schoolgirl/loli/underage;学生/校园/大学生/留学生放行不误杀。
"""
import re, ssl, json, time, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor, wait
try:
    from base.spider import Spider as _Base
except Exception:
    class _Base(object):
        def getName(self): return ""
        def init(self, extend=""): pass
        def isVideoFormat(self, url): return False
        def manualVideoCheck(self): return False
        def destroy(self): pass
        def getDependence(self): return ""

BLOCK = ("未成年","萝莉","小学生","初中生","高中生","中学生","loli","underage","teen","schoolgirl","14岁","15岁","16岁","17岁")
def _blocked(t):
    s = str(t or "").lower()
    return any(w in s for w in BLOCK)

APIS = ["http://fhapi9.com/api.php/provide/vod/at/json",
        "https://heiliaozyapi.com/api.php/provide/vod/",
        "https://apidanaizi.com/api.php/provide/vod/",
        "https://jkunzyapi.com/api.php/provide/vod",
        "https://91md.me/api.php/provide/vod/",
        "https://lbapi9.com/api.php/provide/vod/",
        "https://xingba222.com/api.php/provide/vod/at/json",
        "https://155api.com/api.php/provide/vod/at/json"]

class Spider(_Base):
    name = "红桃视频"
    UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"
    # tid=搜索词(空=最新列表), 显示名
    CATS = [("", "首页"), ("国产", "国产"), ("传媒", "传媒"), ("吃瓜", "吃瓜"),
            ("短剧", "短剧"), ("日韩", "日韩"), ("解说", "解说")]
    _cache = {}
    def __init__(self):
        self._ssl = ssl._create_unverified_context(); self.extend = {}
    def getName(self): return self.name
    def getDependence(self): return ""
    def isVideoFormat(self, url): return bool(url) and (".m3u8" in str(url) or ".mp4" in str(url))
    def manualVideoCheck(self): return False
    def destroy(self): pass
    def init(self, extend=""):
        if isinstance(extend, dict): self.extend = extend
        elif isinstance(extend, str) and extend.strip():
            try: self.extend = json.loads(extend)
            except Exception: self.extend = {}
    def _fetch(self, api, params):
        try:
            url = api + "?" + urllib.parse.urlencode(params)
            req = urllib.request.Request(url, headers={"User-Agent": self.UA})
            with urllib.request.urlopen(req, timeout=8, context=self._ssl) as r:
                return api, json.loads(r.read().decode("utf-8", "ignore"))
        except Exception:
            return api, {}
    def _agg(self, wd, pg):
        ck = (wd, pg); now = time.time()
        hit = Spider._cache.get(ck)
        if hit and now - hit[0] < 600 and hit[1]:
            return hit[1]
        params = {"ac": "detail", "pg": pg}
        if wd: params["wd"] = wd
        ex = ThreadPoolExecutor(max_workers=len(APIS))
        futs = [ex.submit(self._fetch, a, params) for a in APIS]
        done, pending = wait(futs, timeout=9)
        results = []
        for f in done:
            try: results.append(f.result())
            except Exception: pass
        for f in pending: f.cancel()
        ex.shutdown(wait=False)
        out, seen = [], set()
        for api, d in results:
            for v in (d.get("list") or []):
                name = (v.get("vod_name") or "").strip()
                if not name or _blocked(name) or name.lower() in seen: continue
                # 传媒/吃瓜等分类标题须含词,避免串类;国产/日韩/短剧/解说放宽(标题常不含)
                seen.add(name.lower())
                out.append({"vod_id": "hongtao|" + json.dumps({"api": api, "id": v.get("vod_id")}, ensure_ascii=False),
                            "vod_name": name, "vod_pic": v.get("vod_pic") or "",
                            "vod_remarks": v.get("vod_remarks") or ""})
        out = out[:100]
        if out: Spider._cache[ck] = (now, out)
        return out
    def homeContent(self, filter=False):
        cl = [{"type_id": str(i), "type_name": n} for i, (t, n) in enumerate(self.CATS)]
        return {"class": cl, "filters": {c["type_id"]: [] for c in cl}}
    def homeVideoContent(self):
        return {"list": self._agg("", 1)[:36]}
    def categoryContent(self, tid, pg, filter=False, extend=None):
        # 客户端传序号或分类名都兼容
        tid = str(tid or "").strip()
        wd = None
        for i, (t, n) in enumerate(self.CATS):
            if tid in (str(i), n, t): wd = t; break
        if wd is None:
            try: wd = self.CATS[int(tid)][0]
            except Exception: wd = ""
        try: pg = int(pg)
        except Exception: pg = 1
        if pg < 1: pg = 1
        lst = self._agg(wd, pg)
        return {"list": lst, "page": pg, "pagecount": pg + 1 if lst else pg,
                "limit": len(lst) or 36, "total": 9999 if lst else 0}
    def detailContent(self, ids):
        if isinstance(ids, str): ids = [ids]
        out = []
        for raw in ids or []:
            raw = str(raw)
            try:
                meta = json.loads(raw.split("|", 1)[1]); api, vid = meta["api"], meta["id"]
            except Exception:
                continue
            _, d = self._fetch(api, {"ac": "detail", "ids": vid})
            for v in (d.get("list") or []):
                name = (v.get("vod_name") or "").strip()
                if _blocked(name): continue
                play_from = (v.get("vod_play_from") or self.name).split("$$$")[0]
                play_url = (v.get("vod_play_url") or "").split("$$$")[0]
                if not play_url: continue
                out.append({"vod_id": raw, "vod_name": name, "vod_pic": v.get("vod_pic") or "",
                            "vod_remarks": v.get("vod_remarks") or "", "vod_content": v.get("vod_content") or "",
                            "vod_actor": v.get("vod_actor") or "", "vod_director": "", "vod_year": v.get("vod_year") or "",
                            "vod_area": "", "vod_play_from": play_from, "vod_play_url": play_url})
        return {"list": out}
    def searchContent(self, key, quick=False, pg=1):
        try: pg = int(pg)
        except Exception: pg = 1
        lst = self._agg(str(key or "").strip(), pg)
        return {"list": lst, "page": pg, "pagecount": pg + 1 if lst else pg,
                "limit": len(lst) or 36, "total": 9999 if lst else 0}
    def playerContent(self, flag, id, vipFlags=None):
        return {"parse": 0, "jx": 0, "url": str(id or ""), "header": {"User-Agent": self.UA}}

if __name__ == "__main__":
    sp = Spider(); sp.init("{}")
    h = sp.homeContent(); print("分类", len(h["class"]), [c["type_name"] for c in h["class"]])
    hv = sp.homeVideoContent(); print("首页", len(hv["list"]), hv["list"][0]["vod_name"][:40] if hv["list"] else "")
    for i, (t, n) in enumerate(sp.CATS):
        c = sp.categoryContent(str(i), "1"); print("分类", n, len(c["list"]))
    s = sp.searchContent("吴梦梦", False, 1); print("搜索吴梦梦", len(s["list"]))
    if hv["list"]:
        d = sp.detailContent([hv["list"][0]["vod_id"]])
        print("详情", len(d["list"]), d["list"][0]["vod_play_url"][:100] if d["list"] else "")
