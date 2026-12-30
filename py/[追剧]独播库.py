# -*- coding: utf-8 -*-
# 独播库 TVBox Spider
# 作者：海豚佬
"""
结构（2026-12-30 实测 www.dbku.tv，MacCMS，免登录）：
- 一级分类：连续剧 2 / 电影 1 / 综艺 3 / 动漫 4。连续剧带二级
  陆剧 13 / 日韩剧 15 / 短剧 21 / 台泰剧 14；各分类带类型、地区、
  语言、年份、字母、排序筛选（vodshow 12 段格式实测）。
- 列表 /vodshow/<tid>-<area>-<by>-<class>-<lang>-<letter>---<pg>---<year>.html，
  每页 48 条，尾页链接给总页数。卡片 myui-vodlist__thumb：
  title 标题、data-original 封面（image.tmdb.org，实测真图片）、
  pic-text 备注（正片/更新至N集）。
- 详情 /voddetail/<id>.html，选集 /vodplay/<id>-<sid>-<nid>.html。
- 播放页 player_data encrypt=2：url 先 base64 解码再 unescape 得
  m3u8 直链（vid.dbokutv.com，实测播放列表 200）。
- 搜索 /vodsearch/-------------.html?wd=<关键词>。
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


def _opts(names):
    return [{"n": "全部", "v": ""}] + [{"n": n, "v": n} for n in names]


class Spider(_BaseSpider):
    AUTHOR = "海豚佬"
    name = "独播库"
    host = "https://www.dbku.tv"
    header = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-S9080) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0.0.0 Mobile Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": "https://www.dbku.tv/",
    }
    CLASSES = [("2", "连续剧"), ("1", "电影"), ("3", "综艺"), ("4", "动漫")]
    SUBS = [("13", "大陆剧"), ("15", "日韩剧"), ("21", "短剧"), ("14", "台泰剧")]
    CLASS_FILTERS = {
        "1": "喜剧 爱情 恐怖 动作 科幻 剧情 警匪 战争 犯罪 动画 奇幻 武侠 冒险 悬疑 惊悚 古装 同性".split(),
        "2": "悬疑 武侠 科幻 都市 爱情 古装 战争 青春 偶像 喜剧 家庭 奇幻 剧情 乡村 年代 警匪 谍战 历险 罪案 宫廷 经典 动作 惊悚 历史 穿越 同性".split(),
        "3": "真人秀 选秀 竞演 情感 旅游 音乐 美食 纪实 生活 游戏互动 竞技 搞笑 脱口秀".split(),
        "4": "武侠 科幻 热血 推理 爆笑 冒险 校园 动作 机战 竞技 少女 格斗 恋爱 魔幻".split(),
    }
    AREA_FILTERS = {
        "1": "大陆 台湾 韩国 英国 法国 加拿大 澳大利亚".split(),
        "2": "大陆 台湾 韩国 日本 新加坡 泰国".split(),
        "3": "大陆 韩国".split(),
        "4": "大陆 日本 法国 美国".split(),
    }
    LANG_FILTERS = {
        "1": "国语 韩语 英语 法语".split(),
        "2": "国语 韩语 泰语 日语".split(),
        "3": "国语 韩语".split(),
        "4": "国语 日语 英语".split(),
    }
    _sess = None

    def __init__(self, *args, **kwargs):
        try:
            super().__init__(*args, **kwargs)
        except Exception:
            pass
        self.name = "独播库"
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
        for _ in range(3):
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
                r'<a class="myui-vodlist__thumb[^"]*" href="/voddetail/(\d+)\.html"'
                r' title="([^"]*)" data-original="([^"]*)"(.*?)</a>',
                text or "", re.S):
            vid = m.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            rm = re.search(r'pic-text[^>]*>([^<]*)<', m.group(4))
            out.append({"vod_id": vid,
                        "vod_name": _html.unescape(m.group(2)).strip(),
                        "vod_pic": _html.unescape(m.group(3)),
                        "vod_remarks": rm.group(1).strip() if rm else ""})
        return out

    def _filters(self, tid):
        rows = []
        if tid == "2":
            rows.append({"key": "sub", "name": "分类",
                         "value": [{"n": "全部", "v": ""}] +
                                  [{"n": n, "v": t} for t, n in self.SUBS]})
        rows.append({"key": "class", "name": "类型",
                     "value": _opts(self.CLASS_FILTERS.get(tid, []))})
        rows.append({"key": "area", "name": "地区",
                     "value": _opts(self.AREA_FILTERS.get(tid, []))})
        rows.append({"key": "lang", "name": "语言",
                     "value": _opts(self.LANG_FILTERS.get(tid, []))})
        rows.append({"key": "year", "name": "年份",
                     "value": _opts([str(y) for y in range(2026, 2016, -1)] +
                                    ["更早"])})
        rows.append({"key": "letter", "name": "字母",
                     "value": _opts(list("ABCDEFGHIJKLMNOPQRSTUVWXYZ") +
                                    ["0~9"])})
        rows.append({"key": "by", "name": "排序",
                     "value": [{"n": "时间", "v": ""},
                               {"n": "人气", "v": "人气"},
                               {"n": "评分", "v": "评分"}]})
        return rows

    def homeContent(self, filter=None, *args, **kwargs):
        classes = [{"type_id": t, "type_name": n} for t, n in self.CLASSES]
        filters = {t: self._filters(t) for t, _ in self.CLASSES}
        return {"class": classes, "filters": filters,
                "list": self._items(self._get("/"))}

    def homeVideoContent(self, *args, **kwargs):
        return {"list": self._items(self._get("/"))}

    def categoryContent(self, tid, pg=1, filter=None, extend=None,
                        *args, **kwargs):
        tid = str(tid)
        ext = extend or {}
        if tid == "2" and ext.get("sub"):
            tid = str(ext["sub"])
        seg = [tid,
               quote(str(ext.get("area", "")), safe=""),
               quote(str(ext.get("by", "")), safe=""),
               quote(str(ext.get("class", "")), safe=""),
               quote(str(ext.get("lang", "")), safe=""),
               quote(str(ext.get("letter", "")), safe=""),
               "", "", str(int(pg)), "", "",
               quote(str(ext.get("year", "")), safe="")]
        text = self._get("/vodshow/" + "-".join(seg) + ".html")
        items = self._items(text)
        pages = [int(x) for x in re.findall(
            r"/vodshow/%s(?:-[^\"/]*){7}-(\d+)---" % re.escape(tid), text)]
        pagecount = max(pages) if pages else int(pg)
        return {"list": items, "page": int(pg), "pagecount": pagecount,
                "limit": 48, "total": pagecount * 48}

    def searchContent(self, key, quick=False, pg="1", *args, **kwargs):
        if int(pg) > 1:
            return {"list": [], "page": int(pg), "pagecount": 1,
                    "limit": 0, "total": 0}
        items = self._items(self._get(
            "/vodsearch/-------------.html?wd=" + quote(str(key or ""))))
        return {"list": items, "page": 1, "pagecount": 1,
                "limit": len(items), "total": len(items)}

    def detailContent(self, ids, *args, **kwargs):
        vid = ids[0] if isinstance(ids, (list, tuple)) else ids
        vid = str(vid).strip()
        m = re.search(r"(\d+)", vid)
        vid = m.group(1) if m else vid
        text = self._get("/voddetail/%s.html" % vid)
        if not text:
            return {"list": []}
        mt = re.search(r'<h1 class="title">([^<]+)</h1>', text) or \
            re.search(r"<title>([^<]+?)\s*线上看", text)
        mp = re.search(r'data-original="([^"]+)"', text)
        lines = {}
        for lm in re.finditer(
                r'href="/vodplay/%s-(\d+)-(\d+)\.html"[^>]*>(.*?)</a>' % vid,
                text, re.S):
            sid, nid = int(lm.group(1)), int(lm.group(2))
            label = re.sub(r"<[^>]+>", "", lm.group(3)).strip() or \
                "第%d集" % nid
            lines.setdefault(sid, {})[nid] = "%s$%s-%d-%d" % (
                label, vid, sid, nid)
        if not lines:
            lines = {1: {1: "播放$%s-1-1" % vid}}
        play_from, play_url = [], []
        for sid in sorted(lines):
            play_from.append("独播库" if len(lines) == 1 else "线路%d" % sid)
            play_url.append("#".join(lines[sid][n]
                                     for n in sorted(lines[sid])))
        return {"list": [{
            "vod_id": vid,
            "vod_name": _html.unescape(mt.group(1)).strip() if mt else vid,
            "vod_pic": _html.unescape(mp.group(1)) if mp else "",
            "vod_remarks": "",
            "vod_content": "",
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    def playerContent(self, flag, id, vipFlags=None, *args, **kwargs):
        # id 形如 <vid>-<sid>-<nid>
        text = self._get("/vodplay/%s.html" % str(id or ""))
        m = re.search(r"var player_data = (\{.*?\})</script>", text, re.S)
        if m:
            try:
                data = json.loads(m.group(1))
                url = data.get("url", "")
                enc = str(data.get("encrypt", "0"))
                if enc == "2":
                    url = unquote(base64.b64decode(url).decode("utf-8",
                                                               "ignore"))
                elif enc == "1":
                    url = unquote(url)
                if url.startswith("http"):
                    return {"parse": 0, "url": url,
                            "header": {"User-Agent":
                                       self.header["User-Agent"],
                                       "Referer": self.host + "/"}}
            except Exception:
                pass
        return {"parse": 1, "url": "%s/vodplay/%s.html" % (self.host, id),
                "header": {"User-Agent": self.header["User-Agent"],
                           "Referer": self.host + "/"}}

    def localProxy(self, param=None, *args, **kwargs):
        return [404, "text/plain", b"", None]
