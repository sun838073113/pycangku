# -*- coding: utf-8 -*-
"""
69色 TVBox 插件
站点：https://ljzxspytsf.buzz
页面是普通 HTML（不像上一个站加密），列表 /type/<id>/<页码>.html，
详情 /info/<id>.html，播放地址在 /play/<id>.html 里。
站点有频率限制，访问太快会 429，插件内置退避重试。
"""
import sys
import re
import json
import time
import urllib.parse
import urllib.request

sys.path.append('..')
try:
    from base.spider import Spider as BaseSpider
except Exception:
    try:
        from spider import Spider as BaseSpider
    except Exception:
        class BaseSpider(object):
            def getDc(self):
                return {}

SITE = "https://ljzxspytsf.buzz"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

# 站点分类（id, 名称）——启动时会尝试从首页导航动态刷新，抓不到就用这份兜底
CATS = [
    ("585", "换脸明星"), ("586", "传媒剧情"), ("587", "动漫激情"), ("588", "AI剧情"),
    ("591", "原创乱伦"), ("592", "鬼父操女"), ("593", "中文字幕"), ("594", "制服诱惑"),
    ("595", "嫂子诱惑"), ("596", "姐夫小姨子"), ("597", "兄弟姐妹"), ("598", "风韵岳母"),
    ("602", "吃瓜黑料"), ("603", "酒店探花"), ("604", "儿媳献穴"), ("605", "SM调教"),
    ("606", "AI换脸"), ("607", "国产主播"), ("608", "AV解说"), ("609", "家族淫趴"),
    ("610", "淫母兽儿"), ("611", "欧美劲爆"), ("612", "SM重味"), ("613", "伦理影片"),
    ("614", "日韩无码"), ("615", "强奸乱伦"), ("616", "野战车震"), ("617", "熟女少妇"),
    ("618", "反差母狗"), ("619", "人妻巨乳"), ("621", "自拍偷拍"), ("622", "教师学生"),
    ("623", "3D动漫"), ("624", "日韩精品"), ("625", "撸管必看"), ("626", "短视频"),
    ("627", "国产传媒"), ("628", "直播裸聊"), ("629", "成人动漫"), ("630", "AI黄剧"),
    ("631", "精品推荐"), ("632", "国产精品"), ("633", "主播秀色"), ("634", "日本有码"),
    ("635", "日本无码"), ("637", "童颜巨乳"), ("638", "性感人妻"), ("640", "欧美情色"),
    ("641", "三级伦理"), ("642", "卡通动漫"), ("643", "丝袜OL"), ("645", "日本片商"),
    ("646", "剧情介绍"), ("647", "网曝系列"), ("648", "麻豆传媒"), ("649", "明星换脸"),
    ("650", "国产乱伦"), ("651", "国产丝袜"), ("652", "国产SM"), ("653", "国产人妻"),
    ("654", "探花嫖娼"), ("655", "同性恋"),
]

TAGS = ["白虎无码", "黑料网曝", "中文高清", "迷晕小嫂", "最新免费AV", "激情动漫",
        "每天更新", "稚嫩萝莉", "国产AV", "黑料门事件", "张婉莹", "父女", "熟女",
        "乱伦", "国产", "俄罗斯少女", "外国鬼父", "小萝莉", "日本女父", "自拍",
        "韩国主播", "母子", "苏妲己", "人与兽", "父女乱伦", "美女", "萌白酱"]


