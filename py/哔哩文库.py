import html as htmlmod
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
    "https://www.biliwenku.com",
    "https://biliwenku.com",
]
UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36"
CATS = [
    ("all", "书库"),
    ("cat_01", "电击文库"),
    ("cat_02", "富士见文库"),
    ("cat_03", "角川文库"),
    ("cat_04", "MFJ文库"),
    ("cat_05", "Fami通文库"),
    ("cat_06", "GA文库"),
    ("cat_07", "HJ文库"),
    ("cat_08", "一迅社"),
    ("cat_09", "集英社文库"),
    ("cat_10", "小学馆"),
    ("cat_11", "讲谈社"),
    ("cat_12", "少女文库"),
    ("cat_13", "其他文库"),
    ("cat_14", "SF文库"),
    ("recent_update", "最近更新"),
    ("finished", "完本小说"),
    ("click_week", "周点击榜"),
    ("click_month", "月点击榜"),
    ("click_all", "总点击榜"),
    ("vote_week", "周推荐榜"),
    ("vote_month", "月推荐榜"),
    ("vote_all", "总推荐榜"),
    ("new_hot", "新书热榜"),
    ("newest", "最新入库"),
    ("favorites", "总收藏榜"),
]
RANKS = {"recent_update", "click_week", "click_month", "click_all",
         "vote_week", "vote_month", "vote_all", "new_hot", "newest", "favorites"}


def _clean(value):
    text = re.sub(r"<[^>]+>", " ", value or "")
    text = htmlmod.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _safe_name(value):
    return _clean(value).replace("#", "＃").replace("$", "＄")


