# -*- coding: utf-8 -*-
# 大马猴影视 - 按官网 JS 搜索/线路配置适配
# 适配绿豆 TVBox / OK影视
# 分类接口: /api.php/web/filter/vod?type_id=23/22/24/25&page=1&sort=hits
# 详情接口: /api.php/web/vod/get_detail?vod_id=xxx
# 聚合: 普通影片传 vod_id；站外影片传 name/year/type/douban_id 等（见接口说明）

import sys
sys.path.append('..')

import json
import base64
import hashlib
import re
import secrets
import time
from urllib.parse import urlencode, quote, urljoin
from html.parser import HTMLParser
from base.spider import Spider


class _HTMLTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self._text = []

    def handle_data(self, data):
        self._text.append(data)

    def get_text(self):
        return ''.join(self._text)


class Spider(Spider):
    def __init__(self):
        self.host = 'https://dmhyy.com'
        # 大马猴真实分类 ID 来自网页 /type/xx 和 XHR 返回：
        # /type/23 电影，/type/22 剧集，/type/24 动漫，/type/25 综艺
        self.classes = [
            {'type_id': '23', 'type_name': '电影'},
            {'type_id': '22', 'type_name': '剧集'},
            {'type_id': '24', 'type_name': '动漫'},
            {'type_id': '25', 'type_name': '综艺'},
        ]
        self.web_sign = ''

    def init(self, extend=''):
        try:
            if extend:
                if isinstance(extend, dict):
                    ext = extend
                else:
                    text = str(extend).strip()
                    ext = json.loads(text) if text.startswith('{') else {'site': text}
                site = ext.get('site') or ext.get('host') or ''
                if site:
                    self.host = str(site).split(',')[0].strip().rstrip('/')
                self.web_sign = ext.get('web-sign') or ext.get('web_sign') or self.web_sign
        except Exception:
            pass
        return None

    def _ensure_ready(self):
        if not getattr(self, 'host', ''):
            self.host = 'https://dmhyy.com'
        self.host = self.host.rstrip('/')

    def getName(self):
        return '大马猴影视'

    def destroy(self):
        pass

    def isVideoFormat(self, url):
        # 选集字符串中经常是 .m3u8#下一集，不能只判断 ? 或结尾。
        return bool(re.search(r'\.(m3u8|mp4|flv|mkv|avi)(\?|#|$|\s)', str(url or ''), re.I))

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return None

    def _headers(self, referer=''):
        self._ensure_ready()
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36',
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': 'zh-CN,zh;q=0.9',
            'Referer': referer or (self.host + '/'),
            'x-platform': 'web',
            'x-requested-with': 'XMLHttpRequest',
        }
        # 官网使用 x-aid/x-ave/x-time/x-nonc/x-sign；保留显式配置的 web-sign。
        if getattr(self, 'web_sign', ''):
            headers['web-sign'] = self.web_sign
        return headers

    def _signature_headers(self):
        """对应 index.js 的 ne/he、De/Ct/It 和 Axios 请求拦截器。"""
        app_id = 'cde75dbd61ce274e07e8ce29'
        finger = '505a0e62069a061e07698eb4b6327d88'
        secret_key = '9b1fccddb6f8e1b385de7e6e736e050144a7f3a208130fff'
        version = '1'
        timestamp = str(time.time_ns() // 1_000_000)
        nonce = secrets.token_hex(16)
        plain = (
            'finger=' + finger + '&id=' + app_id + '&nonce=' + nonce
            + '&sk=' + secret_key + '&time=' + timestamp + '&v=' + version
        )
        return {
            'X-Client': 'YOUR_PUBLIC_CLIENT_ID',
            'x-aid': app_id,
            'x-ave': version,
            'x-time': timestamp,
            'x-nonc': nonce,
            'x-sign': hashlib.sha256(plain.encode('utf-8')).hexdigest().upper(),
        }

    def _api_get(self, path, params=None, referer=''):
        self._ensure_ready()
        params = params or {}
        qs = urlencode(params, doseq=True)
        url = self.host + path + (('?' + qs) if qs else '')
        try:
            headers = self._headers(referer)
            headers.update(self._signature_headers())
            # 使用壳提供的网络请求，沿用运行环境的系统网络及代理设置。
            text = self.fetch(url, headers=headers, timeout=12).text
            if not text:
                return {}
            return json.loads(text)
        except Exception:
            return {}

    def _clean_text(self, s):
        s = str(s or '')
        s = re.sub(r'<[^>]+>', ' ', s)
        s = s.replace('&nbsp;', ' ')
        return re.sub(r'\s+', ' ', s).strip()

    def _html2text(self, html):
        try:
            p = _HTMLTextExtractor()
            p.feed(str(html or ''))
            return self._clean_text(p.get_text())
        except Exception:
            return self._clean_text(html)

    def _as_list(self, data):
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            for k in ('data', 'list', 'items', 'records', 'rows', 'vod_list'):
                v = data.get(k)
                if isinstance(v, list):
                    return v
                if isinstance(v, dict):
                    vv = self._as_list(v)
                    if vv:
                        return vv
        return []

    def _vod_item(self, item):
        if not isinstance(item, dict):
            return None
        vid = item.get('vod_id') or item.get('id') or item.get('vodId')
        name = item.get('vod_name') or item.get('name') or item.get('title')
        if not vid or not name:
            return None
        area = item.get('vod_area', '')
        cls = item.get('vod_class', '')
        if isinstance(area, list):
            area = ','.join([str(x) for x in area if x])
        if isinstance(cls, list):
            cls = ','.join([str(x) for x in cls if x])
        return {
            'vod_id': str(vid),
            'vod_name': self._clean_text(name),
            'vod_pic': str(item.get('vod_pic') or item.get('pic') or item.get('cover') or ''),
            'vod_remarks': str(item.get('vod_remarks') or item.get('remarks') or item.get('vod_douban_score') or item.get('vod_year') or ''),
            'vod_year': str(item.get('vod_year') or ''),
            'type_name': self._clean_text(item.get('type_name') or cls or ''),
            'vod_area': self._clean_text(area),
        }

    def _vod_list(self, data):
        arr = self._as_list(data)
        out = []
        seen = set()
        for item in arr:
            v = self._vod_item(item)
            if not v:
                continue
            if v['vod_id'] in seen:
                continue
            seen.add(v['vod_id'])
            out.append(v)
        return out


    def _category_match(self, item, real_tid):
        """大马猴的接口即使传 type_id=22，也会混入电影/动漫/综艺。
        所以必须在脚本内按真实 type_id/type_name 再过滤一次，避免所有分类显示相同内容。
        """
        if not isinstance(item, dict):
            return False
        real_tid = str(real_tid)
        item_tid = str(item.get('type_id') or item.get('typeId') or item.get('tid') or '')
        if item_tid == real_tid:
            return True
        name = str(item.get('type_name') or '')
        class_value = item.get('vod_class') or []
        if isinstance(class_value, list):
            cls = ','.join([str(x) for x in class_value if x])
        else:
            cls = str(class_value or '')
        text = name + ',' + cls
        if real_tid == '23':
            return ('电影' in text or '动作片' in text or '剧情片' in text or '喜剧片' in text) and '电视剧' not in text
        if real_tid == '22':
            return any(k in text for k in ('剧集', '电视剧', '国产剧', '连续剧', '韩剧', '陆剧', '欧美剧', '日剧'))
        if real_tid == '24':
            return '动漫' in text or '动画' in text or '国产动漫' in text or '日韩动漫' in text
        if real_tid == '25':
            return '综艺' in text or '真人秀' in text
        return True

    def _filter_items_by_category(self, data, real_tid):
        arr = self._as_list(data)
        return [x for x in arr if self._category_match(x, real_tid)]

    def homeContent(self, filter):
        return {'class': self.classes, 'filters': {}}

    def homeVideoContent(self):
        # 用电影热门做首页推荐。
        j = self._api_get('/api.php/web/filter/vod', {
            'type_id': '23',
            'page': '1',
            'sort': 'hits'
        }, self.host + '/type/23')
        return {'list': self._vod_list(j)}

    def categoryContent(self, tid, pg, filter, extend):
        self._ensure_ready()
        page = str(pg or '1')
        sort = 'hits'
        if isinstance(extend, dict):
            sort = extend.get('sort') or extend.get('by') or sort

        # 真实 XHR 分类接口。注意大马猴不是 1/2/3/4，而是 23/22/24/25。
        # 这里保留一个兼容映射，防止旧配置或壳缓存还传入 1/2/3/4。
        tid_map = {'1': '23', '2': '22', '3': '24', '4': '25'}
        real_tid = tid_map.get(str(tid), str(tid))
        # 大马猴接口会混入其它分类，必须本地二次过滤。
        j = self._api_get('/api.php/web/filter/vod', {
            'type_id': real_tid,
            'page': page,
            'sort': sort
        }, self.host + '/type/' + real_tid)

        filtered_items = self._filter_items_by_category(j, real_tid)

        # 如果当前页过滤后太少，补抓后面 2 页同分类资源，避免分类页空白。
        try:
            cur_page = int(page)
        except Exception:
            cur_page = 1
        if len(filtered_items) < 8:
            seen_ids = set(str(x.get('vod_id') or x.get('id') or '') for x in filtered_items if isinstance(x, dict))
            for extra_page in range(cur_page + 1, cur_page + 3):
                jj = self._api_get('/api.php/web/filter/vod', {
                    'type_id': real_tid,
                    'page': str(extra_page),
                    'sort': sort
                }, self.host + '/type/' + real_tid)
                for item in self._filter_items_by_category(jj, real_tid):
                    vid = str(item.get('vod_id') or item.get('id') or '')
                    if vid and vid not in seen_ids:
                        seen_ids.add(vid)
                        filtered_items.append(item)
                if len(filtered_items) >= 24:
                    break

        videos = self._vod_list(filtered_items)
        pagecount = 1
        total = len(videos)
        limit = 24
        if isinstance(j, dict):
            pagecount = int(j.get('pageCount') or j.get('pagecount') or (cur_page + 1 if videos else cur_page))
            total = int(j.get('total') or total)
            limit = int(j.get('limit') or limit)

        return {
            'list': videos,
            'page': cur_page,
            'pagecount': pagecount,
            'limit': limit,
            'total': total
        }

    def _pack(self, prefix, value):
        data = json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        return prefix + base64.urlsafe_b64encode(data).decode('ascii').rstrip('=')

    def _unpack(self, prefix, value):
        data = str(value)[len(prefix):]
        return json.loads(base64.urlsafe_b64decode(data + '=' * (-len(data) % 4)))

    def _external_params(self, item):
        # SearchPage.w / PlayPage.ur：这是站外匹配参数，不是 keyword/vod_name。
        params = {
            'name': item.get('vod_name'),
            'year': item.get('vod_year'),
            'type': item.get('standard_category') or item.get('vod_class'),
            'douban_id': item.get('vod_douban_id'),
            'external_site_key': item.get('external_site_key') or item.get('site_key'),
            'external_vod_id': item.get('external_vod_id') or item.get('vod_id'),
            'external_play_from': item.get('external_play_from') or item.get('vod_play_from'),
        }
        # JS String(array) 使用逗号连接；不能把 Python 列表 repr 送给接口。
        params = {k: ','.join(str(x) for x in v) if isinstance(v, list) else v
                  for k, v in params.items()}
        return {k: str(v).strip() for k, v in params.items() if v is not None and str(v).strip()}

    def searchContent(self, key, quick, pg='1'):
        self._ensure_ready()
        wd = str(key or '').strip()
        page = max(1, int(pg or 1))
        empty = {'list': [], 'page': page, 'pagecount': page, 'limit': 15, 'total': 0}
        if not wd:
            return empty
        referer = self.host + '/search?' + urlencode({'q': wd})
        j = self._api_get('/api.php/web/search/index', {
            'wd': wd, 'page': page, 'limit': 15
        }, referer)
        videos = self._vod_list(j) if j.get('code') == 200 else []
        if videos:
            total = int(j.get('total') or len(videos))
            limit = int(j.get('limit') or 15)
            more = j.get('hasMore', len(videos) >= limit)
            return {'list': videos, 'page': page, 'limit': limit, 'total': total,
                    'pagecount': max(page + int(bool(more)), (total + limit - 1) // limit)}
        # 建议搜索和站外搜索无分页：只在第一页无结果时使用，防止后续页重复。
        if page != 1:
            return empty
        j = self._api_get('/api.php/web/search/suggest', {'keyword': wd}, referer)
        items = j.get('data') if j.get('code') == 200 else []
        videos = self._vod_list([
            {'vod_id': item.get('id'), 'vod_name': item.get('name'),
             'vod_remarks': item.get('remarks'), 'vod_year': item.get('year')}
            for item in items if isinstance(item, dict)
        ]) if isinstance(items, list) else []
        if videos:
            return {'list': videos, 'page': 1, 'pagecount': 1,
                    'limit': len(videos), 'total': len(videos)}
        j = self._api_get('/api.php/web/external_search/search', {'keyword': wd},
                          referer + '&scope=outer')
        items = j.get('data') if j.get('code') == 200 else []
        out, seen = [], set()
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict) or not str(item.get('vod_name') or '').strip():
                continue
            # 站外 vod_id 可能为 0，也不能送入本地 get_detail。自包含 ID 支持壳重启。
            external_id = self._pack('dmh-external:', item)
            video = self._vod_item(dict(item, vod_id=external_id))
            if video and external_id not in seen:
                seen.add(external_id)
                out.append(video)
        return {'list': out, 'page': 1, 'pagecount': 1,
                'limit': len(out) or 15, 'total': len(out)}

    def _first_detail(self, ids):
        vid = str(ids[0] if isinstance(ids, list) else ids)
        j = self._api_get('/api.php/web/vod/get_detail', {'vod_id': vid}, self.host + '/play/' + vid)
        arr = j.get('data') if j.get('code') == 200 else []
        return (arr[0] if isinstance(arr, list) and arr else {}), j

    def _aggregate_sources(self, vid='', params=None):
        # PlayPage.In：只能二选一，禁止混传 vod_id 与站外匹配参数。
        query = {'vod_id': str(vid)} if vid and str(vid) != '0' else dict(params or {})
        if not query:
            return []
        j = self._api_get('/api.php/web/internal/search_aggregate', query,
                          self.host + '/play/' + (str(vid) if vid else 'external'))
        data = j.get('data') if j.get('code') == 200 else []
        return data if isinstance(data, list) else []

    def _play_page(self, vid, detail):
        if not str(vid).startswith('dmh-external:'):
            return self.host + '/play/' + quote(str(vid), safe='')
        params = self._external_params(detail)
        names = {'name': 'name', 'year': 'year', 'type': 'type', 'douban_id': 'doubanId',
                 'external_site_key': 'externalSiteKey', 'external_vod_id': 'externalVodId',
                 'external_play_from': 'externalPlayFrom'}
        # PlayPage 支持字面值 external，无需猜测 externalVideoId 模块编码。
        return self.host + '/play/external?' + urlencode({names[k]: v for k, v in params.items()})

    def _build_sources(self, vid, detail, raw=None):
        sources, seen = [], set()
        external = str(vid).startswith('dmh-external:')
        page_url = self._play_page(vid, detail)

        def add_source(source_key, name, play_from, playlist, config, default_order, site_key=''):
            if not isinstance(config, dict) or str(config.get('decode_mode') or '').strip().lower() not in ('client', 'server'):
                return
            status = str(config.get('decode_status', '')).strip()
            if status not in ('0', '1', '2'):
                status = '1' if re.search(r'_(qq|qiyi|youku|mgtv|bilibili)$', site_key, re.I) else '0'
            if status == '2' or source_key in seen:
                return
            # 聚合行本身含整份选集，逐集仅保存播放器实际使用的配置，避免重复膨胀。
            player_config = {k: config[k] for k in (
                'after_parse_status', 'after_parse_features',
                'after_parse_user_agent', 'after_parse_headers') if k in config}
            episodes = []
            for number, entry in enumerate(str(playlist or '').split('#'), 1):
                title, sep, url = entry.partition('$')
                if not sep or not title.strip() or not url.strip():
                    continue
                # TVBox 的 #/$/$$$ 分隔符不能出现在播放参数里。
                context = {'url': url.strip(), 'play_from': play_from, 'status': status,
                           'config': player_config, 'page': page_url, 'source': source_key,
                           'episode': number}
                title = re.sub(r'[$#]', ' ', self._clean_text(title))
                episodes.append(title + '$' + self._pack('dmh-play:', context))
            if episodes:
                seen.add(source_key)
                try:
                    order = int(config.get('sort', default_order))
                except (TypeError, ValueError):
                    order = default_order
                name = re.sub(r'[$#]', ' ', self._clean_text(name))
                sources.append((order, name, '#'.join(episodes)))

        if not external:
            players = (raw or {}).get('vodplayer')
            configs = {str(c.get('from') or '').strip().lower(): c
                       for c in (players if isinstance(players, list) else []) if isinstance(c, dict)}
            froms = str(detail.get('vod_play_from') or '').split('$$$')
            urls = str(detail.get('vod_play_url') or '').split('$$$')
            if len(froms) == len(urls):
                for index, (play_from, playlist) in enumerate(zip(froms, urls)):
                    play_from = play_from.strip()
                    config = configs.get(play_from.lower(), {})
                    platforms = config.get('display_platforms')
                    if not isinstance(platforms, list) or 'web' not in [str(x).strip().lower() for x in platforms]:
                        continue
                    add_source(play_from, config.get('show') or play_from,
                               play_from, playlist, config, index)

        agg = self._aggregate_sources(params=self._external_params(detail)) if external else self._aggregate_sources(vid)
        matched_by_name = False
        if not agg and not external and detail.get('vod_name'):
            # 本地 ID 聚合为空时，使用 JS 已支持的站外名称匹配模式。
            params = self._external_params(detail)
            params = {k: v for k, v in params.items() if not k.startswith('external_')}
            agg = self._aggregate_sources(params=params)
            matched_by_name = True
        for index, src in enumerate(agg):
            if not isinstance(src, dict):
                continue
            site_key = str(src.get('site_key') or '').strip()
            play_from = str(src.get('vod_play_from') or site_key).strip()
            if not play_from:
                continue
            # 名称匹配聚合的线路要使用站外页面，避免官网再次按无结果的本地 ID 查询。
            previous_page = page_url
            if matched_by_name:
                external_item = {k: v for k, v in detail.items()
                                 if k not in ('vod_id', 'vod_play_from') and not k.startswith('external_')}
                external_item.update({k: v for k, v in {
                    'external_site_key': site_key,
                    'external_vod_id': src.get('external_vod_id') or src.get('vod_id'),
                    'external_play_from': play_from}.items() if v})
                page_url = self._play_page('dmh-external:', external_item)
            add_source(site_key or play_from, src.get('site_name') or play_from,
                       play_from, src.get('vod_play_url'), src, 1000 + index, site_key)
            page_url = previous_page
        return [(name, playlist) for _, name, playlist in sorted(sources, key=lambda x: x[0])]

    def detailContent(self, ids):
        self._ensure_ready()
        if not ids:
            return {'list': []}
        vid = str(ids[0] if isinstance(ids, list) else ids)
        if vid.startswith('dmh-external:'):
            try:
                detail, raw = self._unpack('dmh-external:', vid), {}
            except (ValueError, TypeError):
                return {'list': []}
        else:
            detail, raw = self._first_detail([vid])
        if not detail:
            return {'list': []}

        area = detail.get('vod_area', '')
        cls = detail.get('vod_class', '')
        if isinstance(area, list):
            area = ','.join([str(x) for x in area if x])
        if isinstance(cls, list):
            cls = ','.join([str(x) for x in cls if x])

        sources = self._build_sources(vid, detail, raw)
        vod = {
            'vod_id': vid,
            'vod_name': self._clean_text(detail.get('vod_name') or ''),
            'vod_pic': str(detail.get('vod_pic') or ''),
            'vod_remarks': str(detail.get('vod_remarks') or ''),
            'type_name': self._clean_text(detail.get('type_name') or cls or ''),
            'vod_year': str(detail.get('vod_year') or ''),
            'vod_area': self._clean_text(area),
            'vod_actor': self._clean_text(detail.get('vod_actor') or ''),
            'vod_director': self._clean_text(detail.get('vod_director') or ''),
            'vod_content': self._html2text(detail.get('vod_content') or ''),
            'vod_play_from': '$$$'.join([x[0] for x in sources]),
            'vod_play_url': '$$$'.join([x[1] for x in sources]),
        }
        return {'list': [vod]}

    def playerContent(self, flag, id, vipFlags):
        self._ensure_ready()
        url = str(id or '').strip()
        context = {}
        if url.startswith('dmh-play:'):
            try:
                context = self._unpack('dmh-play:', url)
                url = context['url']
            except (ValueError, TypeError, KeyError):
                return {'parse': 0, 'url': ''}
        if not url:
            return {'parse': 0, 'url': ''}
        headers = {'User-Agent': 'Mozilla/5.0', 'Referer': self.host + '/'}
        # PlayPage.$n/Ut：dmh1. 无论状态如何都必须解码；状态 1 同样必须解码。
        if url.startswith('dmh1.') or context.get('status') == '1':
            # 响应由独立 WASM 的 parse_decode_response 处理，JS 未包含其格式。
            # 使用官网同一线路/集数入口执行官方 Protobuf + WASM 解码。
            page = context.get('page')
            if page:
                page += '#' + urlencode({'sid': context['source'], 'nid': context['episode']})
                return {'parse': 1, 'jx': 0, 'url': page, 'header': headers}
            return {'parse': 0, 'url': '', 'msg': '缺少官方解码所需的线路及集数信息'}
        config = context.get('config') or {}
        # PlayPage.Mn/Rn：仅状态开启、有 UA/headers 配置、且特征匹配时走站内代理。
        features = [s.strip().lower() for s in re.split(r'[,，;；\n\r]+',
                    str(config.get('after_parse_features') or '')) if s.strip()]
        has_headers = bool(str(config.get('after_parse_user_agent') or '').strip()
                           or str(config.get('after_parse_headers') or '').strip())
        if (str(config.get('after_parse_status')) == '1' and has_headers
                and (not features or any(s in url.lower() for s in features))):
            url = self.host + '/api.php/proxy/media?' + urlencode({
                'vodFrom': context['play_from'], 'url': url})
        elif context and not url.startswith(('http://', 'https://', '/')):
            return {'parse': 0, 'url': '', 'msg': '线路未返回可播放地址'}
        url = urljoin(self.host + '/', url)
        # status=0 是官网认定的媒体地址，不以扩展名判断（支持无后缀地址）。
        direct = bool(context) or self.isVideoFormat(url) or '/api.php/proxy/media?' in url
        return {'parse': 0 if direct else 1, 'jx': 0,
                'url': url, 'header': headers}
