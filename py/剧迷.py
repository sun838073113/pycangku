# -*- coding: utf-8 -*-
# @name 剧迷
# @version 1.0.0
# OK影视 / OmniBox Python 爬虫源：Gimy 剧迷 https://www.gi-my.com/
# （站自称高清蓝光追剧，未核实授权情况）
#
# 站点实测（2026-12-21）：
# - MacCMS，km110 模板；无机器人验证，curl 裸请求即 200。
#   分类：电影 1、电视剧 2、综艺 3、动漫 4、短剧 5，无成人分类。
# - 列表 /vodtype/{tid}.html，分页 /vodtype/{tid}-{page}.html，
#   每页 48 条；卡片链接 /voddetail/{id}.html，海报 img 的
#   data-original（绝对地址，p.bfp261211.com 等），标题 alt 与
#   text-base 粗体行，备注行是主演，左上角年份角标。
#   实抓电影第 1/2 页各 48 条，首条不同。
# - 筛选 /vodshow/{tid}-{area}-{by}-{class}----{letter}--{page}---{year}.html
#   共 12 段：area 地区、by 排序（time/hits/score）、class 类型、
#   letter 首字母、page 页码（第 9 段）、year 年份（末段）；
#   页码段位置逐段实测确认（填 2 时首条与 /vodtype/1-2.html 一致）。
# - 搜索 /vodsearch/{关键词}----------{page}---.html，横向卡片
#   10 条/页，标题链接 + 海报 data-original + 评分/年份/地区行；
#   相关性松（搜“狂飙”首条是《疾风狂飙》），按标题含关键词优先排序。
# - 详情 /voddetail/{id}.html：h1 标题，状态（已完结等）、
#   年份/地区/类型标签行，简介 span；线路 tab 带 data-sid，
#   选集 a.episode-link 链接 /vodplay/{id}-{sid}-{nid}.html，
#   集名在链接文本。实抓多线路片：剧迷云（sid 1）+ 量子云（sid 2）。
# - 播放：player_aaaa encrypt 0，url 是明文 m3u8，但该地址从云机
#   请求 404（分片 CDN 同样 404，疑似拦机房 IP）；站内实际走自家
#   解析：/jiexi/?url={m3u8} 页面 config 里有 vkey，真实播放地址
#   https://qu.ke-mi.vip:2087/m3u8/{vkey}.m3u8（两部片实测：
#   api.php 返回 AES-CBC 加密地址，key ARTPLAYER2023217 /
#   iv Artplayerapiban1 解密后正是这个 pattern；该 m3u8 播放列表
#   云机实抓 200，分片仍 404）。play() 取 vkey 拼地址 parse=0，
#   取不到再嗅探，最后兜底 jiexi 页 parse=1。分片能否播以真机为准。
# - 播放未在真机验证。

import base64
import html as _html
import re
import urllib.parse

from spider_runner import OmniBox, run

BASE = "https://www.gi-my.com"
MOBILE_UA = (
    "Mozilla/5.0 (Linux; Android 16) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0 Mobile Safari/537.36"
)
CLASSES = [
    ("1", "电影"),
    ("2", "电视剧"),
    ("3", "综艺"),
    ("4", "动漫"),
    ("5", "短剧"),
]
CLASS_NAMES = dict(CLASSES)

_FILTER_DEFS = [
    {"key": "class", "name": "类型", "value": [
        {"n": "全部", "v": ""}, {"n": "剧情", "v": "剧情"},
        {"n": "动作", "v": "动作"}, {"n": "喜剧", "v": "喜剧"},
        {"n": "爱情", "v": "爱情"}, {"n": "战争", "v": "战争"},
        {"n": "科幻", "v": "科幻"}, {"n": "奇幻", "v": "奇幻"},
        {"n": "恐怖", "v": "恐怖"}]},
    {"key": "area", "name": "地区", "value": [
        {"n": "全部", "v": ""}, {"n": "大陆", "v": "大陆"},
        {"n": "香港", "v": "香港"}, {"n": "台湾", "v": "台湾"},
        {"n": "日本", "v": "日本"}, {"n": "韩国", "v": "韩国"},
        {"n": "美国", "v": "美国"}, {"n": "泰国", "v": "泰国"}]},
    {"key": "year", "name": "年份", "value": [
        {"n": "全部", "v": ""}] + [
        {"n": str(y), "v": str(y)} for y in range(2026, 2017, -1)]},
    {"key": "by", "name": "排序", "value": [
        {"n": "最新", "v": "time"}, {"n": "热门", "v": "hits"},
        {"n": "评分", "v": "score"}]},
]


