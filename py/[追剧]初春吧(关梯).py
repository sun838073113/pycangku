# -*- coding: utf-8 -*-
# 初春吧 TVBox Spider
# 作者：海豚佬
"""
按爸爸提供的 mspoultry.net 首页/各分类/详情/播放页源码重写（2026-12-31）。
MacCMS ewave 模板，免登录；本站挂 Cloudflare 盾，壳里关 VPN 试
（飘零影院同法已通），助手出口被拦，解析器用源码样本离线验证。
- 一级：电影/电视剧/短剧/动漫/综艺/网飞新剧/AI漫剧，全部带二级与
  类型/年份/时间·人气·评分排序筛选（AI漫剧与动漫共用二级，官网如此）。
- 列表 /tv/<id>.html，筛选 /tv/<id>/class/<类型>.html 等，翻页
  /tv/<id>/page/<pg>.html，每页 36 条。多筛选组合路径未验证。
- 卡片 ewave-vodlist__thumb，详情 /video/<id>.html，选集
  /play/<id>/<sid>/<nid>.html；播放页 player_aaaa encrypt=0 直链
  m3u8，1/2 按 MacCMS 通例解。搜索 /search.html?wd=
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
    name = "初春吧"
    host = "https://www.mspoultry.net"
    header = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-S9080) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0.0.0 Mobile Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": "https://www.mspoultry.net/",
    }
    CLASSES = [
    [
        "1",
        "电影"
    ],
    [
        "2",
        "电视剧"
    ],
    [
        "3",
        "短剧"
    ],
    [
        "4",
        "动漫"
    ],
    [
        "5",
        "综艺"
    ],
    [
        "48",
        "网飞新剧"
    ],
    [
        "47",
        "AI漫剧"
    ]
]
    SUBS = {
    "1": [
        [
            "6",
            "剧情片"
        ],
        [
            "7",
            "动作片"
        ],
        [
            "8",
            "冒险片"
        ],
        [
            "9",
            "喜剧片"
        ],
        [
            "10",
            "奇幻片"
        ],
        [
            "11",
            "恐怖片"
        ],
        [
            "16",
            "悬疑片"
        ],
        [
            "17",
            "惊悚片"
        ],
        [
            "18",
            "灾难片"
        ],
        [
            "19",
            "爱情片"
        ],
        [
            "20",
            "犯罪片"
        ],
        [
            "21",
            "科幻片"
        ],
        [
            "22",
            "动画电影"
        ],
        [
            "28",
            "战争片"
        ],
        [
            "29",
            "经典片"
        ]
    ],
    "2": [
        [
            "12",
            "国产剧"
        ],
        [
            "13",
            "港剧"
        ],
        [
            "14",
            "韩剧"
        ],
        [
            "15",
            "日剧"
        ],
        [
            "23",
            "泰剧"
        ],
        [
            "24",
            "台剧"
        ],
        [
            "25",
            "欧美剧"
        ],
        [
            "26",
            "新马剧"
        ],
        [
            "27",
            "纪录片"
        ]
    ],
    "3": [
        [
            "41",
            "总裁短剧"
        ],
        [
            "42",
            "神豪短剧"
        ],
        [
            "43",
            "穿越重生短剧"
        ],
        [
            "44",
            "都市短剧"
        ],
        [
            "45",
            "年代短剧"
        ],
        [
            "46",
            "长篇剧场"
        ]
    ],
    "4": [
        [
            "36",
            "国产动漫"
        ],
        [
            "37",
            "日本动漫"
        ],
        [
            "38",
            "韩国动漫"
        ],
        [
            "39",
            "欧美动漫"
        ],
        [
            "40",
            "港台动漫"
        ]
    ],
    "5": [
        [
            "30",
            "国产综艺"
        ],
        [
            "31",
            "港台综艺"
        ],
        [
            "32",
            "韩国综艺"
        ],
        [
            "33",
            "日本综艺"
        ],
        [
            "35",
            "欧美综艺"
        ]
    ],
    "48": [
        [
            "49",
            "网飞电影"
        ],
        [
            "50",
            "网飞自制剧"
        ]
    ],
    "47": [
        [
            "36",
            "国产动漫"
        ],
        [
            "37",
            "日本动漫"
        ],
        [
            "38",
            "韩国动漫"
        ],
        [
            "39",
            "欧美动漫"
        ],
        [
            "40",
            "港台动漫"
        ]
    ]
}
    CLASSF = {
    "1": [
        "剧情",
        "喜剧",
        "动作",
        "恐怖",
        "爱情",
        "科幻",
        "惊悚",
        "战争",
        "犯罪",
        "悬疑",
        "奇幻"
    ],
    "2": [
        "喜剧",
        "爱情",
        "悬疑",
        "古装",
        "剧情",
        "武侠",
        "都市",
        "仙侠",
        "谍战",
        "战争",
        "奇幻",
        "冒险"
    ],
    "3": [
        "现代都市",
        "女频恋爱",
        "古装仙侠",
        "反转爽剧",
        "穿越",
        "逆袭",
        "脑洞悬疑",
        "甜宠",
        "重生",
        "虐恋",
        "现代言情",
        "神豪",
        "悬疑"
    ],
    "4": [
        "剧情",
        "奇幻",
        "犯罪",
        "悬疑",
        "惊悚",
        "喜剧",
        "古装",
        "爱情",
        "科幻",
        "动作"
    ],
    "5": [
        "古装",
        "剧情",
        "喜剧",
        "动作",
        "都市",
        "爱情",
        "穿越",
        "科幻",
        "逆袭",
        "惊悚",
        "悬疑",
        "犯罪",
        "武侠",
        "谍战",
        "冒险"
    ],
    "48": [
        "古装",
        "剧情",
        "喜剧",
        "动作",
        "都市",
        "爱情",
        "穿越",
        "科幻",
        "逆袭",
        "惊悚",
        "悬疑",
        "犯罪",
        "武侠",
        "谍战",
        "冒险"
    ],
    "47": [
        "剧情",
        "奇幻",
        "犯罪",
        "悬疑",
        "惊悚",
        "喜剧",
        "古装",
        "爱情",
        "科幻",
        "动作"
    ]
}
    
    _sess = None

    def __init__(self, *args, **kwargs):
        try:
            super().__init__(*args, **kwargs)
        except Exception:
            pass
        self.name = "初春吧"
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
        for m in re.finditer(r'<a class="ewave-vodlist__thumb[^"]*" href="/video/(\d+)\.html"'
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
        
        rows.append({"key": "year", "name": "年份",
                     "value": _opts([str(y)
                                     for y in range(2026, 2011, -1)])})
        rows.append({"key": "by", "name": "排序", "value": [{"n": "时间", "v": "time"}, {"n": "人气", "v": "hits"}, {"n": "评分", "v": "score"}]})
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
        cls = str(ext.get("class", ""))
        year = str(ext.get("year", ""))
        by = str(ext.get("by", ""))
        pg = int(pg)
        parts = ["/tv/" + slug]
        if cls:
            parts.append("/class/" + quote(cls, safe=""))
        if year:
            parts.append("/year/" + year)
        if by and by != "time":
            parts.append("/by/" + by)
        if pg > 1 or len(parts) > 1:
            parts.append("/page/%d" % pg)
        text = self._get("".join(parts) + ".html")
        items = self._items(text)
        pages = [int(x) for x in re.findall(
            r"/tv/%s(?:/[^\"/]+/[^\"/]+)*/page/(\d+)\.html" % re.escape(slug),
            text)]
        pagecount = max(pages) if pages else pg
        return {"list": items, "page": pg, "pagecount": pagecount,
                "limit": 36, "total": pagecount * 36}

    def searchContent(self, key, quick=False, pg="1", *args, **kwargs):
        if int(pg) > 1:
            return {"list": [], "page": int(pg), "pagecount": 1,
                    "limit": 0, "total": 0}
        items = self._items(self._get(
            "/search.html?wd=" + quote(str(key or ""))))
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
        return self._detail_from(self._get("/video/%s.html" % vid), vid)

    def _detail_from(self, text, vid):
        if not text:
            return {"list": []}
        mt = re.search(r'<h1 class="title"><span>([^<]+)</span>', text) or \
            re.search(r"<title>《([^》]+)》", text)
        mp = re.search(r'data-original="([^"]+)"', text)
        blocks = re.split(r'class="ewave-pannel-box[^"]*playlist', text)[1:] \
            or [text]
        play_from, play_url = [], []
        for block in blocks:
            nm = re.search(r"<h3[^>]*>(.*?)</h3>", block, re.S)
            name = re.sub(r"<[^>]+>", "", nm.group(1)).strip() if nm else ""
            eps = {}
            for lm in re.finditer(
                    r'href="/play/%s/(\d+)/(\d+)\.html"[^>]*>(.*?)</a>' % vid,
                    block, re.S):
                sid, nid = int(lm.group(1)), int(lm.group(2))
                label = re.sub(r"<[^>]+>", "", lm.group(3)).strip() or \
                    "第%d集" % nid
                if label == "立即播放":
                    continue
                eps[nid] = "%s$%s/%d/%d" % (label, vid, sid, nid)
            if eps:
                play_from.append(name or "线路%d" % (len(play_from) + 1))
                play_url.append("#".join(eps[n] for n in sorted(eps)))
        if not play_url:
            play_from, play_url = ["初春吧"], ["播放$%s/1/1" % vid]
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
        return self._play_from(self._get("/play/%s.html" % str(id or "")), id)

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
        return {"parse": 1, "url": "%s/play/%s.html" % (self.host, id),
                "header": {"User-Agent": self.header["User-Agent"],
                           "Referer": self.host + "/"}}

    def localProxy(self, param=None, *args, **kwargs):
        return [404, "text/plain", b"", None]