class Spider(BaseSpider):

    def __init__(self):
        try:
            super(Spider, self).__init__()
        except Exception:
            pass
        self.site = SITE

    def getName(self):
        return "69色"

    def init(self, extend=""):
        ext = {}
        try:
            if isinstance(extend, dict):
                ext = extend
            elif isinstance(extend, str) and extend.strip():
                ext = json.loads(extend)
        except Exception:
            ext = {}
        base = (ext.get('base') or '').strip().rstrip('/')
        self.site = base if base.startswith('http') else SITE
        return self

    # ---------- 请求（带 429 退避） ----------
    def _html(self, path):
        url = path if path.startswith('http') else self.site + path
        for i in range(4):
            try:
                req = urllib.request.Request(url)
                req.add_header('User-Agent', UA)
                req.add_header('Referer', self.site + '/')
                req.add_header('Accept', 'text/html,application/xhtml+xml')
                with urllib.request.urlopen(req, timeout=25) as r:
                    return r.read().decode('utf-8', 'ignore')
            except Exception:
                time.sleep(0.8 * (i + 1))
        return ''

    def _raw(self, url):
        for i in range(4):
            try:
                req = urllib.request.Request(url)
                req.add_header('User-Agent', UA)
                req.add_header('Referer', self.site + '/')
                with urllib.request.urlopen(req, timeout=25) as r:
                    return r.read()
            except Exception:
                time.sleep(0.8 * (i + 1))
        return b''

    @staticmethod
    def _clean(t):
        t = re.sub(r'<[^>]+>', '', t or '')
        t = t.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&quot;', '"')
        return re.sub(r'\s+', ' ', t).strip()

    # ---------- 列表解析 ----------
    def _parse_list(self, html):
        vods = []
        seen = set()
        for m in re.finditer(
                r'<a\s+href="/info/(\d+)\.html"[^>]*title="([^"]*)"[^>]*>\s*'
                r'<img[^>]+src="([^"]+)"', html):
            vid, title, pic = m.group(1), self._clean(m.group(2)), m.group(3)
            if vid in seen:
                continue
            seen.add(vid)
            vods.append({
                "vod_id": vid,
                "vod_name": title,
                "vod_pic": pic,
                "vod_remarks": '',
            })
        if vods:
            return vods
        # 兜底解析
        for m in re.finditer(r'<a\s+href="/info/(\d+)\.html"[^>]*title="([^"]*)"', html):
            vid, title = m.group(1), self._clean(m.group(2))
            if vid in seen:
                continue
            seen.add(vid)
            vods.append({"vod_id": vid, "vod_name": title, "vod_pic": '', "vod_remarks": ''})
        return vods

    @staticmethod
    def _last_page(html):
        m = re.search(r'/type/\d+/(\d+)\.html"[^>]*>\s*Last', html)
        if not m:
            m = re.search(r'/lookup/[^"]*?/L/(\d+)\.html"[^>]*>\s*Last', html)
        if m:
            try:
                return int(m.group(1))
            except Exception:
                pass
        nums = re.findall(r'>\s*(\d{1,5})\s*</a>', html)
        if nums:
            return max(int(n) for n in nums)
        return 1

    # ---------- 播放列表处理 ----------
    def _resolve_m3u8(self, url):
        if not url:
            return url
        raw = self._raw(url)
        if not raw:
            return url
        txt = raw.decode('utf-8', 'ignore')
        if '#EXT-X-STREAM-INF' not in txt:
            return url
        lines = [l.strip() for l in txt.splitlines()]
        best, best_bw = None, -1
        for i, l in enumerate(lines):
            if l.startswith('#EXT-X-STREAM-INF'):
                mb = re.search(r'BANDWIDTH=(\d+)', l)
                bw = int(mb.group(1)) if mb else 0
                j = i + 1
                while j < len(lines) and (not lines[j] or lines[j].startswith('#')):
                    j += 1
                if j < len(lines) and bw >= best_bw:
                    best_bw, best = bw, lines[j]
        if not best:
            return url
        if best.startswith('http'):
            return best
        if best.startswith('/'):
            m = re.match(r'(https?://[^/]+)', url)
            return (m.group(1) if m else self.site) + best
        return url.rsplit('/', 1)[0] + '/' + best

    # ---------- TVBox 接口 ----------
    def homeContent(self, filter):
        cats = [{"type_id": "home", "type_name": "🔥 首页最新"}]
        seen = set()
        # 先用固定表，名称去重
        for cid, name in CATS:
            if name in seen:
                continue
            seen.add(name)
            cats.append({"type_id": cid, "type_name": name})
        for t in TAGS:
            cats.append({"type_id": "kw_" + t, "type_name": "🏷 " + t})
        return {"class": cats}

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg) if str(pg).isdigit() else 1
        if tid == "home":
            html = self._html("/type/585.html" if pg == 1 else "/type/585/%d.html" % pg)
        elif str(tid).startswith("kw_"):
            kw = urllib.parse.quote(str(tid)[3:])
            if pg <= 1:
                html = self._html("/lookup/%s.html" % kw)
            else:
                html = self._html("/lookup/%s/L/%d.html" % (kw, pg))
        else:
            if pg <= 1:
                html = self._html("/type/%s.html" % tid)
            else:
                html = self._html("/type/%s/%d.html" % (tid, pg))
        vods = self._parse_list(html)
        pagecount = self._last_page(html)
        if str(tid).startswith("kw_"):
            pagecount = pagecount if pagecount > 1 else (999 if vods else pg)
        return {
            "list": vods,
            "page": pg,
            "pagecount": pagecount,
            "limit": len(vods),
            "total": 999999,
        }

    def detailContent(self, ids):
        vid = str(ids[0]).split('|')[0]
        html = self._html("/info/%s.html" % vid)
        title = ''
        mt = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.S)
        if mt:
            title = self._clean(mt.group(1)).replace('详情', '').strip()
        if not title:
            mt = re.search(r'<title>(.*?)</title>', html, re.S)
            title = self._clean(mt.group(1)).replace('-69色', '').replace('详情页', '').strip() if mt else ('影片' + vid)

        pic = ''
        mp = re.search(r'<img[^>]+src="(https?://[^"]+\.(?:jpg|jpeg|png|webp))"', html)
        if mp:
            pic = mp.group(1)

        text = self._clean(html)
        year = ''
        my = re.search(r'更新时间[:：]\s*(\d{4})', text)
        if my:
            year = my.group(1)
        score = ''
        ms = re.search(r'评分[:：]\s*([\d\.]+)', text)
        if ms:
            score = '评分 ' + ms.group(1)

        # 播放地址
        url = ''
        play = self._html("/play/%s.html" % vid)
        if play:
            mu = re.search(r'"contentUrl"\s*:\s*"([^"]+\.m3u8[^"]*)"', play)
            if mu:
                url = mu.group(1).replace('\\/', '/')
            if not url:
                mu = re.search(r'(https?://[^\s"\'<>\\]+\.m3u8[^\s"\'<>\\]*)', play)
                if mu:
                    url = mu.group(1)
        if not url:
            return {"list": []}
        url = self._resolve_m3u8(url)

        vod = {
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": pic,
            "type_name": '',
            "vod_year": year,
            "vod_area": '',
            "vod_remarks": score or 'HD',
            "vod_actor": '',
            "vod_director": '',
            "vod_content": title,
            "vod_play_from": '69色',
            "vod_play_url": '正片$%s' % url,
        }
        return {"list": [vod]}

    def playerContent(self, flag, id, vipFlags):
        url = id
        if not url.startswith('http'):
            # id 是影片 id 或站内 play 路径
            if url.startswith('/'):
                html = self._html(url)
            else:
                html = self._html("/play/%s.html" % url.split('|')[0])
            url = ''
            mu = re.search(r'"contentUrl"\s*:\s*"([^"]+\.m3u8[^"]*)"', html)
            if mu:
                url = mu.group(1).replace('\\/', '/')
            if not url:
                mu = re.search(r'(https?://[^\s"\'<>\\]+\.m3u8[^\s"\'<>\\]*)', html)
                if mu:
                    url = mu.group(1)
        url = self._resolve_m3u8(url)
        return {
            "parse": 0,
            "playUrl": '',
            "url": url,
            "header": {"User-Agent": UA},
        }

    def searchContent(self, key, quick, pg="1"):
        pg = int(pg) if str(pg).isdigit() else 1
        kw = urllib.parse.quote(key)
        if pg <= 1:
            html = self._html("/lookup/%s.html" % kw)
        else:
            html = self._html("/lookup/%s/L/%d.html" % (kw, pg))
        vods = self._parse_list(html)
        pagecount = self._last_page(html)
        if pagecount <= 1:
            pagecount = 999 if vods else pg
        return {"list": vods, "page": pg, "pagecount": pagecount, "limit": len(vods)}

    def isVideoFormat(self, url):
        return any(x in (url or '') for x in ('.m3u8', '.mp4', '.ts'))

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return None

    def destroy(self):
        return 'ok'


if __name__ == '__main__':
    sp = Spider().init("")
    home = sp.homeContent(False)
    print("分类数:", len(home['class']))
    r = sp.categoryContent("591", 1, False, {})
    print("原创乱伦首页条数:", len(r['list']), "总页:", r['pagecount'])
    print("示例:", r['list'][0] if r['list'] else None)
    r2 = sp.categoryContent("591", 2, False, {})
    print("第2页条数:", len(r2['list']))
    r3 = sp.categoryContent("kw_学生", 1, False, {})
    print("标签-学生:", len(r3['list']), "总页:", r3['pagecount'])
    r4 = sp.searchContent("巨乳", False, "1")
    r5 = sp.searchContent("巨乳", False, "2")
    print("搜索-巨乳 p1:", len(r4['list']), "p2:", len(r5['list']), "总页:", r4['pagecount'])
    if r['list']:
        vid = r['list'][0]['vod_id']
        d = sp.detailContent([vid])
        v = d['list'][0]
        print("详情:", v['vod_name'], "|", v['vod_remarks'], "|", v['vod_pic'][:80])
        print("播放地址:", v['vod_play_url'][:130])
