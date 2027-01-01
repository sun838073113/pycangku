# -*- coding: utf-8 -*-
# 雪糕TV TVBox Spider
# 作者：海豚佬
"""
xgitv.com 实测（2027-01-01，www 子域连不上、裸域名直连）：
- 4 个一级分类（电影/剧集/综艺/动漫），电影、剧集带二级分类，
  综艺、动漫站点本身无二级；筛选为字母 + 最新/最热/评分排序。
- 列表 /vodshow/<slug>-<area>-<by>-<class>-<lang>-<letter>---<pg>---<year>.html，
  每页 36 条，尾页链接给总页数。详情 /voddetail/<id>.html，
  带主演/导演/地区/年份/类型/简介，选集 /vodplay/<id>-<sid>-<nid>.html。
- 播放页 player_aaaa encrypt=1（unescape）/2（base64+unescape）解 m3u8 直链，
  样本实测。搜索 /vodsearch/<关键词>-------------.html。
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
    name = "雪糕TV"
    host = "https://xgitv.com"
    header = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-S9080) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0.0.0 Mobile Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": "https://xgitv.com/",
    }
    CLASSES = [("dianying", "电影"), ("dianshiju", "剧集"),
               ("zongyi", "综艺"), ("dongman", "动漫")]
    SUBS = {
        "dianying": [("zilei1", "动作片"), ("zilei2", "喜剧片"),
                     ("zilei3", "爱情片"), ("zilei4", "科幻片"),
                     ("zilei5", "恐怖片"), ("zilei6", "剧情片"),
                     ("zilei7", "战争片"), ("jilupian", "纪录片"),
                     ("qita", "其他")],
        "dianshiju": [("zilei8", "国产剧"), ("zilei9", "港台剧"),
                      ("zilei10", "日韩剧"), ("zilei11", "欧美剧"),
                      ("haiwaiju", "海外剧")],
    }
    _sess = None

    def __init__(self, *args, **kwargs):
        try:
            super().__init__(*args, **kwargs)
        except Exception:
            pass
        self.name = "雪糕TV"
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
                    r = self._sess.get(url, headers=self.header, timeout=20)
                    if r.status_code == 200 and r.text:
                        return r.text
                else:
                    import urllib.request
                    req = urllib.request.Request(url, headers=self.header)
                    with urllib.request.urlopen(req, timeout=20) as resp:
                        return resp.read().decode("utf-8", "ignore")
            except Exception:
                continue
        return ""

    def _items(self, text):
        out, seen = [], set()
        for m in re.finditer(
                r'<a class="hl-item-thumb[^"]*" href="/voddetail/(\d+)\.html"'
                r' title="([^"]*)" data-original="([^"]*)">'
                r'(?:.*?<span class="hl-lc-1 remarks">([^<]*)</span>)?',
                text or "", re.S):
            vid = m.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            pic = _html.unescape(m.group(3))
            if pic.startswith("/"):
                pic = self.host + pic
            out.append({"vod_id": vid,
                        "vod_name": _html.unescape(m.group(2)).strip(),
                        "vod_pic": pic,
                        "vod_remarks": _html.unescape(
                            (m.group(4) or "").strip())})
        return out

    def _filters(self):
        def opts(pairs):
            return [{"n": n, "v": v} for v, n in pairs]

        return {
            "letter": {"key": "letter", "name": "字母",
                       "value": opts([("", "全部")] +
                                     [(c, c) for c in
                                      "ABCDEFGHIJKLMNOPQRSTUVWXYZ"] +
                                     [("0-9", "0-9")])},
            "by": {"key": "by", "name": "排序",
                   "value": opts([("", "默认"), ("time", "按最新"),
                                  ("hits", "按最热"),
                                  ("score", "按评分")])},
        }

    def homeContent(self, filter=None, *args, **kwargs):
        classes, filters = [], {}
        for tid, tname in self.CLASSES:
            classes.append({"type_id": tid, "type_name": tname})
            rows = []
            if tid in self.SUBS:
                rows.append({
                    "key": "tid", "name": "分类",
                    "value": [{"n": "全部", "v": tid}] +
                             [{"n": n, "v": v} for v, n in self.SUBS[tid]]})
            f = self._filters()
            rows.extend([f["letter"], f["by"]])
            filters[tid] = rows
        return {"class": classes, "filters": filters,
                "list": self._items(self._get("/"))}

    def homeVideoContent(self, *args, **kwargs):
        return {"list": self._items(self._get("/"))}

    def categoryContent(self, tid, pg=1, filter=None, extend=None,
                        *args, **kwargs):
        tid = str(tid)
        pg = int(pg)
        ext = extend or {}
        slug = str(ext.get("tid") or tid)
        by = quote(str(ext.get("by") or ""))
        letter = quote(str(ext.get("letter") or ""))
        path = "/vodshow/%s--%s---%s---%d---.html" % (slug, by, letter, pg)
        text = self._get(path)
        items = self._items(text)
        pages = [int(x) for x in re.findall(
            r"/vodshow/%s-[^\"]*?---(\d+)---\.html" % re.escape(slug),
            text)]
        pagecount = max(pages) if pages else pg
        return {"list": items, "page": pg, "pagecount": pagecount,
                "limit": 36, "total": pagecount * 36}

    def _meta(self, text):
        plain = re.sub(r"<[^>]+>", " ", text or "")
        plain = _html.unescape(plain).replace("\xa0", " ")
        plain = re.sub(r"[ \t]+", " ", plain)

        def grab(label, stops):
            m = re.search(label + r"[:：]\s*(.+?)(?=" + stops + r"|$)",
                          plain, re.S)
            return m.group(1).strip(" /\n") if m else ""

        return {
            "vod_actor": grab("主演", r"导演[:：]")[:300],
            "vod_director": grab("导演", r"年份[:：]")[:100],
            "vod_area": grab("地区", r"类型[:：]")[:50],
            "vod_year": grab("年份", r"地区[:：]")[:10],
            "type_name": grab("类型", r"时长[:：]")[:50],
            "vod_content": grab("简介", r"相关推荐|猜你喜欢")[:2000],
        }

    def detailContent(self, ids, *args, **kwargs):
        vid = ids[0] if isinstance(ids, (list, tuple)) else ids
        m = re.search(r"(\d+)", str(vid))
        vid = m.group(1) if m else str(vid)
        text = self._get("/voddetail/%s.html" % vid)
        if not text:
            return {"list": []}
        mt = re.search(r'《([^》]+)》', text) or \
            re.search(r"<title>([^<]+)", text)
        mp = re.search(r'data-original="([^"]+)"', text)
        pic = _html.unescape(mp.group(1)) if mp else ""
        if pic.startswith("/"):
            pic = self.host + pic
        line_names = re.findall(
            r'class="hl-tabs-btn[^"]*" href="javascript:void\(0\);" alt="([^"]+)"',
            text)
        lines = {}
        for lm in re.finditer(
                r'href="/vodplay/%s-(\d+)-(\d+)\.html"[^>]*>(.*?)</a>' % vid,
                text, re.S):
            sid, nid = int(lm.group(1)), int(lm.group(2))
            label = re.sub(r"<[^>]+>", "", lm.group(3)).strip() or str(nid)
            lines.setdefault(sid, {})[nid] = "%s$%s-%d-%d" % (
                label, vid, sid, nid)
        froms, urls = [], []
        for i, sid in enumerate(sorted(lines)):
            froms.append(line_names[i] if i < len(line_names)
                         else "线路%d" % sid)
            urls.append("#".join(lines[sid][k] for k in sorted(lines[sid])))
        return {"list": [{
            "vod_id": vid,
            "vod_name": _html.unescape(mt.group(1)).strip() if mt else vid,
            "vod_pic": pic,
            "vod_remarks": "",
            **self._meta(text),
            "vod_play_from": "$$$".join(froms),
            "vod_play_url": "$$$".join(urls),
        }]}

    def searchContent(self, key, quick=False, pg="1", *args, **kwargs):
        pg = int(pg)
        path = "/vodsearch/%s-------------%s.html" % (
            quote(str(key or "")), pg if pg > 1 else "")
        items = self._items(self._get(path))
        return {"list": items, "page": pg,
                "pagecount": pg + 1 if len(items) >= 36 else pg,
                "limit": 36, "total": len(items)}

    def playerContent(self, flag, id, vipFlags=None, *args, **kwargs):
        text = self._get("/vodplay/%s.html" % str(id or ""))
        url = ""
        m = re.search(r"player_aaaa\s*=\s*(\{.*?\})\s*</script>",
                      text or "", re.S)
        if m:
            try:
                data = json.loads(m.group(1))
                url = str(data.get("url") or "")
                enc = str(data.get("encrypt") or "0")
                if enc == "2" and url:
                    url = unquote(base64.b64decode(url).decode(
                        "utf-8", "ignore"))
                elif enc == "1" and url:
                    url = unquote(url)
            except Exception:
                url = ""
        if url.startswith("/"):
            url = self.host + url
        return {"parse": 0 if url else 1,
                "url": url or "%s/vodplay/%s.html" % (self.host, id),
                "header": {"User-Agent": self.header["User-Agent"],
                           "Referer": self.host + "/"}}

    def localProxy(self, param=None, *args, **kwargs):
        return [404, "text/plain", b"", None]