class Spider(BaseSpider):
    def __init__(self):
        self.host = HOSTS[0]
        self.ext = {}

    def getName(self):
        return "哔哩文库"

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

    def _fetch(self, path):
        last = ""
        hosts = [self.host] + [h for h in HOSTS if h != self.host]
        for host in hosts:
            url = host + path
            for _ in range(2):
                try:
                    req = urllib.request.Request(url, headers={
                        "User-Agent": UA,
                        "Accept": "text/html,application/xhtml+xml",
                        "Accept-Language": "zh-CN,zh;q=0.9",
                        "Referer": host + "/",
                    })
                    ctx = ssl._create_unverified_context()
                    with urllib.request.urlopen(req, timeout=25, context=ctx) as r:
                        data = r.read().decode("utf-8", "ignore")
                    if data and len(data) > 500 and "Access denied" not in data:
                        self.host = host
                        return data
                    last = data[:120] if data else "empty"
                except Exception as e:
                    last = str(e)
        raise RuntimeError(last or "fetch failed")

    def _abs(self, url):
        url = htmlmod.unescape((url or "").strip())
        if not url:
            return ""
        if url.startswith("//"):
            return "https:" + url
        if url.startswith("/"):
            return self.host + url
        return url

    def _cards(self, page):
        out, seen = [], set()
        blocks = re.split(r'class="rank-modules-works-item[ "]', page or "")
        for block in blocks[1:]:
            m = re.search(r'href="/novel/(\d+)/"[^>]*class="rank-modules-works-item-title"[^>]*>(.*?)</a>', block, re.S)
            if not m:
                m = re.search(r'class="rank-modules-works-item-title"[^>]*href="/novel/(\d+)/"[^>]*>(.*?)</a>', block, re.S)
            if not m:
                continue
            bid, name = m.group(1), _clean(m.group(2))
            if bid in seen or not name:
                continue
            seen.add(bid)
            pic_m = re.search(r'<img[^>]+(?:src|data-src)="([^"]+)"', block)
            author_m = re.search(r'rank-modules-works-item-author">(.*?)</div>', block, re.S)
            author = ""
            category = ""
            if author_m:
                seg = author_m.group(1)
                a_m = re.search(r'href="/author/[^"]*"[^>]*>(.*?)</a>', seg, re.S)
                if a_m:
                    author = _clean(a_m.group(1))
                else:
                    author = _clean(seg).split("·")[0].strip()
                c_m = re.search(r'rank-category-tag"[^>]*>(.*?)</a>', seg, re.S)
                if c_m:
                    category = _clean(c_m.group(1))
            desc_m = re.search(r'rank-modules-works-item-desc"[^>]*>(.*?)</a>', block, re.S)
            latest_m = re.search(r'rank-modules-works-item-chapter-name">.*?<a[^>]*>(.*?)</a>', block, re.S)
            remarks = _clean(latest_m.group(1)) if latest_m else category
            out.append({
                "vod_id": bid,
                "vod_name": name,
                "vod_pic": self._abs(pic_m.group(1)) if pic_m else "",
                "vod_remarks": remarks,
                "vod_actor": author,
                "vod_class": category,
                "vod_content": _clean(desc_m.group(1))[:360] if desc_m else "",
            })
        return out

    def _pagecount(self, page, pg):
        m = re.search(r"el-pager-page-info\">[^<]*?(\d+)\s*/\s*(\d+)\s*页", page or "")
        if m:
            return int(m.group(2))
        m = re.search(r"el-pager-page-info\">第\s*\d+\s*页，共\s*(\d+)\s*页", page or "")
        if m:
            return int(m.group(1))
        return pg + (1 if "下一页" in (page or "") else 0)

    def _diag(self, msg):
        return [{"vod_id": "diag", "vod_name": "站点暂时无法访问: " + str(msg)[:60],
                 "vod_pic": "", "vod_remarks": "稍后重试"}]

    def _cat_path(self, tid, pg):
        tid = str(tid or "all")
        if tid == "all":
            return "/shuku.html" if pg <= 1 else "/shuku.html?page=%d" % pg
        if tid.startswith("cat_"):
            return "/shuku/%s.html" % tid if pg <= 1 else "/shuku/%s_%d.html" % (tid, pg)
        if tid == "finished":
            return "/topfull_%d.html" % pg
        if tid in RANKS:
            return "/rank/%s_%02d.html" % (tid, pg)
        return "/shuku.html"

    def homeContent(self, filter=False):
        classes = [{"type_id": cid, "type_name": name} for cid, name in CATS]
        result = {"class": classes, "filters": {}}
        try:
            page = self._fetch("/")
            cards, seen = [], set()
            for bid, pic, name in re.findall(
                    r'class="carousel-item" href="/novel/(\d+)/"[^>]*>.*?<img[^>]+src="([^"]+)"[^>]*>.*?<div class="carousel-title">(.*?)</div>',
                    page, re.S):
                if bid in seen:
                    continue
                seen.add(bid)
                cards.append({"vod_id": bid, "vod_name": _clean(name),
                              "vod_pic": self._abs(pic), "vod_remarks": ""})
            result["list"] = cards[:24]
        except Exception:
            result["list"] = []
        return result

    def homeVideoContent(self):
        try:
            page = self._fetch("/rank/recent_update_01.html")
            return {"list": self._cards(page)[:24]}
        except Exception as e:
            return {"list": self._diag(e)}

    def categoryContent(self, tid, pg=1, filter=False, extend=None):
        try:
            pg = int(pg or 1)
        except Exception:
            pg = 1
        try:
            page = self._fetch(self._cat_path(tid, pg))
            cards = self._cards(page)
            pagecount = self._pagecount(page, pg)
            if not cards:
                return {"list": self._diag("empty"), "page": pg, "pagecount": pg,
                        "limit": 15, "total": 0}
            return {"list": cards, "page": pg, "pagecount": max(pagecount, pg),
                    "limit": len(cards), "total": len(cards) * max(pagecount, pg)}
        except Exception as e:
            return {"list": self._diag(e), "page": pg, "pagecount": pg, "limit": 15, "total": 0}

    def detailContent(self, ids):
        try:
            bid = str(ids[0] if isinstance(ids, (list, tuple)) else ids)
            page = self._fetch("/novel/%s/" % bid)
            name_m = re.search(r'class="book-title"[^>]*>(.*?)</', page, re.S)
            name = _clean(name_m.group(1)) if name_m else bid
            pic_m = re.search(r'class="cover-img">.*?<img[^>]+src="([^"]+)"', page, re.S) or \
                re.search(r'property="og:image"\s+content="([^"]+)"', page)
            author_m = re.search(r'book-meta.*?href="/author/[^"]*"[^>]*>(.*?)</a>', page, re.S)
            cat_m = re.search(r'book-meta.*?href="/shuku/cat_\d+\.html"[^>]*>(.*?)</a>', page, re.S)
            status_m = re.search(r'class="status-badge[^"]*"[^>]*>(.*?)</', page, re.S)
            intro_m = re.search(r'id="introText"[^>]*>(.*?)</div>', page, re.S)
            eps, seen = [], set()
            volume = ""
            modal = page
            start = page.find('id="chapterModal"')
            if start >= 0:
                modal = page[start:]
            for li in re.findall(r"<li[^>]*>(.*?)</li>", modal, re.S):
                vol_m = re.search(r'volume-title-text"><span>(.*?)</span>', li, re.S)
                if vol_m:
                    volume = _clean(vol_m.group(1)).replace("分卷：", "").replace("分卷:", "").strip()
                    continue
                ch_m = re.search(r'href="/novel/%s/(\d+)\.html"[^>]*>.*?<span class="chapter-title">(.*?)</span>' % bid, li, re.S)
                if not ch_m:
                    continue
                cid, cname = ch_m.group(1), _safe_name(ch_m.group(2))
                if cid in seen or not cname:
                    continue
                seen.add(cid)
                label = ("%s %s" % (volume, cname)).strip() if volume and volume not in cname else cname
                eps.append("%s$%s|%s" % (_safe_name(label), bid, cid))
            if not eps:
                eps = ["暂无公开章节$%s|0" % bid]
            vod = {
                "vod_id": bid,
                "vod_name": name,
                "vod_pic": self._abs(pic_m.group(1)) if pic_m else "",
                "vod_actor": _clean(author_m.group(1)) if author_m else "",
                "vod_class": _clean(cat_m.group(1)) if cat_m else "",
                "vod_remarks": _clean(status_m.group(1)) if status_m else "",
                "vod_content": _clean(intro_m.group(1)) if intro_m else "",
                "vod_tag": "text",
                "vod_player": "书",
                "vod_play_from": "哔哩文库",
                "vod_play_url": "#".join(eps),
            }
            return {"list": [vod]}
        except Exception as e:
            return {"list": [{"vod_id": str(ids), "vod_name": "详情加载失败: " + str(e)[:60],
                              "vod_pic": "", "vod_tag": "text", "vod_player": "书",
                              "vod_play_from": "哔哩文库", "vod_play_url": "重试$diag|0"}]}

    def searchContent(self, key, quick=False, pg=1):
        try:
            pg = int(pg or 1)
        except Exception:
            pg = 1
        try:
            path = "/search.html?keyword=" + urllib.parse.quote(str(key))
            if pg > 1:
                path += "&page=%d" % pg
            page = self._fetch(path)
            cards = self._cards(page)
            pagecount = self._pagecount(page, pg)
            if not cards:
                return {"list": [], "page": pg, "pagecount": pg, "limit": 15, "total": 0}
            return {"list": cards, "page": pg, "pagecount": max(pagecount, pg),
                    "limit": len(cards), "total": len(cards)}
        except Exception as e:
            return {"list": self._diag(e), "page": pg, "pagecount": pg, "limit": 15, "total": 0}

    def playerContent(self, flag, id, vipFlags=None):
        raw = str(id or "")
        if raw.startswith("novel://") or raw.startswith("pics://"):
            return {"parse": 0, "url": raw, "header": {"User-Agent": UA}}
        try:
            bid, _, cid = raw.partition("|")
            if not bid.isdigit() or not cid.isdigit() or cid == "0":
                raise RuntimeError("bad chapter id")
            page = self._fetch("/novel/%s/%s.html" % (bid, cid))
            title_m = re.search(r"<title>([^<]+)</title>", page)
            title = _clean(title_m.group(1)).split("-")[0].strip() if title_m else "正文"
            body = page
            start = page.find('id="TextContent"')
            if start >= 0:
                body = page[start:]
                end = body.find('id="TextContent"')
                tail = re.search(r'class="(?:chapter|read)-?(?:nav|footer|bottom)', body)
                if tail:
                    body = body[:tail.start()]
            pictures = []
            for src in re.findall(r'<img[^>]+(?:data-src|src)="([^"]+)"', body):
                url = self._abs(src)
                if url and "cover-placeholder" not in url and url not in pictures:
                    pictures.append(url)
            paragraphs = []
            for chunk in re.findall(r"<p[^>]*>(.*?)</p>", body, re.S):
                text = _clean(chunk)
                if text and not re.match(r"^加载中[.。…]*$", text):
                    paragraphs.append(text)
            if not paragraphs:
                text = _clean(re.sub(r"<script.*?</script>", " ", body, flags=re.S))
                if len(text) > 200:
                    paragraphs = [text]
            if paragraphs:
                content = "\n\n".join(paragraphs).replace("#", "＃").replace("$", "＄")
                payload = json.dumps({"title": title.replace("#", "＃").replace("$", "＄"),
                                      "content": content}, ensure_ascii=False)
                return {"parse": 0, "url": "novel://" + payload,
                        "header": {"User-Agent": UA, "Referer": self.host + "/"}}
            if pictures:
                return {"parse": 0, "url": "pics://" + "&&".join(pictures),
                        "header": {"User-Agent": UA, "Referer": self.host + "/"}}
            raise RuntimeError("empty chapter")
        except Exception as e:
            msg = str(e)
            if "Access denied" in msg or "403" in msg:
                msg = "源站章节按地区限制，当前网络无法读取正文，请换网络后重试"
            payload = json.dumps({"title": "正文暂时无法读取", "content": msg[:200]},
                                 ensure_ascii=False)
            return {"parse": 0, "url": "novel://" + payload,
                    "header": {"User-Agent": UA}}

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
                return [200, r.headers.get("Content-Type", "application/octet-stream"), r.read()]
        except Exception:
            return [502, "text/plain", "proxy error"]

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4|flv|mkv|ts)(\?|$)", str(url), re.I))

    def manualVideoCheck(self):
        return False

    def action(self, action):
        return {}
