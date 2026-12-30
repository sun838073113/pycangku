import json
import re
import urllib.parse
import urllib.request

try:
    from base.spider import BaseSpider
except Exception:
    try:
        from base import BaseSpider
    except Exception:
        class BaseSpider:
            pass

BASE = "https://3ng23h0f.niumochishi06.sbs"

CATEGORIES = [
    ("1", "国产"),
    ("6", "自拍"),
    ("8", "强奸"),
    ("9", "传媒"),
    ("12", "偷拍"),
    ("2", "网红"),
    ("3", "萝莉"),
    ("14", "吃瓜"),
    ("16", "人兽"),
    ("5", "探花"),
    ("4", "大秀"),
    ("17", "人妖"),
    ("20", "喷水"),
    ("22", "性虐"),
    ("24", "无码"),
    ("26", "欧美"),
    ("27", "动漫"),
    ("41", "Cosplay"),
    ("18", "OnlyFans"),
    ("10", "反差婊"),
    ("15", "大学生"),
    ("11", "网爆门"),
    ("13", "福利姬"),
    ("38", "瑜伽裤"),
    ("40", "多人群P"),
    ("23", "AI换脸"),
    ("28", "三级片"),
    ("29", "AV解说"),
    ("25", "中文字幕"),
    ("39", "兽耳系列"),
    ("37", "学生下海"),
    ("36", "淫荡儿媳"),
    ("35", "夫妻交换"),
    ("34", "野外车震"),
    ("33", "猛干嫂子"),
    ("32", "狂操小姨"),
    ("31", "禁忌母子"),
    ("30", "兄弟姐妹"),
    ("7", "家族乱伦"),
    ("50", "魔改AI短剧"),
]

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

_GATE_TOKEN = ""