async def _request(url):
    """调 OmniBox.request，返回 body 文本，出错返回空串。"""
    try:
        resp = await OmniBox.request(url, {"method": "GET", "headers": {
            "User-Agent": MOBILE_UA, "Referer": BASE + "/"}})
        if isinstance(resp, dict):
            return resp.get("body") or ""
        return str(resp or "")
    except Exception as e:
        await OmniBox.log("warn", "剧迷请求失败 %s: %s" % (url, e))
        return ""


def _strip_tags(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = _html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def _abs_url(u):
    if not u:
        return ""
    u = _html.unescape(u).strip()
    if u.startswith("http"):
        return u
    if u.startswith("//"):
        return "https:" + u
    if u.startswith("/"):
        return BASE + u
    return BASE + "/" + u


def _parse_cards(page_html, type_id=""):
    """解析列表卡片（/voddetail 链接 + data-original 海报），去重。"""
    items, seen = [], set()
    for m in re.finditer(
            r'href="/voddetail/(\d+)\.html"[^>]*>([\s\S]*?)</a>',
            page_html or ""):
        vid, block = m.group(1), m.group(2)
        if vid in seen:
            continue
        pm = re.search(r'data-original="([^"]+)"', block)
        if not pm:
            continue
        seen.add(vid)
        title = ""
        tm = re.search(
            r'<p class="text-base font-bold[^"]*">([^<]+)</p>', block)
        if tm:
            title = _html.unescape(tm.group(1)).strip()
        if not title:
            am = re.search(r'alt="([^"]*)"', block)
            title = _html.unescape(am.group(1)).strip() if am else ""
        remarks = ""
        rm = re.search(
            r'<p class="text-sm text-white/60[^"]*">([^<]*)</p>', block)
        if rm:
            remarks = _html.unescape(rm.group(1)).strip()
        year = ""
        ym = re.search(
            r'absolute top-2 left-2">\s*<span[^>]*>(\d{4})<', block)
        if ym:
            year = ym.group(1)
        items.append({
            "vod_id": vid,
            "vod_name": title or "影片",
            "vod_pic": _abs_url(pm.group(1)),
            "vod_remarks": remarks,
            "vod_year": year,
            "type_id": type_id,
            "type_name": CLASS_NAMES.get(type_id, ""),
        })
    return items


def _parse_search(page_html, keyword=""):
    """解析搜索横向卡片；标题含关键词的排前面。"""
    items, seen = [], set()
    for block in (page_html or "").split('href="/voddetail/')[1:]:
        hm = re.match(r'(\d+)\.html"', block)
        if not hm:
            continue
        vid = hm.group(1)
        if vid in seen:
            continue
        # 标题链接是 text-base sm:text-lg font-bold 那条
        tm = re.search(
            r'href="/voddetail/%s\.html" class="text-base[^"]*">([^<]+)</a>'
            % vid, page_html)
        if not tm:
            continue
        seen.add(vid)
        title = _html.unescape(tm.group(1)).strip()
        # 海报在标题链接之前的 img 里（src 直给，alt 是片名）
        pic = ""
        seg = page_html[max(0, tm.start() - 2500):tm.start()]
        pics = re.findall(r'data-original="([^"]+)"', seg)
        if not pics:
            pics = [p for p in re.findall(r'<img src="([^"]+)"', seg)
                    if "load.svg" not in p]
        if pics:
            pic = _abs_url(pics[-1])
        meta = ""
        mm = re.search(
            r'flex flex-wrap items-center[^"]*">([\s\S]*?)</div>',
            page_html[tm.end():tm.end() + 1200])
        if mm:
            meta = _strip_tags(mm.group(1))
        items.append({
            "vod_id": vid,
            "vod_name": title or "影片",
            "vod_pic": pic,
            "vod_remarks": meta,
            "type_id": "",
            "type_name": "",
        })
    if keyword:
        items.sort(key=lambda v: 0 if keyword in v["vod_name"] else 1)
    return items


def _list_url(cid, page, filters=None):
    f = filters or {}
    area = str(f.get("area") or "")
    by = str(f.get("by") or "")
    cls = str(f.get("class") or "")
    year = str(f.get("year") or "")
    if not (area or by or cls or year):
        if page > 1:
            return "%s/vodtype/%s-%d.html" % (BASE, cid, page)
        return "%s/vodtype/%s.html" % (BASE, cid)
    parts = [str(cid), area, by, cls, "", "", "", "",
             str(page), "", "", year]
    return "%s/vodshow/%s.html" % (
        BASE, "-".join(urllib.parse.quote(p) for p in parts))


async def home(params, context):
    """首页：分类 + 筛选 + 推荐列表（取电影第 1 页）。"""
    classes = [{"type_id": tid, "type_name": name}
               for tid, name in CLASSES]
    filters = {tid: _FILTER_DEFS for tid, _ in CLASSES}
    try:
        page_html = await _request(_list_url("1", 1))
        items = _parse_cards(page_html, "1")
        return {"class": classes, "filters": filters, "list": items}
    except Exception as e:
        await OmniBox.log("warn", "剧迷 home 异常: %s" % e)
        return {"class": classes, "filters": filters, "list": []}


async def category(params, context):
    """分类分页列表。params: categoryId, page；筛选在 context.extend。"""
    cid = str(params.get("categoryId") or "1")
    page = int(params.get("page") or 1)
    filters = {}
    if isinstance(context, dict) and isinstance(
            context.get("extend"), dict):
        filters = context["extend"]
    if isinstance(params.get("filters"), dict) and params["filters"]:
        filters = params["filters"]
    try:
        page_html = await _request(_list_url(cid, page, filters))
        items = _parse_cards(page_html, cid)
        pagecount = page + 1 if items else page
        return {"page": page, "pagecount": pagecount, "total": 0,
                "list": items}
    except Exception as e:
        await OmniBox.log("warn", "剧迷 category 异常: %s" % e)
        return {"page": page, "pagecount": 0, "total": 0, "list": []}


async def search(params, context):
    """搜索：/vodsearch/{关键词}----------{page}---.html。"""
    keyword = (params.get("keyword") or params.get("wd") or "").strip()
    page = int(params.get("page") or 1)
    if not keyword:
        return {"page": 1, "pagecount": 0, "total": 0, "list": []}
    try:
        url = "%s/vodsearch/%s----------%d---.html" % (
            BASE, urllib.parse.quote(keyword), page)
        page_html = await _request(url)
        items = _parse_search(page_html, keyword)
        pagecount = page + 1 if items else page
        return {"page": page, "pagecount": pagecount,
                "total": len(items), "list": items}
    except Exception as e:
        await OmniBox.log("warn", "剧迷 search 异常: %s" % e)
        return {"page": page, "pagecount": 0, "total": 0, "list": []}


def _label_value(page_html, label):
    m = re.search(
        r'>%s</p>\s*<p class="text-white text-sm">([^<]+)</p>' % label,
        page_html or "")
    return _html.unescape(m.group(1)).strip() if m else ""


async def detail(params, context):
    """详情：videoId 为影片 id。线路按 data-sid 分组。"""
    video_id = str(params.get("videoId") or "")
    if not video_id:
        return {"list": []}
    try:
        page_html = await _request(
            "%s/voddetail/%s.html" % (BASE, video_id)) or ""
        title = ""
        tm = re.search(r"<h1[^>]*>([^<]+)</h1>", page_html)
        if tm:
            title = _html.unescape(tm.group(1)).strip()
        if not title:
            tm = re.search(r"《([^》]+)》", page_html)
            title = tm.group(1).strip() if tm else ""
        pic = ""
        pm = re.search(r'data-original="([^"]+)"', page_html)
        if pm:
            pic = _abs_url(pm.group(1))
        year = _label_value(page_html, "年份")
        area = _label_value(page_html, "地区")
        cls = _label_value(page_html, "类型")
        if area == "暂无":
            area = ""
        intro = ""
        im = re.search(
            r'简介：</span>\s*<div[^>]*>\s*<span[^>]*>([\s\S]*?)</span>',
            page_html)
        if im:
            intro = _strip_tags(im.group(1))
            if intro.startswith("暂无简介"):
                intro = ""
        remarks = ""
        rm = re.search(
            r'<span class="[^"]*bg-primary[^"]*">([^<]{2,12})</span>',
            page_html)
        if rm and "播放" not in rm.group(1):
            remarks = _html.unescape(rm.group(1)).strip()
        source_names = {}
        for sm in re.finditer(
                r'data-sid="(\d+)"[^>]*>\s*<i[^>]*></i>([^<]+)<',
                page_html):
            source_names[sm.group(1)] = _html.unescape(
                sm.group(2)).strip()
        groups, order = {}, []
        for em in re.finditer(
                r'href="(/vodplay/(\d+)-(\d+)-(\d+)\.html)"'
                r'[^>]*class="episode-link[^"]*">\s*([^<]*?)\s*</a>',
                page_html):
            href, sid, nid = em.group(1), em.group(3), int(em.group(4))
            name = _html.unescape(em.group(5) or "").strip()
            if sid not in groups:
                groups[sid] = []
                order.append(sid)
            full = BASE + href
            if all(e["playId"] != full for e in groups[sid]):
                groups[sid].append({
                    "nid": nid,
                    "name": name or "第%d集" % nid,
                    "playId": full,
                })
        sources = []
        for sid in order:
            eps = sorted(groups[sid], key=lambda e: e["nid"])
            sources.append({
                "name": "%s（%d集）" % (
                    source_names.get(sid, "线路" + sid), len(eps)),
                "episodes": [{"name": e["name"], "playId": e["playId"]}
                             for e in eps],
            })
        return {"list": [{
            "vod_id": video_id,
            "vod_name": title or "影片",
            "vod_pic": pic,
            "vod_year": year,
            "vod_area": area,
            "vod_content": intro,
            "vod_remarks": remarks or cls,
            "vod_play_sources": sources,
        }]}
    except Exception as e:
        await OmniBox.log("warn", "剧迷 detail 异常: %s" % e)
        return {"list": []}


def _decode_player_url(raw):
    """解 player_aaaa.url（encrypt 1/2 时）：base64 -> %uXXXX -> percent。"""
    try:
        dec = base64.b64decode(raw).decode("utf-8", "ignore")
    except Exception:
        return ""
    dec = re.sub(r"%u([0-9a-fA-F]{4})",
                 lambda m: chr(int(m.group(1), 16)), dec)
    try:
        dec = urllib.parse.unquote(dec)
    except Exception:
        pass
    return dec


def _extract_play(page_html):
    """从播放页提取直链，返回 (url, parse) 或 (None, None)。"""
    page_html = page_html or ""
    segm = re.search(r"player_aaaa=\{([\s\S]*?)\}\s*</script>", page_html)
    seg = segm.group(1) if segm else ""
    if seg:
        em = re.search(r'"encrypt"\s*:\s*(\d+)', seg)
        um = re.search(r'"url"\s*:\s*"([^"]+)"', seg)
        if um and um.group(1):
            u = um.group(1).replace("\\/", "/")
            if em and em.group(1) in ("1", "2"):
                dec = _decode_player_url(u)
                if dec.startswith("http"):
                    return dec, 0
                mm = re.search(
                    r"https?://[^\s\"'<>]+\.(?:m3u8|mp4)", dec)
                if mm:
                    return mm.group(0), 0
            elif u.startswith("http"):
                return u, 0
    all_urls = re.findall(
        r"https?://[^\s\"'<>]+\.(?:m3u8|mp4)(?:[?#][^\s\"'<>]*)?",
        page_html)
    if all_urls:
        return all_urls[0], 0
    vm = re.search(r'<video[^>]+src="([^"]+)"', page_html)
    if vm and vm.group(1):
        return _abs_url(vm.group(1)), 0
    f = re.search(r'<iframe[^>]+src="([^"]+)"', page_html)
    if f and f.group(1):
        return _abs_url(f.group(1)), 1
    return None, None


async def play(params, context):
    """播放：playId 为播放页地址。
    player_aaaa 原始 m3u8 -> /jiexi/?url= 页面取 vkey 拼真实地址
    https://qu.ke-mi.vip:2087/m3u8/{vkey}.m3u8 parse=0；
    取不到 vkey 再嗅探，最后兜底 jiexi 页 parse=1。"""
    play_id = params.get("playId") or ""
    flag = params.get("flag") or "play"
    if not play_id:
        raise ValueError("playId 不能为空")
    play_url = play_id if play_id.startswith("http") else BASE + play_id
    header = {"User-Agent": MOBILE_UA, "Referer": BASE + "/"}
    jiexi_url = ""
    try:
        page_html = await _request(play_url)
        raw_url, _ = _extract_play(page_html)
        if raw_url and raw_url.startswith("http"):
            jiexi_url = "%s/jiexi/?url=%s" % (BASE, raw_url)
            jiexi_html = await _request(jiexi_url) or ""
            vm = re.search(r'"vkey"\s*:\s*"([a-f0-9]+)"', jiexi_html)
            tm = re.search(r'"time"\s*:\s*"(\d+)"', jiexi_html)
            km = re.search(r'"key"\s*:\s*"([a-f0-9]+)"', jiexi_html)
            if vm and tm and km:
                # 必须先调 api.php 激活，vkey 播放列表才生成
                # （只拼地址不调接口实测 404；调过之后 200）
                try:
                    await OmniBox.request(
                        BASE + "/jiexi/api.php",
                        {"method": "POST",
                         "headers": {
                             "User-Agent": MOBILE_UA,
                             "Referer": jiexi_url,
                             "Content-Type":
                                 "application/x-www-form-urlencoded",
                             "X-Requested-With": "XMLHttpRequest"},
                         "body": urllib.parse.urlencode({
                             "url": raw_url,
                             "time": tm.group(1),
                             "key": km.group(1)})})
                except Exception as e:
                    await OmniBox.log(
                        "info", "剧迷 jiexi api 激活失败: %s" % e)
                real = "https://qu.ke-mi.vip:2087/m3u8/%s.m3u8" % vm.group(1)
                return {"urls": [{"name": "播放", "url": real}],
                        "flag": flag, "header": header, "parse": 0}
    except Exception as e:
        await OmniBox.log("info", "剧迷播放页解析失败: %s" % e)
    try:
        sniffed = await OmniBox.sniffVideo(play_url, header)
        url = ""
        if isinstance(sniffed, dict):
            url = sniffed.get("url") or ""
        elif isinstance(sniffed, str):
            url = sniffed
        if url.startswith("http"):
            return {"urls": [{"name": "播放", "url": url}],
                    "flag": flag, "header": header, "parse": 0}
    except Exception as e:
        await OmniBox.log("info", "剧迷 sniffVideo 未命中: %s" % e)
    return {"urls": [{"name": "播放", "url": jiexi_url or play_url}],
            "flag": flag, "header": header, "parse": 1}


if __name__ == "__main__":
    run({
        "home": home,
        "category": category,
        "detail": detail,
        "search": search,
        "play": play,
    })
