# coding=utf-8
# 懂片帝AI（kandianying.ai）OK影视/TVBox Python 爬虫脚本【完整版】
# 接口（2026-12-28 手机端实测打通）：
#   签名头 x-ai-movie-signature = HMAC-SHA256(密钥,
#     "方法\n路径?查询\n毫秒时间戳\n32位随机数")，密钥在前端分包内；
#   先 POST /v1/users/anonymous 建匿名会话（带 cookie），再调数据接口。
#   首页 /v1/feed/home；分类/搜索 /v1/browse/catalog?kind=&page=&limit=&q=&genre=
#   详情 /v1/catalog/{id}；选集 /v1/catalog/{id}/episodes
#   播放 /v1/playback/resolve/{集token} -> line_options[].url（m3u8 直链）
# 域名可能变更：可在 OK影视 配置的 ext 里传新域名，或直接改下面的 HOST。
# 若站点换签名密钥，改下面的 SIGN_KEY（在 route-transport 分包里）。
import sys
import re
import ssl
import json
import hmac
import time
import uuid
import hashlib
import urllib.request
import urllib.error
import http.cookiejar
from urllib.parse import quote

sys.path.append('..')
from base.spider import Spider


class Spider(Spider):
    HOST = 'https://kandianying.ai'
    SIGN_KEY = '8b9a908a05eac640e1ee06f52acaa741bfe4ba9e004eeffdbeb635e532e06666'
    UA = ('Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 '
          '(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36')

    CLASSES = [
        ('movie', '电影'),
        ('series', '电视剧'),
        ('variety', '综艺'),
        ('anime', '动漫'),
        ('short_drama', '短剧'),
        ('documentary', '纪录片'),
    ]

    FILTER_DEFS = {
        'genre': ['剧情', '喜剧', '动作', '爱情', '科幻', '悬疑', '惊悚', '恐怖',
                  '犯罪', '战争', '古装', '家庭', '动画', '奇幻', '冒险', '武侠'],
        'area': ['中国大陆', '中国香港', '中国台湾', '美国', '韩国', '日本',
                 '泰国', '英国', '法国', '印度', '其他'],
        'year': [str(y) for y in range(2026, 2009, -1)],
        'language': ['国语', '英语', '粤语', '韩语', '日语', '泰语', '其他'],
        'sort': [('最新', 'updated_desc'), ('最热', 'hot'), ('高分', 'rating_desc')],
    }

    def __init__(self):
        self._jar = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=ssl._create_unverified_context()),
            urllib.request.HTTPCookieProcessor(self._jar))
        self._session_ready = False

    def getName(self):
        return '懂片帝AI'

    def init(self, extend=''):
        if extend and isinstance(extend, str) and extend.startswith('http'):
            self.HOST = extend.rstrip('/')

    def isVideoFormat(self, url):
        return bool(re.search(r'\.(m3u8|mp4|flv|mkv)(\?|$)', url or '', re.I))

    def manualVideoCheck(self):
        return False

    # ---------- 签名与会话 ----------
    def _sign(self, method, path):
        ts = str(int(time.time() * 1000))
        nonce = uuid.uuid4().hex
        msg = '%s\n%s\n%s\n%s' % (method, path, ts, nonce)
        sig = hmac.new(self.SIGN_KEY.encode(), msg.encode(),
                       hashlib.sha256).hexdigest()
        host = re.sub(r'^https?://', '', self.HOST).rstrip('/')
        return {'X-AI-Movie-Site-Host': host,
                'x-ai-movie-timestamp': ts,
                'x-ai-movie-nonce': nonce,
                'x-ai-movie-signature': sig,
                'x-ai-movie-client-name': 'movie-search-frontend',
                'x-ai-movie-client-version': '1.0.0'}

    def _raw(self, path, data=None, method='GET'):
        headers = {'User-Agent': self.UA, 'Referer': self.HOST + '/',
                   'Accept': 'application/json, text/plain, */*',
                   'Accept-Language': 'zh-CN,zh;q=0.9'}
        headers.update(self._sign(method, path))
        if data is not None:
            headers['Content-Type'] = 'application/json'
        req = urllib.request.Request(self.HOST + path, data=data,
                                     headers=headers, method=method)
        try:
            with self._opener.open(req, timeout=20) as resp:
                return resp.status, resp.read().decode('utf-8', 'ignore')
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode('utf-8', 'ignore')
        except Exception:
            return 0, ''

    def _ensure_session(self):
        if self._session_ready:
            return
        body = json.dumps({'anonymous_id': 'web_' + str(uuid.uuid4())}).encode()
        status, _ = self._raw('/v1/users/anonymous', data=body, method='POST')
        self._session_ready = status in (200, 201)

    def _api(self, path, data=None, method='GET'):
        self._ensure_session()
        status, text = self._raw(path, data=data, method=method)
        if status == 401:  # 会话失效，重建一次
            self._session_ready = False
            self._ensure_session()
            status, text = self._raw(path, data=data, method=method)
        if status != 200:
            return {}
        try:
            return json.loads(text)
        except Exception:
            return {}

    # ---------- 卡片转换 ----------
    def _card(self, c):
        return {
            'vod_id': c.get('id', ''),
            'vod_name': c.get('title', ''),
            'vod_pic': c.get('poster_url', ''),
            'vod_remarks': c.get('remarks', ''),
            'vod_year': str(c.get('year', '') or ''),
        }

    def _cards(self, data):
        return [self._card(c) for c in (data.get('cards') or []) if c.get('id')]

    def _fail_item(self):
        return [{'vod_id': '0',
                 'vod_name': '抓取失败：请检查网络能否打开该站，或域名/密钥已变更',
                 'vod_pic': '', 'vod_remarks': self.HOST, 'vod_year': ''}]

    # ---------- OK影视 接口 ----------
    def _filters(self):
        rows = []
        for key, label in (('genre', '类型'), ('area', '地区'),
                           ('year', '年份'), ('language', '语言')):
            rows.append({'key': key, 'name': label,
                         'value': [{'n': '全部', 'v': ''}] +
                                  [{'n': v, 'v': v} for v in self.FILTER_DEFS[key]]})
        rows.append({'key': 'sort', 'name': '排序',
                     'value': [{'n': n, 'v': v} for n, v in self.FILTER_DEFS['sort']]})
        return {cid: rows for cid, _ in self.CLASSES}

    def homeContent(self, filter):
        classes = [{'type_id': cid, 'type_name': name} for cid, name in self.CLASSES]
        lst = []
        data = self._api('/v1/feed/home')
        seen = set()
        for sec in data.get('sections') or []:
            for c in sec.get('cards') or []:
                if c.get('id') and c['id'] not in seen:
                    seen.add(c['id'])
                    lst.append(self._card(c))
        if not lst:
            lst = self._cards(self._api('/v1/browse/catalog?page=1&limit=30'))
        return {'class': classes, 'filters': self._filters(), 'list': lst[:30]}

    def homeVideoContent(self):
        data = self._api('/v1/browse/catalog?page=1&limit=30')
        return {'list': self._cards(data)}

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg) if str(pg).isdigit() else 1
        extend = extend or {}
        params = ['kind=%s' % quote(str(tid)), 'page=%d' % pg, 'limit=30']
        for key in ('genre', 'area', 'year', 'language', 'sort'):
            val = str(extend.get(key) or '').strip()
            if val:
                params.append('%s=%s' % (key, quote(val)))
        data = self._api('/v1/browse/catalog?' + '&'.join(params))
        lst = self._cards(data)
        if not lst:
            if pg > 1:
                return {'list': [], 'page': pg, 'pagecount': pg,
                        'limit': 30, 'total': 0}
            lst = self._fail_item()
        return {'list': lst, 'page': pg, 'pagecount': pg + 20,
                'limit': 30, 'total': len(lst)}

    def _all_episodes(self, vid, detail):
        eps = detail.get('episodes') or []
        total = (detail.get('episode_pagination') or {}).get('total_count') or len(eps)
        offset = len(eps)
        while offset < total and offset < 500:
            data = self._api('/v1/catalog/%s/episodes?offset=%d&limit=48'
                             % (vid, offset))
            batch = data.get('episodes') or []
            if not batch:
                break
            eps.extend(batch)
            offset += len(batch)
        return eps

    def detailContent(self, ids):
        vid = str(ids[0]) if isinstance(ids, (list, tuple)) else str(ids)
        detail = self._api('/v1/catalog/' + quote(vid, safe=''))
        if not detail:
            return {'list': []}
        eps = self._all_episodes(vid, detail)
        # 用第一集解析线路名，组装多线路选集
        line_labels = []
        if eps:
            resolved = self._api('/v1/playback/resolve/' + quote(eps[0].get('token', ''), safe=''))
            for line in resolved.get('line_options') or []:
                label = line.get('display_label') or line.get('label') or '线路'
                if label not in line_labels:
                    line_labels.append(label)
        if not line_labels:
            line_labels = ['默认线路']
        play_from = []
        play_url = []
        for label in line_labels:
            play_from.append(label)
            items = []
            for ep in eps:
                title = ep.get('title') or ('第%s集' % ep.get('number', ''))
                items.append('%s$%s@@%s' % (title, ep.get('token', ''), label))
            play_url.append('#'.join(items))
        vod = {
            'vod_id': vid,
            'vod_name': detail.get('title', ''),
            'vod_pic': detail.get('poster_url', ''),
            'vod_remarks': detail.get('remarks', ''),
            'vod_year': str(detail.get('year', '') or ''),
            'vod_area': detail.get('area', ''),
            'vod_actor': ','.join(detail.get('actors') or []),
            'vod_director': ','.join(detail.get('directors') or []),
            'vod_content': detail.get('description', ''),
            'vod_play_from': '$$$'.join(play_from),
            'vod_play_url': '$$$'.join(play_url),
        }
        return {'list': [vod]}

    def searchContent(self, key, quick, pg='1'):
        pg = int(pg) if str(pg).isdigit() else 1
        path = '/v1/browse/catalog?page=%d&limit=30&q=%s' % (pg, quote(str(key)))
        lst = self._cards(self._api(path))
        return {'list': lst, 'page': pg, 'pagecount': pg + 5,
                'limit': 30, 'total': len(lst)}

    def playerContent(self, flag, id, vipFlags):
        play_id = str(id)
        token, _, label = play_id.partition('@@')
        header = {'User-Agent': self.UA, 'Referer': self.HOST + '/'}
        data = self._api('/v1/playback/resolve/' + quote(token, safe=''))
        lines = data.get('line_options') or []
        chosen = None
        for line in lines:
            if label and (line.get('display_label') == label
                          or line.get('label') == label):
                chosen = line
                break
        if chosen is None:
            for line in lines:
                if line.get('selected'):
                    chosen = line
                    break
        if chosen is None and lines:
            chosen = lines[0]
        if chosen and chosen.get('url'):
            if isinstance(chosen.get('headers'), dict):
                header.update(chosen['headers'])
            if chosen.get('userAgent'):
                header['User-Agent'] = chosen['userAgent']
            return {'parse': 0, 'playUrl': '', 'url': chosen['url'],
                    'header': header}
        # 兜底：播放页嗅探
        return {'parse': 1, 'playUrl': '',
                'url': '%s/player/%s' % (self.HOST, token), 'header': header}

    def localProxy(self, param):
        return None

    def destroy(self):
        pass