def _raw(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": BASE + "/"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read().decode("utf-8", "ignore")
    except Exception:
        return ""


def _gate_token():
    global _GATE_TOKEN
    if _GATE_TOKEN:
        return _GATE_TOKEN
    page = _raw(BASE + "/")
    m = re.search(r"var token='([^']+)'", page)
    if m:
        _GATE_TOKEN = m.group(1)
    return _GATE_TOKEN


def _fetch(url):
    token = _gate_token()
    headers = {"User-Agent": UA, "Referer": BASE + "/"}
    if token:
        headers["Cookie"] = "xk_gate=" + token
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read().decode("utf-8", "ignore")
    except Exception:
        return ""


def _clean(raw):
    text = re.sub(r"<[^>]+>", "", raw)
    text = text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
    return re.sub(r"\s+", " ", text).strip()


def _abs(url):
    if not url:
        return ""
    if url.startswith("http"):
        return url
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("/"):
        return BASE + url
    return BASE + "/" + url


def _parse_cards(page):
    items = []
    seen = set()
    for block in re.findall(r'<div class="card">(.*?)</div>\s*</div>', page, flags=re.S):
        m = re.search(r'<a class="pic" href="/play/(\d+)\.html" title="([^"]*)" style="background-image:url\(([^)]+)\)"', block)
        if not m:
            m = re.search(r'<a class="pic" href="/play/(\d+)\.html" title="([^"]*)"', block)
            if not m:
                continue
            pic = ""
        else:
            pic = m.group(3)
        vid = m.group(1)
        if vid in seen:
            continue
        seen.add(vid)
        title = _clean(m.group(2))
        remark = ""
        rm = re.search(r'<span class="sub-hits">([^<]+)</span>', block)
        if rm:
            remark = _clean(rm.group(1))
        if title:
            items.append({"vod_id": vid, "vod_name": title, "vod_pic": _abs(pic), "vod_remarks": remark})
    if not items:
        for vid, title in re.findall(r'<a class="title" href="/play/(\d+)\.html" title="([^"]*)"', page):
            if vid not in seen:
                seen.add(vid)
                items.append({"vod_id": vid, "vod_name": _clean(title), "vod_pic": "", "vod_remarks": ""})
    return items


def _to_int(value, default=1):
    try:
        return int(value)
    except Exception:
        return default


def _norm_id(value):
    if isinstance(value, (list, tuple)):
        return str(value[0]) if value else ""
    return str(value).split(",")[0].strip()


class Spider(BaseSpider):
    def getName(self):
        return "Wukong"

    def getDependence(self):
        return []

    def init(self, extend=None):
        pass

    def destroy(self):
        pass

    def _list_url(self, tid, pg):
        if pg <= 1:
            return BASE + "/vod/" + tid + ".html"
        return BASE + "/vod/" + tid + "-" + str(pg) + ".html"

    def homeContent(self, filter=None):
        classes = [{"type_id": tid, "type_name": name} for tid, name in CATEGORIES]
        return {"class": classes, "list": _parse_cards(_fetch(BASE + "/")), "filters": {}}

    def homeVideoContent(self):
        return self.homeContent(None)

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        pg = _to_int(pg, 1)
        return {"page": pg, "pagecount": 9999, "limit": 16, "total": 999999, "list": _parse_cards(_fetch(self._list_url(str(tid), pg)))}

    def detailContent(self, ids):
        vid = _norm_id(ids)
        page = _fetch(BASE + "/play/" + vid + ".html")
        title = ""
        m = re.search(r"<h1>([^<]+)</h1>", page)
        if m:
            title = _clean(m.group(1))
        if not title:
            m = re.search(r'<title>(.*?)</title>', page, flags=re.S)
            if m:
                title = _clean(m.group(1)).split("_")[0]
        meta = ""
        m = re.search(r'<p class="meta">类型：([^<]+)</p>', page)
        if m:
            meta = _clean(m.group(1))
        intro = ""
        m = re.search(r'<div class="article-content">(.*?)</div>', page, flags=re.S)
        if m:
            intro = _clean(m.group(1))
        eps = []
        for path, line in re.findall(r'<a class="line-play" href="(/v-p/\d+-\d+-\d+\.html)">([^<]+)</a>', page):
            eps.append(_clean(line) + "$" + path)
        if not eps:
            eps.append("在线播放$/v-p/" + vid + "-1-1.html")
        return {"list": [{"vod_id": vid, "vod_name": title or vid, "vod_pic": "", "vod_play_from": "在线播放", "vod_play_url": "#".join(eps), "vod_content": intro, "type_name": meta}]}

    def searchContent(self, key, quick=False, pg=1):
        pg = _to_int(pg, 1)
        q = urllib.parse.quote(str(key))
        if pg <= 1:
            page = _fetch(BASE + "/sou/" + q + "-.html")
        else:
            page = _fetch(BASE + "/sou/" + q + "-" + str(pg) + ".html")
        return {"list": _parse_cards(page)}

    def playerContent(self, flag, id, vipFlags=None):
        raw = str(id)
        if "$" in raw:
            raw = raw.rsplit("$", 1)[1]
        if raw.startswith("http") and ".m3u8" in raw:
            return {"parse": 0, "url": raw, "header": {}}
        if raw.startswith("/v-p/"):
            page = _fetch(BASE + raw)
        elif raw.startswith("http"):
            page = _fetch(raw)
        else:
            page = _fetch(BASE + "/v-p/" + raw + "-1-1.html")
        m = re.search(r'"url"\s*:\s*"([^"]+)"', page)
        if not m:
            return {"parse": 0, "url": "", "header": {}}
        url = m.group(1).replace("\\/", "/")
        return {"parse": 0, "url": url, "header": {}}

    def localProxy(self, param):
        return [200, "video/mp2t", None, ""]

    def isVideoFormat(self, url):
        return url.endswith(".m3u8") or url.endswith(".mp4")

    def manualVideoCheck(self, *args, **kwargs):
        return False

    def action(self, *args, **kwargs):
        return None
