# -*- coding: utf-8 -*-
# 飘零影院 TVBox Spider
# 作者：海豚佬
"""
按爸爸提供的 pl2019.com 首页/各分类/详情/播放页源码重写（2026-12-31）。
MacCMS stui 模板，免登录；本站挂 Cloudflare 盾，壳里关 VPN 可用
（爸爸真机确认），助手出口被拦，解析器用源码样本离线验证。
- 一级：电影/连续剧/综艺/动漫/私人影视/短剧；电影、连续剧带二级；
  各分类带类型（私人影视无）/地区/年份/时间·热门排序筛选。
- 列表 /list/<slug>-<area>-<by>-<class>--------<year>/，翻页
  /pl/<slug>-<pg>/，每页 30 条。卡片 stui-vodlist__thumb，详情 /plvod/<id>/。
- 详情按线路分块选集 /pl2020/<id>-<sid>-<nid>/；播放页 player_aaaa
  encrypt=0 直链 m3u8，1/2 按 MacCMS 通例解。搜索 /search/-------------/?wd=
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
    name = "飘零影院"
    host = "https://pl2019.com"
    header = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-S9080) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0.0.0 Mobile Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": "https://pl2019.com/",
    }
    CLASSES = [
    [
        "dianying",
        "电影"
    ],
    [
        "lianxuju",
        "连续剧"
    ],
    [
        "zongyi",
        "综艺"
    ],
    [
        "dongman",
        "动漫"
    ],
    [
        "lunlipian",
        "私人影视"
    ],
    [
        "duanju",
        "短剧"
    ]
]
    SUBS = {
    "dianying": [
        [
            "dongzuopian",
            "动作片"
        ],
        [
            "xijupian",
            "喜剧片"
        ],
        [
            "aiqingpian",
            "爱情片"
        ],
        [
            "kehuanpian",
            "科幻片"
        ],
        [
            "kongbupian",
            "恐怖片"
        ],
        [
            "juqingpian",
            "剧情片"
        ],
        [
            "zhanzhengpian",
            "战争片"
        ],
        [
            "jilupian",
            "纪录片"
        ]
    ],
    "lianxuju": [
        [
            "guochanju",
            "国产剧"
        ],
        [
            "xianggangiju",
            "香港剧"
        ],
        [
            "taiwanju",
            "台湾剧"
        ],
        [
            "renbenju",
            "日本剧"
        ],
        [
            "hanguoju",
            "韩国剧"
        ],
        [
            "oymeiju",
            "欧美剧"
        ],
        [
            "haiwaiju",
            "海外剧"
        ]
    ]
}
    CLASSF = {
    "dianying": [
        "喜剧",
        "爱情",
        "恐怖",
        "动作",
        "科幻",
        "剧情",
        "战争",
        "警匪",
        "犯罪",
        "动画",
        "奇幻",
        "武侠",
        "冒险",
        "枪战",
        "悬疑",
        "惊悚",
        "经典",
        "青春",
        "文艺",
        "微电影",
        "古装",
        "历史",
        "运动",
        "农村",
        "儿童",
        "网络电影"
    ],
    "lianxuju": [
        "古装",
        "战争",
        "青春偶像",
        "喜剧",
        "家庭",
        "犯罪",
        "动作",
        "奇幻",
        "剧情",
        "历史",
        "经典",
        "乡村",
        "情景",
        "商战",
        "网剧",
        "其他"
    ],
    "zongyi": [
        "选秀",
        "情感",
        "访谈",
        "播报",
        "旅游",
        "音乐",
        "美食",
        "纪实",
        "曲艺",
        "生活",
        "游戏互动",
        "财经",
        "求职"
    ],
    "dongman": [
        "情感",
        "科幻",
        "热血",
        "推理",
        "搞笑",
        "冒险",
        "萝莉",
        "校园",
        "动作",
        "机战",
        "运动",
        "战争",
        "少年",
        "少女",
        "社会",
        "原创",
        "亲子",
        "益智",
        "励志",
        "其他"
    ],
    "duanju": [
        "女频恋爱",
        "反转爽剧",
        "脑洞悬疑",
        "年代穿越",
        "古装仙侠",
        "现代都市",
        "爽文短剧"
    ]
}
    AREAF = "大陆 香港 台湾 美国 法国 英国 日本 韩国 德国 泰国 印度 其他".split()
    _sess = None

    def __init__(self, *args, **kwargs):
        try:
            super().__init__(*args, **kwargs)
        except Exception:
            pass
        self.name = "飘零影院"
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
                    if r.status_code == 200 and r.text and \
                            "Just a moment" not in r.text[:2000]:
                        return r.text
                else:
                    import urllib.request
                    req = urllib.request.Request(url, headers=self.header)
                    with urllib.request.urlopen(req, timeout=20) as resp:
                        text = resp.read().decode("utf-8", "ignore")
                        if "Just a moment" not in text[:2000]:
                            return text
            except Exception:
                continue
        return ""

    def _items(self, text):
        out, seen = [], set()
        for m in re.finditer(r'<a class="stui-vodlist__thumb[^"]*" href="/plvod/(\d+)/"'
                r' title="([^"]*)" data-original="([^"]*)"(.*?)</a>', text or "", re.S):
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
        if tid in self.SUBS:
            rows.append({"key": "sub", "name": "分类",
                         "value": [{"n": "全部", "v": ""}] +
                                  [{"n": n, "v": t}
                                   for t, n in self.SUBS[tid]]})
        if tid in self.CLASSF:
            rows.append({"key": "class", "name": "类型",
                         "value": _opts(self.CLASSF[tid])})
        rows.append({"key": "area", "name": "地区",
                     "value": _opts(self.AREAF)})
        rows.append({"key": "year", "name": "年份",
                     "value": _opts([str(y)
                                     for y in range(2026, 2015, -1)])})
        rows.append({"key": "by", "name": "排序", "value": [{"n": "时间", "v": ""}, {"n": "热门", "v": "hits"}]})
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
        slug = str(ext.get("sub") or tid)
        area = str(ext.get("area", ""))
        by = str(ext.get("by", ""))
        cls = str(ext.get("class", ""))
        year = str(ext.get("year", ""))
        pg = int(pg)
        if not (area or by or cls or year):
            text = self._get("/pl/%s-%d/" % (slug, pg))
        else:
            seg = [slug, quote(area, safe=""), by, quote(cls, safe=""),
                   "", "", "", "", str(pg), "", "", year]
            text = self._get("/list/" + "-".join(seg) + "/")
        items = self._items(text)
        pages = [int(x) for x in
                 re.findall(r"/pl/%s-(\d+)/" % re.escape(slug), text)]
        pages += [int(x) for x in re.findall(
            r"/list/%s(?:-[^\"/]*){7}-(\d+)---" % re.escape(slug), text)]
        pagecount = max(pages) if pages else pg
        return {"list": items, "page": pg, "pagecount": pagecount,
                "limit": 30, "total": pagecount * 30}

    def searchContent(self, key, quick=False, pg="1", *args, **kwargs):
        if int(pg) > 1:
            return {"list": [], "page": int(pg), "pagecount": 1,
                    "limit": 0, "total": 0}
        items = self._items(self._get(
            "/search/-------------/?wd=" + quote(str(key or ""))))
        return {"list": items, "page": 1, "pagecount": 1,
                "limit": len(items), "total": len(items)}

    def _meta(self, text):
        plain = re.sub(r"<[^>]+>", " ", text or "")
        plain = _html.unescape(plain).replace("\xa0", " ")
        plain = re.sub(r"[ \t]+", " ", plain)

        def grab(label, stops):
            m = re.search(label + r"[:：]\s*(.+?)(?=" + stops + r"|$)",
                          plain, re.S)
            return m.group(1).strip(" \n") if m else ""

        actor = grab("主演", r"导演[:：]|类型[:：]|更新[:：]|简介[:：]")
        director = grab("导演", r"类型[:：]|地区[:：]|更新[:：]|简介[:：]")
        area = grab("地区", r"年份[:：]|主演[:：]")
        year = grab("年份", r"主演[:：]|时间[:：]|更新[:：]")
        vtype = grab("类型", r"地区[:：]|主演[:：]")
        content = ""
        md = re.search(r'id="desc"[\s\S]*?<p[^>]*>([\s\S]*?)</p>',
                       text or "")
        if md:
            content = re.sub(r"<[^>]+>", " ", md.group(1))
        if not content.strip():
            md = re.search(r'class="desc[^"]*"[^>]*>([\s\S]*?)</p>',
                           text or "")
            if md:
                content = re.sub(r"<[^>]+>", " ", md.group(1))
        content = _html.unescape(content).replace("\xa0", " ")
        content = re.sub(r"\s+", " ", content).strip()
        content = re.sub(r"^(剧情简介|简介)[:：]?\s*", "", content)
        if len(content) > 80:
            idx = content.find(content[:30], 30)
            if idx > 0:
                content = content[idx:].strip()
        return {"vod_actor": actor[:200], "vod_director": director[:100],
                "vod_area": area[:50], "vod_year": year[:10],
                "type_name": vtype[:50], "vod_content": content[:2000]}

    def detailContent(self, ids, *args, **kwargs):
        vid = ids[0] if isinstance(ids, (list, tuple)) else ids
        m = re.search(r"(\d+)", str(vid))
        vid = m.group(1) if m else str(vid)
        return self._detail_from(self._get("/plvod/%s/" % vid), vid)

    def _detail_from(self, text, vid):
        if not text:
            return {"list": []}
        mt = re.search(r'class="stui-vodlist__thumb picture[^"]*"[^>]*'
                       r'title="([^"]+)"', text) or \
            re.search(r"<title>《([^》]+)》", text)
        mp = re.search(r'data-original="([^"]+)"', text)
        blocks = re.split(r'class="stui-pannel-box[^"]*playlist', text)[1:]
        play_from, play_url = [], []
        for block in blocks:
            nm = re.search(r"<h3[^>]*>(.*?)</h3>", block, re.S)
            name = re.sub(r"<[^>]+>", "", nm.group(1)).strip() if nm else ""
            eps = {}
            for lm in re.finditer(
                    r'href="/pl2020/%s-(\d+)-(\d+)/"[^>]*>(.*?)</a>' % vid,
                    block, re.S):
                sid, nid = int(lm.group(1)), int(lm.group(2))
                label = re.sub(r"<[^>]+>", "", lm.group(3)).strip() or \
                    "第%d集" % nid
                eps[nid] = "%s$%s-%d-%d" % (label, vid, sid, nid)
            if eps:
                play_from.append(name or "线路%d" % (len(play_from) + 1))
                play_url.append("#".join(eps[n] for n in sorted(eps)))
        if not play_url:
            play_from, play_url = ["飘零影院"], ["播放$%s-1-1" % vid]
        return {"list": [{
            "vod_id": vid,
            "vod_name": _html.unescape(mt.group(1)).strip() if mt else vid,
            "vod_pic": _html.unescape(mp.group(1)) if mp else "",
            "vod_remarks": "",
            **self._meta(text),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    def playerContent(self, flag, id, vipFlags=None, *args, **kwargs):
        return self._play_from(self._get("/pl2020/%s/" % str(id or "")), id)

    def _play_from(self, text, id):
        m = re.search(r"var player_aaaa\s*=\s*(\{.*?\})</script>",
                      text or "", re.S)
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
        return {"parse": 1, "url": "%s/pl2020/%s/" % (self.host, id),
                "header": {"User-Agent": self.header["User-Agent"],
                           "Referer": self.host + "/"}}

    def localProxy(self, param=None, *args, **kwargs):
        return [404, "text/plain", b"", None]
