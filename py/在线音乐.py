#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
music_dl.py — 音乐搜索 / 试听 / 下载服务（Python 单文件，零第三方依赖）

用法:
    python3 music_dl.py                    # 默认端口 37777
    python3 music_dl.py --port 8080        # 指定端口
    python3 music_dl.py --web --port 37777 --no-browser   # 兼容原 binary 启动参数

接口（与原 Node / 二进制版保持一致，壳里不用改）:
    GET /music/healthz
    GET /music/search?q=&type=song&page=1&page_size=30&source=all|kuwo|kugou|netease
    GET /music/download?id=&source=&name=&artist=&album=&cover=&stream=1
    GET /music/recommend
    GET /music/toplists
    GET /music/toplist?id=&source=kugou|netease&page=&limit=
    GET /music/playlist?id=&page=&limit=
    GET /music/playlist_categories
    GET /music/category_playlists?cat=&type=hot|new&page=&page_size=
    GET /music/my_collections  /music/local_music  /music/collection
    GET /music/selftest
    GET /music/   （内置网页播放器）
"""

import gzip
import json
import os
import re
import socket
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = '3.0.1-py'

# ------------------------------------------------------------------ #
# 配置
# ------------------------------------------------------------------ #

UA_PC = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
         '(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36')
UA_MOBILE = ('Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 '
             '(KHTML, like Gecko) Chrome/122.0.0.0 Mobile Safari/537.36')
UA_OK = 'okhttp/3.10.0'

KUWO_SEARCH = 'http://search.kuwo.cn/r.s'
KUWO_IMG = 'https://img1.kuwo.cn/star/albumcover/'
KUWO_ANTI = 'http://antiserver.kuwo.cn/anti.s'
KUWO_MOBI = 'http://nmobi.kuwo.cn/mobi.s'

KUGOU_SEARCH = 'https://songsearch.kugou.com/song_search_v2'
KUGOU_RANK_LIST = 'http://mobilecdnbj.kugou.com/api/v3/rank/list'
KUGOU_RANK_SONG = 'http://mobilecdnbj.kugou.com/api/v3/rank/song'

WY_API = 'https://music.163.com/api'
GD_API = 'https://music-api.gdstudio.xyz/api.php'

# 网易云官方榜单（歌单 id 固定，长期有效）
WY_TOPLISTS = [
    ('3778678', '热歌榜'),
    ('19723756', '飙升榜'),
    ('3779629', '新歌榜'),
    ('2884035', '原创榜'),
]

# 分类：按网易云官方歌单分类口径整理，全部可查真实歌单
CATEGORY_GROUPS = [
    {'id': 'lang', 'name': '语种', 'items': ['华语', '欧美', '日语', '韩语', '粤语']},
    {'id': 'style', 'name': '风格', 'items': [
        '流行', '摇滚', '民谣', '电子', '说唱', '轻音乐', '爵士', '古典', '乡村',
        '金属', '朋克', 'R&B/Soul', '蓝调', '雷鬼', '世界音乐', '拉丁', '另类/独立',
        'New Age', '古风', '后摇', '美声']},
    {'id': 'scene', 'name': '场景', 'items': [
        '清晨', '夜晚', '学习', '工作', '午休', '下午茶', '地铁', '驾车', '运动',
        '旅行', '散步', '酒吧']},
    {'id': 'mood', 'name': '情感', 'items': [
        '怀旧', '清新', '浪漫', '伤感', '治愈', '放松', '孤独', '感动', '兴奋',
        '快乐', '安静', '思念']},
    {'id': 'theme', 'name': '主题', 'items': [
        '影视原声', '综艺', '儿童', '校园', '游戏', '70后', '80后', '90后', '00后', '10后']},
]

# 判断"片段/整曲"：酷我对受限曲目统一返回 181521 字节的 11 秒试听
SNIPPET_BYTES = 181521
TRIAL_BYTES = 200000

# ------------------------------------------------------------------ #
# HTTP 基础
# ------------------------------------------------------------------ #

_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE
_OPENER = urllib.request.build_opener(urllib.request.HTTPSHandler(context=_SSL_CTX))


def http_open(url, headers=None, timeout=12, method=None, data=None):
    h = {'User-Agent': UA_PC, 'Accept': '*/*', 'Accept-Language': 'zh-CN,zh;q=0.9'}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    return _OPENER.open(req, timeout=timeout)


def _decompress(raw, enc):
    enc = (enc or '').lower()
    try:
        if 'gzip' in enc:
            return gzip.decompress(raw)
        if 'deflate' in enc:
            return zlib.decompress(raw)
        if 'br' in enc:
            return None
    except Exception:
        return raw
    return raw


def http_bytes(url, headers=None, timeout=15):
    with http_open(url, headers, timeout) as r:
        raw = r.read()
        return _decompress(raw, r.headers.get('Content-Encoding')) or raw


def _loads(text):
    text = text.lstrip('\ufeff').strip()
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r'[\[{][\s\S]*[\]}]', text)
        if m:
            return json.loads(m.group(0))
        raise


def http_json(url, headers=None, timeout=12, retries=1):
    last = None
    for i in range(retries + 1):
        try:
            raw = http_bytes(url, headers, timeout)
            return _loads(raw.decode('utf-8', 'ignore'))
        except Exception as e:  # noqa: BLE001
            last = e
            if i < retries:
                time.sleep(0.25)
    raise last


def http_json_post(url, data, headers=None, timeout=12, retries=1):
    h = {'Content-Type': 'application/x-www-form-urlencoded'}
    if headers:
        h.update(headers)
    last = None
    for i in range(retries + 1):
        try:
            raw = http_bytes(url, h, timeout) if data is None else _post_raw(url, data, h, timeout)
            return _loads(raw.decode('utf-8', 'ignore'))
        except Exception as e:  # noqa: BLE001
            last = e
            if i < retries:
                time.sleep(0.25)
    raise last


def _post_raw(url, data, headers, timeout):
    req = urllib.request.Request(url, data=data.encode('utf-8') if isinstance(data, str) else data,
                                 headers=headers, method='POST')
    with _OPENER.open(req, timeout=timeout) as r:
        return _decompress(r.read(), r.headers.get('Content-Encoding'))


def head_info(url, timeout=10):
    """返回 (字节数, 类型)。优先 HEAD，失败退化为 Range 探测。"""
    try:
        with http_open(url, None, timeout, method='HEAD') as r:
            size = int(r.headers.get('Content-Length') or 0)
            ctype = (r.headers.get('Content-Type') or '').lower()
            if size:
                return size, ctype
    except urllib.error.HTTPError as e:
        ctype = (e.headers.get('Content-Type') or '').lower() if e.headers else ''
        if e.code >= 400:
            return 0, ctype
    except Exception:
        pass
    try:
        with http_open(url, {'Range': 'bytes=0-1'}, timeout) as r:
            cr = r.headers.get('Content-Range') or ''
            if '/' in cr:
                try:
                    return int(cr.rsplit('/', 1)[1]), (r.headers.get('Content-Type') or '').lower()
                except ValueError:
                    pass
            return int(r.headers.get('Content-Length') or 0), (r.headers.get('Content-Type') or '').lower()
    except Exception:
        return 0, ''


# ------------------------------------------------------------------ #
# 通用工具
# ------------------------------------------------------------------ #

_TAG_RE = re.compile(r'<[^>]*>')
_BRACKET_RE = re.compile(r'[（(【\[].*?[）)】\]]')


def strip_tags(v):
    if v is None:
        return ''
    s = _TAG_RE.sub('', str(v))
    for a, b in (('&amp;', '&'), ('&lt;', '<'), ('&gt;', '>'), ('&quot;', '"'),
                 ('&nbsp;', ' '), ('&#39;', "'")):
        s = s.replace(a, b)
    return s.strip()


def norm_name(v):
    s = strip_tags(v).lower()
    s = _BRACKET_RE.sub('', s)
    s = re.sub(r'[\s·・\-—_.,!?\'"、/\\]+', '', s)
    return s


def norm_artist(v):
    s = norm_name(v)
    s = re.sub(r'[、,&/]|feat.*', '', s)
    return s


def https_url(u):
    if not u:
        return ''
    u = str(u).strip()
    if u.startswith('//'):
        return 'https:' + u
    if u.startswith('http://'):
        return 'https://' + u[7:]
    return u


def _clean(s):
    return re.sub(r'\s+', ' ', strip_tags(s)).strip()


class TTLCache:
    def __init__(self, limit=1200):
        self._d = {}
        self._lock = threading.Lock()
        self._limit = limit

    def get(self, key):
        with self._lock:
            it = self._d.get(key)
            if not it:
                return None
            exp, val = it
            if exp < time.time():
                self._d.pop(key, None)
                return None
            return val

    def set(self, key, val, ttl=300):
        with self._lock:
            if len(self._d) > self._limit:
                for k in list(self._d.keys())[:200]:
                    self._d.pop(k, None)
            self._d[key] = (time.time() + ttl, val)


CACHE = TTLCache()


def cached(key, ttl, fn):
    v = CACHE.get(key)
    if v is not None:
        return v
    v = fn()
    if v is not None:
        CACHE.set(key, v, ttl)
    return v


def parallel(fns, timeout=8):
    """并发跑一组无参函数，收集结果（失败的返回 None）。"""
    out = [None] * len(fns)
    threads = []

    def run(i, fn):
        try:
            out[i] = fn()
        except Exception:  # noqa: BLE001
            out[i] = None

    for i, fn in enumerate(fns):
        t = threading.Thread(target=run, args=(i, fn), daemon=True)
        t.start()
        threads.append(t)
    end = time.time() + timeout
    for t in threads:
        t.join(max(0.05, end - time.time()))
    return out


def song(rid, name, artist, album='', album_id='', duration=0, cover='', source='', extra=None):
    return {
        'id': str(rid),
        'name': _clean(name),
        'artist': _clean(artist),
        'album': _clean(album) if not str(album).isdigit() else '',
        'album_id': str(album_id or ''),
        'duration': int(duration or 0),
        'cover': https_url(cover),
        'source': source,
        'extra': extra or {},
    }


# ------------------------------------------------------------------ #
# 酷我
# ------------------------------------------------------------------ #

def kuwo_search(kw, page=1, size=30):
    url = ('%s?client=kt&all=%s&pn=%d&rn=%d&uid=794762570&ver=kwplayer_ar_9.2.2.1'
           '&vipver=1&show_copyright_off=1&newver=1&ft=music&cluster=0&strategy=2012'
           '&encoding=utf8&rformat=json&vermerge=1&mobi=1'
           % (KUWO_SEARCH, urllib.parse.quote(str(kw)), max(0, page - 1), size))
    d = http_json(url, {'User-Agent': UA_OK}, timeout=10)
    arr = d.get('abslist') or d.get('musiclist') or []
    out = []
    for s in arr:
        rid = str(s.get('DC_TARGETID') or str(s.get('MUSICRID') or '').replace('MUSIC_', ''))
        if not rid:
            continue
        pic = s.get('web_albumpic_short') or s.get('hts_MVPIC') or ''
        if pic and not pic.startswith('http'):
            pic = KUWO_IMG + str(pic).lstrip('/')
        out.append(song(rid, s.get('SONGNAME') or s.get('NAME') or '',
                        s.get('ARTIST') or s.get('FARTIST') or '',
                        s.get('ALBUM') or '', s.get('ALBUMID') or '',
                        s.get('DURATION') or 0, pic, 'kuwo',
                        {'rid': rid, 'album_id': str(s.get('ALBUMID') or '')}))
    try:
        total = int(d.get('TOTAL') or 0)
    except Exception:
        total = len(out)
    return out, total or len(out)


def kuwo_url(rid):
    try:
        b = http_bytes('%s?type=convert_url&format=mp3&response=url&rid=MUSIC_%s&usetag=1'
                       % (KUWO_ANTI, urllib.parse.quote(str(rid))), {'User-Agent': UA_OK}, timeout=10)
        t = b.decode('utf-8', 'ignore').strip()
        if t.startswith('http'):
            return t
    except Exception:
        pass
    try:
        d = http_json('%s?f=web&source=kwplayer_ar_9.2.2.1&type=convert_url_with_sign'
                      '&br=320kmp3&rid=%s' % (KUWO_MOBI, urllib.parse.quote(str(rid))),
                      {'User-Agent': UA_OK}, timeout=10)
        u = ((d.get('data') or {}).get('url') or '').replace('$', '&')
        if u:
            return https_url(u)
    except Exception:
        pass
    return ''


# ------------------------------------------------------------------ #
# 酷狗
# ------------------------------------------------------------------ #

def _kg_map(s):
    authors = '、'.join([a.get('author_name', '') for a in (s.get('authors') or []) if a.get('author_name')])
    hash_ = s.get('hash') or s.get('320hash') or s.get('hash_high') or ''
    cover = str(s.get('album_sizable_cover') or s.get('imgurl') or '').replace('{size}', '240')
    fname = str(s.get('filename') or '')
    name = s.get('songname') or (fname.split(' - ')[-1] if ' - ' in fname else fname)
    artist = authors or (fname.split(' - ')[0] if ' - ' in fname else '')
    return song(hash_, name, artist, '', s.get('album_id') or '',
                s.get('duration') or s.get('duration_high') or 0, cover, 'kugou',
                {'hash': hash_, 'album_id': str(s.get('album_id') or ''), 'audioid': str(s.get('audioid') or '')})


def kugou_search(kw, page=1, size=30):
    url = ('%s?keyword=%s&page=%d&pagesize=%d&platform=WebFilter&userid=0&clientver=2000'
           '&iscorrection=1&privilege_filter=0&filter=10&area_code=1&tag=em'
           % (KUGOU_SEARCH, urllib.parse.quote(str(kw)), page, size))
    d = http_json(url, {'Referer': 'https://www.kugou.com/'}, timeout=10)
    data = d.get('data') or {}
    arr = data.get('lists') or []
    out = []
    for s in arr:
        h = s.get('FileHash') or s.get('HQFileHash') or s.get('SQFileHash') or ''
        if not h:
            continue
        img = s.get('Image') or ''
        if img and not img.startswith('http'):
            img = 'https://imge.kugou.com/stdmusic/240/' + str(img).lstrip('/')
        out.append(song(h, s.get('SongName') or s.get('OriSongName') or '',
                        s.get('SingerName') or '', s.get('AlbumName') or '',
                        s.get('AlbumID') or '', s.get('Duration') or 0, img, 'kugou',
                        {'hash': h, 'hq_hash': s.get('HQFileHash') or '',
                         'sq_hash': s.get('SQFileHash') or '',
                         'album_id': str(s.get('AlbumID') or '')}))
    try:
        total = int(data.get('total') or 0)
    except Exception:
        total = len(out)
    return out, total or len(out)


def kugou_ranks():
    d = http_json('%s?parentid=0&apiver=2&plat=0&page=1&pagesize=30' % KUGOU_RANK_LIST,
                  timeout=10)
    info = (d.get('data') or {}).get('info') or []
    out = []
    for r in info:
        rid = str(r.get('rankid') or '')
        if not rid:
            continue
        out.append({
            'id': rid,
            'name': r.get('rankname') or '',
            'cover': https_url(str(r.get('imgurl') or r.get('banner_9') or '').replace('{size}', '240')),
            'count': int(r.get('songcount') or 0),
            'source': 'kugou',
            'type': 'toplist',
            'extra': {'rankid': rid},
        })
    return out


def kugou_rank_songs(rankid, page=1, size=30):
    d = http_json('%s?rankid=%s&page=%d&pagesize=%d&format=json'
                  % (KUGOU_RANK_SONG, urllib.parse.quote(str(rankid)), page, size), timeout=10)
    arr = (d.get('data') or {}).get('info') or []
    out = []
    for s in arr:
        it = _kg_map(s)
        if it['id']:
            out.append(it)
    return out


# ------------------------------------------------------------------ #
# 网易云（官方公开接口 + GD 音乐台取流）
# ------------------------------------------------------------------ #

_WY_HDR = {'Referer': 'https://music.163.com/', 'Cookie': 'os=pc; appver=8.9.70; osver=; deviceId=py-music-dl'}


def _wy_cover(album):
    pic = (album or {}).get('picUrl') or (album or {}).get('picUrl_str') or ''
    return https_url(pic)


def netease_search(kw, page=1, size=30):
    off = (page - 1) * size
    try:
        d = http_json('%s/search/get?s=%s&type=1&limit=%d&offset=%d'
                      % (WY_API, urllib.parse.quote(str(kw)), size, off), _WY_HDR, timeout=10)
        arr = ((d.get('result') or {}).get('songs') or [])
        out = []
        for s in arr:
            artists = s.get('artists') or s.get('ar') or []
            album = s.get('album') or s.get('al') or {}
            out.append(song(s.get('id'), s.get('name') or '',
                            '、'.join([a.get('name', '') for a in artists if a.get('name')]),
                            album.get('name') or '', album.get('id') or '',
                            round((s.get('duration') or s.get('dt') or 0) / 1000),
                            _wy_cover(album), 'netease', {'song_id': str(s.get('id'))}))
        total = int(((d.get('result') or {}).get('songCount')) or len(out))
        if out:
            return out, total
    except Exception:
        pass
    # 兜底：GD 音乐台搜索
    d = http_json('%s?types=search&source=netease&name=%s&count=%d'
                  % (GD_API, urllib.parse.quote(str(kw)), min(max(size, 10), 50)), timeout=12)
    arr = d if isinstance(d, list) else []
    out = []
    for s in arr:
        artists = s.get('artist') or []
        if isinstance(artists, str):
            artists = [artists]
        out.append(song(s.get('id'), s.get('name') or '', '、'.join(artists),
                        s.get('album') or '', '', 0, '', 'netease', {'song_id': str(s.get('id'))}))
    return out, len(out)


def netease_url(sid, br=320):
    """返回 (直链, 字节数)。GD 音乐台给的是完整曲。"""
    try:
        d = http_json('%s?types=url&source=netease&id=%s&br=%d'
                      % (GD_API, urllib.parse.quote(str(sid)), br), timeout=12)
        if isinstance(d, dict):
            return https_url(d.get('url') or ''), int(d.get('size') or 0)
    except Exception:
        pass
    if br != 128:
        return netease_url(sid, 128)
    return '', 0


def netease_playlists(cat='全部', kind='hot', page=1, size=20):
    off = (page - 1) * size
    d = http_json('%s/playlist/list?cat=%s&type=%s&offset=%d&total=true&limit=%d'
                  % (WY_API, urllib.parse.quote(str(cat)), kind, off, size), _WY_HDR, timeout=12)
    arr = d.get('playlists') or []
    out = []
    for p in arr:
        pid = str(p.get('id') or '')
        if not pid:
            continue
        out.append({
            'id': pid,
            'name': p.get('name') or '',
            'cover': https_url(p.get('coverImgUrl') or ''),
            'count': int(p.get('playCount') or 0),
            'track_count': int(p.get('trackCount') or 0),
            'creator': (p.get('creator') or {}).get('nickname') or '',
            'source': 'netease',
            'type': 'playlist',
            'extra': {'playlist_id': pid},
        })
    return out, bool(d.get('more'))


def netease_playlist(pid):
    d = None
    try:
        d = http_json('%s/v6/playlist/detail?id=%s&n=1000&s=8' % (WY_API, urllib.parse.quote(str(pid))),
                      _WY_HDR, timeout=12)
    except Exception:
        d = None
    p = {}
    if isinstance(d, dict):
        p = d.get('playlist') or (d.get('result') or {}).get('playlist') or {}
    if not p.get('tracks'):
        d2 = http_json('%s/playlist/detail?id=%s' % (WY_API, urllib.parse.quote(str(pid))),
                       _WY_HDR, timeout=12)
        p = p or d2.get('playlist') or (d2.get('result') or {}).get('playlist') or {}
    return p


def _wy_tracks(p):
    out = []
    for t in (p.get('tracks') or []):
        artists = t.get('artists') or t.get('ar') or []
        album = t.get('album') or t.get('al') or {}
        out.append(song(t.get('id'), t.get('name') or '',
                        '、'.join([a.get('name', '') for a in artists if a.get('name')]),
                        album.get('name') or '', album.get('id') or '',
                        round((t.get('duration') or t.get('dt') or 0) / 1000),
                        _wy_cover(album), 'netease', {'song_id': str(t.get('id'))}))
    return out


def netease_toplists():
    """网易官方四个榜单（带封面，并发取，缓存 1 小时）"""

    def build():
        def one(item):
            pid, name = item

            def fetch():
                p = netease_playlist(pid)
                return {
                    'id': pid,
                    'name': p.get('name') or name,
                    'cover': https_url(p.get('coverImgUrl') or ''),
                    'count': int(p.get('trackCount') or 0),
                    'source': 'netease',
                    'type': 'toplist',
                    'extra': {'playlist_id': pid},
                }

            return fetch

        return [x for x in parallel([one(i) for i in WY_TOPLISTS], timeout=10) if x]

    return cached('wy_toplists', 3600, build) or []


# ------------------------------------------------------------------ #
# 搜索聚合
# ------------------------------------------------------------------ #

SEARCHERS = {'kuwo': kuwo_search, 'kugou': kugou_search, 'netease': netease_search}


def do_search(kw, source='all', page=1, size=30):
    src = str(source or 'all').lower()
    if src in SEARCHERS:
        return SEARCHERS[src](kw, page, size)
    keys = ['kuwo', 'netease', 'kugou']

    def job(k):
        def run():
            try:
                return SEARCHERS[k](kw, page, size)[0]
            except Exception:
                return []
        return run

    groups = parallel([job(k) for k in keys], timeout=10)
    seen, out = set(), []
    groups = [g or [] for g in groups]
    for i in range(max([len(g) for g in groups] + [0])):
        for g in groups:
            if i >= len(g):
                continue
            it = g[i]
            key = (norm_name(it['name']), norm_artist(it['artist']))
            if key in seen:
                continue
            seen.add(key)
            out.append(it)
    return out, len(out)


# ------------------------------------------------------------------ #
# 取流：完整音源优先 + 片段识别 + 跨源补播
# ------------------------------------------------------------------ #

PLAY_CACHE = TTLCache(limit=1500)


def classify_audio(size, duration=0):
    if not size:
        return 'unknown'
    if size == SNIPPET_BYTES or size < TRIAL_BYTES:
        return 'trial'
    if duration and size < int(duration) * 8000:
        return 'trial'
    return 'full'


def _match_score(name, artist, cand):
    a = norm_name(name)
    b = norm_name(cand.get('name'))
    if not a or not b:
        return 0
    if a == b:
        s = 6
    elif a in b or b in a:
        s = 3
    else:
        return 0
    na, nb = norm_artist(artist), norm_artist(cand.get('artist'))
    if na and nb:
        if na == nb:
            s += 5
        elif na in nb or nb in na:
            s += 3
        else:
            return 0          # 歌手对不上，多半是翻唱，不要
    return s


def _pick(cands, name, artist, need_score=8):
    scored = [( _match_score(name, artist, c), i, c) for i, c in enumerate(cands)]
    scored = [x for x in scored if x[0] >= need_score]
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [x[2] for x in scored]


def _try_url(url, duration=0):
    if not url:
        return None
    size, ctype = head_info(url)
    kind = classify_audio(size, duration)
    if size and ('text' in ctype or 'html' in ctype):
        return None
    return {'url': url, 'size': size, 'kind': kind}


def cross_source(name, artist, duration, exclude=''):
    """用 歌名+歌手 去别的源找同曲，返回第一个真正整曲的直链"""
    if not norm_name(name):
        return None
    # 1) 网易云（GD 取流基本是整曲）
    if exclude != 'netease':
        try:
            cands, _ = netease_search('%s %s' % (name, artist.split('、')[0] if artist else ''), 1, 10)
            for c in _pick(cands, name, artist)[:3]:
                u, sz = netease_url(c['id'])
                if not u:
                    continue
                if classify_audio(sz, duration) == 'full' or (not sz and head_info(u)[0] > TRIAL_BYTES):
                    return {'url': u, 'size': sz, 'kind': 'full'}
        except Exception:
            pass
    # 2) 酷我
    if exclude != 'kuwo':
        try:
            cands, _ = kuwo_search('%s %s' % (name, artist.split('、')[0] if artist else ''), 1, 10)
            for c in _pick(cands, name, artist)[:4]:
                u = kuwo_url(c['id'])
                if not u:
                    continue
                info = _try_url(u, duration or c.get('duration'))
                if info and info['kind'] == 'full':
                    return info
        except Exception:
            pass
    return None


def _short_name(name):
    """把「起风了 (旧版)-原曲：《ヤキモチ》—高桥优」这类长标题收成核心歌名"""
    s = str(name or '').strip()
    parts = re.split(r'[(（\[【《<\-—–_|/]', s)
    short = (parts[0] if parts else s).strip()
    return short if len(short) >= 2 else s


def same_source_alt(name, artist, duration, src, sid=''):
    """同一个源里换一个候选版本：第一条只给片段时，找同曲的整曲版本"""
    kws = []
    for n in (name, _short_name(name)):
        kw = '%s %s' % (n, (artist or '').split('、')[0])
        if kw not in kws:
            kws.append(kw)
    try:
        if src in ('kuwo', '') and (not src or str(sid).isdigit()):
            for kw in kws:
                cands, _ = kuwo_search(kw, 1, 10)
                for c in _pick(cands, _short_name(name), artist, need_score=8)[:5]:
                    if str(c.get('id')) == str(sid):
                        continue
                    u = kuwo_url(c['id'])
                    if not u:
                        continue
                    info = _try_url(u, duration or c.get('duration'))
                    if info and info['kind'] == 'full':
                        return info
        if src == 'kugou':
            for kw in kws:
                cands, _ = kugou_search(kw, 1, 10)
                for c in _pick(cands, _short_name(name), artist, need_score=8)[:5]:
                    if str(c.get('id')) == str(sid):
                        continue
                    info = resolve_play(c['id'], 'kugou', c.get('extra') or {},
                                        c.get('name') or '', c.get('artist') or '',
                                        c.get('duration') or 0)
                    if info and info.get('kind') == 'full':
                        return info
    except Exception:
        pass
    return None


def resolve_play(sid, source='', extra=None, name='', artist='', duration=0):
    extra = extra or {}
    src = str(source or '').lower()
    key = '%s|%s|%s|%s' % (src, sid, norm_name(name), norm_artist(artist))
    hit = PLAY_CACHE.get(key)
    if hit:
        return hit

    trial_fallback = None

    def keep(info):
        return info if info and info.get('kind') in ('full', 'unknown') else None

    if src == 'kuwo' or (not src and str(sid).isdigit()):
        u = kuwo_url(sid)
        info = _try_url(u, duration)
        if keep(info):
            PLAY_CACHE.set(key, info, 900)
            return info
        if info:
            trial_fallback = info

    if src == 'netease' or (not src and not re.fullmatch(r'[0-9A-Fa-f]{32}', str(sid)) and not str(sid).isdigit()):
        u, sz = netease_url(sid)
        info = {'url': u, 'size': sz, 'kind': classify_audio(sz, duration)} if u else None
        if keep(info):
            PLAY_CACHE.set(key, info, 900)
            return info
        if info:
            trial_fallback = trial_fallback or info

    # 片段 / 取不到 → 跨源补播
    alt = cross_source(name, artist, duration, exclude=src)
    if alt:
        PLAY_CACHE.set(key, alt, 900)
        return alt

    # 跨源也没找到 → 回本平台换一个匹配度更高的候选（同一首歌的别的版本）
    if name:
        alt = same_source_alt(name, artist, duration, src, sid)
        if alt:
            PLAY_CACHE.set(key, alt, 900)
            return alt

    if trial_fallback:
        PLAY_CACHE.set(key, trial_fallback, 300)
        return trial_fallback
    return None


# ------------------------------------------------------------------ #
# 网页播放器
# ------------------------------------------------------------------ #

INDEX_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Music DL</title>
<style>
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{margin:0;font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;background:#0e1015;color:#e9eaf2}
a{color:inherit;text-decoration:none}
.wrap{max-width:900px;margin:0 auto;padding:16px 14px 96px}
.top{position:sticky;top:0;z-index:20;background:rgba(14,16,21,.94);backdrop-filter:blur(8px);padding:10px 0 8px;margin:-16px -14px 0;padding-left:14px;padding-right:14px;border-bottom:1px solid #1d2029}
h1{font-size:17px;margin:2px 0 10px;font-weight:600;letter-spacing:.4px}
h1 b{color:#7c5cff;font-weight:700}
form{display:flex;gap:8px}
input{flex:1;padding:11px 14px;border-radius:10px;border:1px solid #262a36;background:#161922;color:#e9eaf2;font-size:15px;outline:none;min-width:0}
input:focus{border-color:#7c5cff}
button{padding:11px 16px;border-radius:10px;border:0;background:#7c5cff;color:#fff;font-size:15px;font-weight:600;white-space:nowrap}
button:active{opacity:.82}
.tabs{display:flex;gap:6px;margin:12px 0 4px;overflow-x:auto;padding-bottom:4px}
.tab{padding:7px 13px;border-radius:999px;background:#171a23;color:#9aa0b4;font-size:13px;white-space:nowrap;border:1px solid #20242f}
.tab.on{background:#7c5cff1a;color:#b9a7ff;border-color:#5c44c9}
.sec{margin:16px 0 6px;font-size:13px;color:#7f8598;display:flex;align-items:center;gap:8px}
.sec::after{content:"";flex:1;height:1px;background:#1c202a}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px}
.chip{padding:8px 13px;border-radius:9px;background:#161922;border:1px solid #20242f;font-size:13px;color:#c9cde0}
.chip:active{background:#1d2130}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:12px;margin-top:10px}
.card{background:#14171f;border-radius:12px;overflow:hidden;border:1px solid #1b1f29}
.card .cv{width:100%;aspect-ratio:1;object-fit:cover;background:#1b1f29;display:block}
.card .nm{font-size:13px;padding:8px 9px 4px;line-height:1.35;height:44px;overflow:hidden}
.card .sub{font-size:11px;color:#7b8195;padding:0 9px 9px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.row{display:flex;align-items:center;gap:11px;padding:8px 6px;border-radius:10px}
.row:active{background:#171a23}
.row img{width:46px;height:46px;border-radius:8px;object-fit:cover;background:#1b1f29;flex:none}
.rank{width:22px;text-align:center;color:#666e85;font-size:13px;flex:none}
.meta{flex:1;min-width:0}
.t1{font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.t2{font-size:12px;color:#848b9f;margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.badge{font-size:10px;padding:2px 6px;border-radius:6px;background:#232838;color:#9aa0b6;flex:none}
.hint{color:#6e7488;font-size:12px;margin:14px 0;line-height:1.6}
.player{position:fixed;left:0;right:0;bottom:0;background:#12151d;border-top:1px solid #1e2230;padding:8px 12px 10px;z-index:30}
.pinfo{display:flex;align-items:center;gap:10px;margin-bottom:6px}
.pinfo img{width:40px;height:40px;border-radius:8px;object-fit:cover;background:#1b1f29;flex:none}
.pname{font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.part{font-size:11px;color:#858b9f;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pctrl{display:flex;align-items:center;gap:8px}
.pctrl button{background:#20242f;color:#c9cde0;padding:8px 12px;font-size:13px;border-radius:8px}
.pctrl audio{flex:1;height:34px;min-width:0}
.trial{color:#ffb454}
.empty{color:#6e7488;font-size:13px;padding:26px 0;text-align:center}
</style></head>
<body>
<div class="wrap">
  <div class="top">
    <h1>Music DL · <b>分类全开</b></h1>
    <form onsubmit="return doSearch(event)">
      <input id="q" placeholder="搜歌名 / 歌手" autocomplete="off">
      <button>搜索</button>
    </form>
    <div class="tabs" id="tabs">
      <div class="tab on" data-v="cat">分类歌单</div>
      <div class="tab" data-v="rank">榜单</div>
      <div class="tab" data-v="new">最新歌单</div>
      <div class="tab" data-v="rec">每日推荐</div>
    </div>
  </div>
  <div id="view"></div>
</div>
<div class="player">
  <div class="pinfo">
    <img id="pcv" src="" alt="">
    <div class="meta"><div class="pname" id="pname">未在播放</div><div class="part" id="part"></div></div>
    <button id="ptrial" style="display:none;background:#3a2a10;color:#ffb454" onclick="next()">下一首</button>
  </div>
  <div class="pctrl">
    <button onclick="prev()">上一首</button>
    <audio id="au" controls preload="none"></audio>
    <button onclick="next()">下一首</button>
  </div>
</div>
<script>
var V=document.getElementById('view'), AU=document.getElementById('au');
var queue=[], qi=-1, curTab='cat';
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
function fmt(s){s=s||0;var m=Math.floor(s/60),x=s%60;return m+':'+(x<10?'0':'')+x}
function api(u){return fetch(u).then(function(r){return r.json()})}
function ph(){return 'data:image/svg+xml;charset=utf8,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 width=%22100%22 height=%22100%22%3E%3Crect width=%22100%22 height=%22100%22 fill=%22%231b1f29%22/%3E%3C/svg%3E'}

document.getElementById('tabs').addEventListener('click',function(e){
  var t=e.target.closest('.tab'); if(!t) return;
  [].forEach.call(document.querySelectorAll('.tab'),function(x){x.classList.remove('on')});
  t.classList.add('on'); curTab=t.dataset.v;
  if(curTab==='cat') showCats(); else if(curTab==='rank') showRanks();
  else if(curTab==='new') showNew(); else showRec();
});

function loading(t){V.innerHTML='<div class="hint">'+esc(t)+'</div>'}
function fail(e){V.innerHTML='<div class="empty">加载失败：'+esc(e)+'</div>'}

function showCats(){
  loading('正在加载分类...');
  api('/music/playlist_categories').then(function(d){
    var gs=(d.data&&d.data.groups)||[]; var h='';
    gs.forEach(function(g){
      h+='<div class="sec">'+esc(g.name)+'</div><div class="chips">';
      g.items.forEach(function(it){
        h+='<div class="chip" onclick="showCatPlaylists(\''+esc(it.cat||it.name).replace(/'/g,'')+'\')">'+esc(it.name)+'</div>';
      });
      h+='</div>';
    });
    V.innerHTML=h;
  }).catch(fail);
}

function showCatPlaylists(cat){
  loading('正在取「'+cat+'」歌单...');
  api('/music/category_playlists?cat='+encodeURIComponent(cat)+'&page=1&page_size=30').then(function(d){
    var ps=(d.data&&d.data.list)||[];
    if(!ps.length){V.innerHTML='<div class="empty">这个分类暂时没取到歌单</div>';return}
    var h='<div class="sec">'+esc(cat)+' · '+ps.length+' 个歌单</div><div class="grid">';
    ps.forEach(function(p){
      h+='<div class="card" onclick="openPlaylist(\''+p.id+'\')">'+
         '<img class="cv" src="'+(p.cover||ph())+'" loading="lazy">'+
         '<div class="nm">'+esc(p.name)+'</div>'+
         '<div class="sub">'+esc(p.track_count||0)+' 首 · '+(p.count>10000?(Math.round(p.count/10000)+'万'):(p.count||0))+' 播放</div></div>';
    });
    V.innerHTML=h+'</div>';
  }).catch(fail);
}

function showNew(){
  loading('正在取最新歌单...');
  api('/music/category_playlists?cat=%E5%85%A8%E9%83%A8&type=new&page=1&page_size=30').then(function(d){
    var ps=(d.data&&d.data.list)||[];
    var h='<div class="sec">最新歌单</div><div class="grid">';
    ps.forEach(function(p){
      h+='<div class="card" onclick="openPlaylist(\''+p.id+'\')">'+
         '<img class="cv" src="'+(p.cover||ph())+'" loading="lazy">'+
         '<div class="nm">'+esc(p.name)+'</div><div class="sub">'+esc(p.track_count||0)+' 首</div></div>';
    });
    V.innerHTML=h+'</div>';
  }).catch(fail);
}

function showRanks(){
  loading('正在取榜单...');
  api('/music/toplists').then(function(d){
    var ps=(d.data&&d.data.list)||[];
    var h='<div class="sec">全部榜单 · '+ps.length+' 个</div><div class="grid">';
    ps.forEach(function(p){
      h+='<div class="card" onclick="openRank(\''+p.id+'\',\''+p.source+'\')">'+
         '<img class="cv" src="'+(p.cover||ph())+'" loading="lazy">'+
         '<div class="nm">'+esc(p.name)+'</div><div class="sub">'+esc(p.source)+'</div></div>';
    });
    V.innerHTML=h+'</div>';
  }).catch(fail);
}

function showRec(){
  loading('正在取每日推荐...');
  api('/music/recommend').then(function(d){ renderSongs((d.data&&d.data.list)||[],'每日推荐') }).catch(fail);
}

function openRank(id,src){ loadSongs('/music/toplist?id='+encodeURIComponent(id)+'&source='+src+'&limit=100','榜单'); }
function openPlaylist(id){ loadSongs('/music/playlist?id='+encodeURIComponent(id)+'&limit=500','歌单'); }

function loadSongs(u,title){
  loading('正在加载歌曲...');
  api(u).then(function(d){
    var list=(d.data&&d.data.list)||d.list||[];
    renderSongs(list,title);
  }).catch(fail);
}

function renderSongs(list,title){
  if(!list.length){V.innerHTML='<div class="empty">没有取到歌曲</div>';return}
  queue=list;
  var h='<div class="sec">'+esc(title)+' · '+list.length+' 首</div>';
  list.forEach(function(s,i){
    h+='<div class="row" onclick="playIdx('+i+')"><div class="rank">'+(i+1)+'</div>'+
       '<img src="'+(s.cover||ph())+'" loading="lazy">'+
       '<div class="meta"><div class="t1">'+esc(s.name)+'</div>'+
       '<div class="t2">'+esc(s.artist)+' · '+fmt(s.duration)+'</div></div>'+
       '<div class="badge">'+esc(s.source)+'</div></div>';
  });
  V.innerHTML=h;
}

function doSearch(e){
  e&&e.preventDefault();
  var q=document.getElementById('q').value.trim(); if(!q) return false;
  loading('搜索中...');
  api('/music/search?q='+encodeURIComponent(q)+'&page=1&page_size=40').then(function(d){
    var list=(d.data&&d.data.list)||[];
    renderSongs(list,'搜索：'+q);
  }).catch(fail);
  return false;
}

function urlOf(s){
  return '/music/download?source='+encodeURIComponent(s.source)+'&id='+encodeURIComponent(s.id)+
    '&name='+encodeURIComponent(s.name)+'&artist='+encodeURIComponent(s.artist)+
    '&album='+encodeURIComponent(s.album||'')+'&cover='+encodeURIComponent(s.cover||'')+
    '&duration='+encodeURIComponent(s.duration||0)+
    '&stream=1&extra='+encodeURIComponent(JSON.stringify(s.extra||{}));
}

function playIdx(i){
  if(i<0||i>=queue.length) return;
  qi=i; var s=queue[i];
  document.getElementById('pname').textContent=s.name;
  document.getElementById('part').textContent=s.artist+' · '+fmt(s.duration);
  var cv=document.getElementById('pcv'); cv.src=s.cover||ph();
  AU.src=urlOf(s);
  AU.play().catch(function(){});
}
function next(){ if(queue.length) playIdx((qi+1)%queue.length) }
function prev(){ if(queue.length) playIdx((qi-1+queue.length)%queue.length) }

AU.addEventListener('error',function(){ document.getElementById('part').textContent='这首取不到音源，点下一首'; });
document.getElementById('pcv').src=ph();
AU.addEventListener('loadedmetadata',function(){
  var s=queue[qi];
  if(s && s.duration>60 && AU.duration && AU.duration<30){
    document.getElementById('part').textContent=s.artist+' · 试听片段（版权方只给 30 秒内）';
  }
});

(function boot(){
  var h=location.hash||'', m=h.match(/playlist=(\d+)/);
  var q=(new URLSearchParams(location.search)).get('q');
  if(m){ loadSongs('/music/playlist?id='+m[1]+'&limit=500','歌单'); return }
  if(q){ document.getElementById('q').value=q; doSearch(); return }
  showCats();
})();
</script>
</body></html>"""


# ------------------------------------------------------------------ #
# 业务路由
# ------------------------------------------------------------------ #

def categories_payload():
    groups = []
    flat = []
    for g in CATEGORY_GROUPS:
        items = [{'id': c, 'name': c, 'cat': c, 'group': g['id']} for c in g['items']]
        groups.append({'id': g['id'], 'name': g['name'], 'items': items})
        flat.extend(items)
    flat.append({'id': 'hot', 'name': '精选歌单', 'cat': '全部', 'type': 'hot', 'group': 'special'})
    flat.append({'id': 'new', 'name': '最新歌单', 'cat': '全部', 'type': 'new', 'group': 'special'})
    return {'groups': groups, 'list': flat, 'total': len(flat)}


def do_category_playlists(q):
    cat = q.get('cat') or q.get('category') or q.get('id') or '全部'
    kind = q.get('type') or 'hot'
    if kind not in ('hot', 'new'):
        kind = 'hot'
    page = max(1, int(q.get('page') or 1))
    size = min(max(int(q.get('page_size') or q.get('limit') or 30), 1), 60)
    key = 'catpl|%s|%s|%s|%s' % (cat, kind, page, size)

    def run():
        lst, more = netease_playlists(cat, kind, page, size)
        return {'list': lst, 'more': more}

    d = cached(key, 900, run) or {'list': [], 'more': False}
    return d['list'], d['more']


def do_toplists():
    def run():
        out = []
        try:
            out.extend(netease_toplists())
        except Exception:
            pass
        try:
            out.extend(kugou_ranks())
        except Exception:
            pass
        return out

    return cached('toplists_all', 1800, run) or []


def do_recommend(limit=20):
    def run():
        p = netease_playlist('3778678')
        tracks = _wy_tracks(p)
        if tracks:
            return tracks
        # 兜底：酷狗 TOP500
        return kugou_rank_songs('8888', 1, max(limit, 20))

    x = cached('recommend', 600, run) or []
    return x[:limit]


def tracks_of_playlist(pid):
    def run():
        p = netease_playlist(pid)
        return {
            'name': p.get('name') or '',
            'cover': https_url(p.get('coverImgUrl') or ''),
            'count': int(p.get('trackCount') or 0),
            'list': _wy_tracks(p),
        }

    return cached('pl|%s' % pid, 900, run) or {'name': '', 'cover': '', 'count': 0, 'list': []}


# ------------------------------------------------------------------ #
# HTTP 服务
# ------------------------------------------------------------------ #

def send_json(h, obj, code=200):
    body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
    h.send_response(code)
    h.send_header('Content-Type', 'application/json; charset=utf-8')
    h.send_header('Content-Length', str(len(body)))
    h.send_header('Access-Control-Allow-Origin', '*')
    h.send_header('Cache-Control', 'no-store')
    h.end_headers()
    if h.command != 'HEAD':
        h.wfile.write(body)


def send_html(h, text, code=200):
    body = text.encode('utf-8')
    h.send_response(code)
    h.send_header('Content-Type', 'text/html; charset=utf-8')
    h.send_header('Content-Length', str(len(body)))
    h.end_headers()
    if h.command != 'HEAD':
        h.wfile.write(body)


def mime_of(url, ctype=''):
    c = (ctype or '').lower()
    if 'audio' in c or 'video' in c:
        return ctype
    ext = re.sub(r'[?#].*$', '', url or '').rsplit('.', 1)[-1].lower()
    return {'mp3': 'audio/mpeg', 'flac': 'audio/flac', 'm4a': 'audio/mp4',
            'aac': 'audio/aac', 'ogg': 'audio/ogg', 'wav': 'audio/wav',
            'mp4': 'video/mp4'}.get(ext, 'audio/mpeg')


def safe_filename(name):
    return re.sub(r'[\\/:*?"<>|\r\n]', '_', str(name or 'music'))[:120]


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version = 'music-dl/' + VERSION

    def log_message(self, fmt, *args):  # 静音默认日志
        pass

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Headers', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET,POST,HEAD,OPTIONS')
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            self.route()
        except BrokenPipeError:
            pass
        except ConnectionResetError:
            pass
        except Exception as e:  # noqa: BLE001
            try:
                send_json(self, {'code': 500, 'msg': str(e)}, 500)
            except Exception:
                pass

    # ---------------- 路由 ----------------

    def route(self):
        u = urllib.parse.urlsplit(self.path)
        path = u.path
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query, keep_blank_values=True).items()}

        if path in ('/music/healthz', '/healthz'):
            return send_json(self, {
                'status': 'ok', 'ok': True, 'runtime': 'python', 'version': VERSION,
                'api': 'json', 'toplist': True, 'categories': True,
                'uptime': int(time.time() - START_TS),
            })

        if path in ('/music', '/music/', '/', '/index.html'):
            return send_html(self, INDEX_HTML)

        if path == '/music/selftest':
            return send_json(self, run_selftest())

        if path == '/music/search':
            kw = (q.get('q') or q.get('keyword') or q.get('w') or q.get('name') or '').strip()
            if not kw:
                return send_json(self, {'code': 400, 'msg': 'missing q'}, 400)
            page = max(1, int(q.get('page') or 1))
            size = min(max(int(q.get('page_size') or q.get('limit') or 30), 1), 100)
            lst, total = do_search(kw, q.get('source') or 'all', page, size)
            return send_json(self, {'code': 200, 'msg': 'ok',
                                    'data': {'total': total, 'page': page, 'page_size': size,
                                             'list': lst, 'songs': lst},
                                    'list': lst})

        if path in ('/music/download', '/music/play'):
            return self.download(q)

        if path == '/music/toplists':
            lst = do_toplists()
            return send_json(self, {'code': 200, 'msg': 'ok',
                                    'data': {'list': lst, 'total': len(lst)}, 'list': lst})

        if path == '/music/playlist_categories':
            d = categories_payload()
            return send_json(self, {'code': 200, 'msg': 'ok',
                                    'data': d, 'list': d['list'], 'groups': d['groups']})

        if path in ('/music/category_playlists', '/music/user_playlists'):
            try:
                lst, more = do_category_playlists(q)
            except Exception as e:  # noqa: BLE001
                return send_json(self, {'code': 500, 'msg': str(e)}, 500)
            return send_json(self, {'code': 200, 'msg': 'ok',
                                    'data': {'list': lst, 'playlists': lst, 'total': len(lst),
                                             'has_more': more},
                                    'list': lst})

        if path == '/music/toplist':
            sid = str(q.get('id') or '').strip()
            src = str(q.get('source') or '').strip().lower()
            page = max(1, int(q.get('page') or 1))
            size = min(max(int(q.get('limit') or q.get('page_size') or 30), 1), 200)
            if not sid:
                return send_json(self, {'code': 400, 'msg': 'missing id'}, 400)
            is_wy = (src == 'netease') or (not src and len(sid) > 7)
            if is_wy:
                info = tracks_of_playlist(sid)
                name = info['name']
                lst = info['list'][(page - 1) * size: page * size]
            else:
                name = ''
                lst = kugou_rank_songs(sid, page, size)
            return send_json(self, {'code': 200, 'msg': 'ok', 'name': name,
                                    'data': {'total': len(lst), 'page': page, 'page_size': size,
                                             'list': lst, 'songs': lst},
                                    'list': lst})

        if path == '/music/playlist':
            pid = str(q.get('id') or '').strip()
            if not pid:
                return send_json(self, {'code': 400, 'msg': 'missing id'}, 400)
            page = max(1, int(q.get('page') or 1))
            size = min(max(int(q.get('limit') or q.get('page_size') or 500), 1), 1000)
            info = tracks_of_playlist(pid)
            lst = info['list'][(page - 1) * size: page * size]
            return send_json(self, {'code': 200, 'msg': 'ok', 'name': info['name'],
                                    'cover': info['cover'],
                                    'data': {'total': info['count'] or len(info['list']),
                                             'page': page, 'page_size': size,
                                             'list': lst, 'songs': lst},
                                    'list': lst})

        if path == '/music/recommend':
            limit = min(max(int(q.get('limit') or 20), 1), 100)
            lst = do_recommend(limit)
            return send_json(self, {'code': 200, 'msg': 'ok',
                                    'data': {'list': lst, 'total': len(lst)}, 'list': lst})

        if path in ('/music/my_collections', '/music/local_music', '/music/collection'):
            return send_json(self, {'code': 200, 'msg': 'ok',
                                    'data': {'list': [], 'total': 0}, 'list': []})

        return send_json(self, {'code': 404, 'msg': 'not found', 'path': path}, 404)

    # ---------------- 播放 / 下载 ----------------

    def download(self, q):
        sid = str(q.get('id') or '').strip()
        if not sid:
            return send_json(self, {'code': 400, 'msg': 'missing id'}, 400)

        extra = {}
        if q.get('extra'):
            try:
                extra = json.loads(q['extra']) if isinstance(q['extra'], str) else q['extra']
            except Exception:
                extra = {}

        name, artist = q.get('name') or '', q.get('artist') or ''
        duration = 0
        try:
            duration = int(q.get('duration') or extra.get('duration') or 0)
        except Exception:
            duration = 0

        info = resolve_play(sid, q.get('source') or '', extra, name, artist, duration)
        if not info or not info.get('url'):
            return send_json(self, {'code': 502, 'msg': '无可用播放地址（源方限制）',
                                    'source': q.get('source'), 'id': sid}, 502)

        url = info['url']
        trial = info.get('kind') == 'trial'
        want_stream = str(q.get('stream') or '') == '1'

        if not want_stream:
            ext = re.sub(r'[?#].*$', '', url).rsplit('.', 1)[-1].lower()
            ext = ext if ext in ('mp3', 'flac', 'm4a', 'aac', 'ogg', 'wav') else 'mp3'
            fn = safe_filename((artist + ' - ' if artist else '') + (name or 'music') + '.' + ext)
            self.send_response(302)
            self.send_header('Location', url)
            self.send_header('Content-Disposition', "attachment; filename*=UTF-8''" +
                             urllib.parse.quote(fn))
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return

        hdrs = {'User-Agent': UA_PC, 'Referer': 'https://www.kuwo.cn/', 'Accept': '*/*'}
        rng = self.headers.get('Range')
        if rng:
            hdrs['Range'] = rng
        try:
            resp = http_open(url, hdrs, 20)
        except urllib.error.HTTPError as e:
            return send_json(self, {'code': 502, 'msg': 'upstream %s' % e.code}, 502)
        except Exception as e:  # noqa: BLE001
            return send_json(self, {'code': 502, 'msg': str(e)}, 502)

        with resp:
            status = getattr(resp, 'status', 200) or 200
            ctype = resp.headers.get('Content-Type') or mime_of(url)
            clen = resp.headers.get('Content-Length')
            crange = resp.headers.get('Content-Range')

            self.send_response(status)
            self.send_header('Content-Type', mime_of(url, ctype))
            if clen:
                self.send_header('Content-Length', clen)
            if crange:
                self.send_header('Content-Range', crange)
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Cache-Control', 'no-store')
            if trial:
                self.send_header('X-Trial', '1')
            self.end_headers()

            if self.command == 'HEAD':
                return
            try:
                while True:
                    chunk = resp.read(64 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            except (BrokenPipeError, ConnectionResetError):
                return
            except Exception:
                return


# ------------------------------------------------------------------ #
# 自检
# ------------------------------------------------------------------ #

START_TS = time.time()


def run_selftest():
    checks = []

    def add(name, ok, detail=''):
        checks.append({'item': name, 'ok': bool(ok), 'detail': str(detail)[:160]})

    # 1 酷我搜索
    try:
        lst, total = kuwo_search('告白气球', 1, 3)
        add('酷我搜索', len(lst) > 0, '%d 条 / total=%s' % (len(lst), total))
    except Exception as e:  # noqa: BLE001
        add('酷我搜索', False, e)

    # 2 网易搜索
    try:
        lst, _ = netease_search('Lemon', 1, 3)
        add('网易搜索', len(lst) > 0, lst[0]['name'] if lst else '')
    except Exception as e:  # noqa: BLE001
        add('网易搜索', False, e)

    # 3 酷狗搜索
    try:
        lst, _ = kugou_search('告白气球', 1, 3)
        add('酷狗搜索', len(lst) > 0, '%d 条' % len(lst))
    except Exception as e:  # noqa: BLE001
        add('酷狗搜索', False, e)

    # 4 分类
    try:
        d = categories_payload()
        add('分类结构', d['total'] >= 50, '%d 个分类 / %d 组' % (d['total'], len(d['groups'])))
    except Exception as e:  # noqa: BLE001
        add('分类结构', False, e)

    # 5 分类歌单
    try:
        pl, _ = do_category_playlists({'cat': '华语', 'page': '1', 'page_size': '5'})
        add('分类歌单', len(pl) > 0, '%d 个歌单' % len(pl))
    except Exception as e:  # noqa: BLE001
        add('分类歌单', False, e)

    # 6 榜单
    try:
        tl = do_toplists()
        kk = [x for x in tl if x['source'] == 'kugou']
        add('榜单列表', len(tl) >= 10, '共 %d 个（酷狗 %d）' % (len(tl), len(kk)))
    except Exception as e:  # noqa: BLE001
        add('榜单列表', False, e)

    # 7 榜单歌曲
    try:
        s = kugou_rank_songs('8888', 1, 5)
        add('榜单取歌', len(s) > 0, '%d 首' % len(s))
    except Exception as e:  # noqa: BLE001
        add('榜单取歌', False, e)

    # 8 歌单详情
    try:
        info = tracks_of_playlist('3778678')
        add('歌单取歌', len(info['list']) > 0, '%s · %d 首' % (info['name'], len(info['list'])))
    except Exception as e:  # noqa: BLE001
        add('歌单取歌', False, e)

    # 9 完整音源（网易）
    try:
        u, sz = netease_url('536622304')
        add('完整音源', bool(u) and sz > 500000, '%d 字节' % sz)
    except Exception as e:  # noqa: BLE001
        add('完整音源', False, e)

    # 10 取流可用
    try:
        info = resolve_play('536622304', 'netease', {}, 'Lemon', '米津玄師', 256)
        add('取流可用', bool(info and info.get('url')), (info or {}).get('kind', ''))
    except Exception as e:  # noqa: BLE001
        add('取流可用', False, e)

    ok = sum(1 for c in checks if c['ok'])
    return {'code': 200, 'ok': ok == len(checks), 'passed': ok, 'total': len(checks),
            'version': VERSION, 'checks': checks}


# ------------------------------------------------------------------ #
# 启动
# ------------------------------------------------------------------ #

def arg_value(names, default):
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        for n in names:
            if a == n and i + 1 < len(argv) and not argv[i + 1].startswith('--'):
                return argv[i + 1]
            if a.startswith(n + '='):
                return a[len(n) + 1:]
    return default


def probe_health(port):
    try:
        raw = http_bytes('http://127.0.0.1:%d/music/healthz' % port, None, timeout=2.5)
        d = _loads(raw.decode('utf-8', 'ignore'))
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def main():
    port = int(arg_value(['--port', '-p'], os.environ.get('PORT') or 37777) or 37777)
    host = arg_value(['--host', '-h'], os.environ.get('HOST') or '0.0.0.0')

    print('[boot] music-dl (python) %s  runtime=python%s' % (VERSION, sys.version.split()[0][:4]))
    print('[boot] 目标端口=%d  host=%s' % (port, host))

    try:
        httpd = ThreadingHTTPServer((host, port), Handler)
    except OSError as e:
        got = probe_health(port)
        if got and got.get('ok'):
            print('[boot] 端口 %d 上已经有 music-dl 在跑（runtime=%s version=%s）'
                  % (port, got.get('runtime'), got.get('version')))
            print('[boot] 本进程不再重复启动，壳会探到已有的那个服务。')
            return 0
        print('[boot] 端口 %d 绑定失败：%s' % (port, e))
        print('[boot] 说明这个端口被别的程序占了。处理办法任选其一:')
        print('[boot]   1) 壳的服务列表里把旧的音乐插件停掉，再启动本插件')
        print('[boot]   2) 换端口: --port 37790，plugin.json 里 params/healthCheck.port 一起改')
        print('[boot]   3) 手动查是谁占的: netstat -lntp | grep %d' % port)
        return 2

    httpd.daemon_threads = True
    httpd.allow_reuse_address = True
    print('Web started at http://localhost:%d/music' % port)
    print('[boot] healthz: http://127.0.0.1:%d/music/healthz' % port)
    print('[boot] 就绪，监听 %s:%d' % (host, port))

    try:
        httpd.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        print('[boot] 收到中断，正在关闭服务并释放端口…')
    finally:
        try:
            httpd.server_close()
        except Exception:
            pass
    return 0


# ------------------------------------------------------------------ #
# 壳 / TVBox 蜘蛛接口层（v2.0.0）
#   壳按「模块 + Spider 类」的方式加载本文件，这里把音乐能力包成蜘蛛接口
#   仍支持直接 python3 music_dl.py 跑 HTTP 服务（两种用法同一份文件）
# ------------------------------------------------------------------ #

SPIDER_VERSION = '3.0.1'

# 分类骨架：与壳上展示的 16 项一一对应
CLASS_DEFS = [
    ('jx', '精选'),
    ('daily', '每日推荐'),
    ('mine', '我的歌单'),
    ('rank', '排行榜'),
    ('localpl', '本地歌单'),
    ('local', '本地音乐'),
    ('netease', '网易云'),
    ('qq', 'QQ'),
    ('kugou', '酷狗'),
    ('kuwo', '酷我'),
    ('migu', '咪咕'),
    ('qianqian', '千千'),
    ('joox', 'JOOX'),
    ('soda', '汽水'),
    ('apple', 'Apple'),
    ('diag', '服务自检'),
]

CLASS_IDS = [c[0] for c in CLASS_DEFS]
CLASS_NAME = dict(CLASS_DEFS)

_ALIAS = {}


def _alias(canon, *keys):
    for k in keys:
        _ALIAS[str(k).strip().lower()] = canon


_alias('jx', '精选', '推荐', 'featured', 'recommend', 'home', 'index', '0')
_alias('daily', '每日推荐', '每日', '日推', 'daily', 'everyday')
_alias('mine', '我的歌单', '我的', '收藏', 'mine', 'my', 'favorite', 'favorites')
_alias('rank', '排行榜', '榜单', '排行', 'rank', 'ranks', 'toplist', 'top')
_alias('localpl', '本地歌单', 'localpl', 'localplaylist')
_alias('local', '本地音乐', '本地', 'local', 'localmusic')
_alias('netease', '网易云', '网易', 'netease', 'wy', 'wyy', '163')
_alias('qq', 'qq', 'qq音乐', 'qqmusic', 'tencent')
_alias('kugou', '酷狗', 'kugou', 'kg')
_alias('kuwo', '酷我', 'kuwo', 'kw')
_alias('migu', '咪咕', 'migu', 'mg')
_alias('qianqian', '千千', '千千音乐', 'qianqian', 'taihe', 'baidu')
_alias('joox', 'joox', 'jOOX')
_alias('soda', '汽水', '汽水音乐', 'soda', 'qishui', 'douyin', '抖音')
_alias('apple', 'apple', 'apple music', '苹果', 'itunes')
_alias('diag', '服务自检', '自检', 'diag', 'selftest', 'test', 'check')

QQ_TOPLIST_API = 'https://u.y.qq.com/cgi-bin/musicu.fcg'
QQ_SONG_API = ('https://c.y.qq.com/v8/fcg-bin/fcg_v8_toplist_cp.fcg'
               '?topid=%s&format=json&page=detail&tpl=3&type=top&platform=yqq.json'
               '&song_begin=%d&song_num=%d')
QQ_COVER = 'https://y.gtimg.cn/music/photo_new/T002R300x300M000%s.jpg'
APPLE_RSS = 'https://rss.applemarketingtools.com/api/v2/%s/music/most-played/%d/songs.json'
APPLE_SEARCH = ('https://itunes.apple.com/search?term=%s&media=music&entity=song'
                '&limit=%d&country=%s')
MIGU_SEARCH = ('https://m.music.migu.cn/migu/remoting/scr_search_tag'
               '?keyword=%s&type=2&pgc=1&rows=%d')
JOOX_SEARCH = ('https://api-jooxtt-pc.joox.com/search?country=hk&lang=zh_cn'
               '&search_input=%s')

_HDR_QQ = {'Referer': 'https://y.qq.com/'}


# ---------------------------------------------------------------- #
# 通用小工具
# ---------------------------------------------------------------- #

def _q(v):
    return urllib.parse.quote(str(v or ''), safe='')


def _uq(v):
    try:
        return urllib.parse.unquote(str(v or ''))
    except Exception:
        return str(v or '')


def _post_json(url, obj, headers=None, timeout=12):
    h = {'Content-Type': 'application/json'}
    h.update(headers or {})
    r = http_open(url, h, timeout, 'POST', json.dumps(obj).encode('utf-8'))
    raw = r.read()
    raw = _decompress(raw, r.headers.get('Content-Encoding')) or raw
    return _loads(raw.decode('utf-8', 'ignore'))


def _song_cover(mid):
    return QQ_COVER % mid if mid else ''


# ---------------------------------------------------------------- #
# QQ 音乐
# ---------------------------------------------------------------- #

def qq_toplists():
    def build():
        d = _post_json(QQ_TOPLIST_API, {
            'comm': {'ct': 24, 'cv': 0},
            'topList': {'module': 'musicToplist.ToplistInfoServer',
                        'method': 'GetAll', 'param': {}},
        }, _HDR_QQ, timeout=10)
        out = []
        for grp in (((d or {}).get('topList') or {}).get('data') or {}).get('group') or []:
            for t in grp.get('toplist') or []:
                tid = str(t.get('topId') or '')
                if not tid:
                    continue
                out.append({
                    'id': tid,
                    'name': strip_tags(t.get('title') or ''),
                    'cover': https_url(t.get('frontPicUrl') or t.get('headPicUrl') or ''),
                    'count': int(t.get('totalNum') or 0),
                    'source': 'qq',
                    'type': 'toplist',
                    'extra': {'topid': tid},
                })
        return out

    return cached('qq_toplists', 3600, build) or []


def qq_rank_songs(topid, page=1, size=30):
    begin = max(0, (int(page or 1) - 1) * int(size or 30))
    d = http_json(QQ_SONG_API % (_q(topid), begin, int(size or 30)), _HDR_QQ, timeout=12)
    out = []
    for it in (d.get('songlist') or []):
        s = it.get('data') or {}
        mid = str(s.get('songmid') or it.get('songmid') or '')
        name = s.get('songname') or s.get('name') or ''
        singers = s.get('singer') or []
        artist = '、'.join([x.get('name') or '' for x in singers if x.get('name')])
        album = s.get('albumname') or (s.get('album') or {}).get('name') or ''
        album_mid = s.get('albummid') or (s.get('album') or {}).get('mid') or ''
        if mid and name:
            out.append(song(mid, name, artist, album, album_mid,
                            int(s.get('interval') or 0),
                            _song_cover(album_mid), 'qq', {'songmid': mid}))
    return out


def qq_search(kw, page=1, size=30):
    d = http_json('https://c.y.qq.com/splcloud/fcgi-bin/smartbox_new.fcg'
                  '?key=%s&format=json&inCharset=utf8&outCharset=utf-8' % _q(kw),
                  _HDR_QQ, timeout=10)
    arr = ((((d or {}).get('data') or {}).get('song') or {}).get('itemlist')) or []
    out = []
    for s in arr[:int(size or 30)]:
        mid = str(s.get('mid') or '')
        if not mid:
            continue
        out.append(song(mid, s.get('name') or '', s.get('singer') or '',
                        '', '', 0, '', 'qq', {'songmid': mid}))
    return out, len(out)


# ---------------------------------------------------------------- #
# Apple Music（公开榜单 / 搜索，播放走整曲匹配）
# ---------------------------------------------------------------- #

def apple_chart(cc='cn', n=50):
    cc = str(cc or 'cn').lower()

    def build():
        d = http_json(APPLE_RSS % (cc, int(n)), timeout=12)
        out = []
        for r in (((d or {}).get('feed') or {}).get('results') or []):
            art = str(r.get('artworkUrl100') or '')
            if not art:
                art = str((r.get('artwork') or {}).get('url') or '')
            art = art.replace('100x100', '300x300')
            out.append(song(str(r.get('id') or ''), r.get('name') or '',
                            r.get('artistName') or '', r.get('albumName') or '',
                            '', 0, art, 'apple', {}))
        return [x for x in out if x['name']]

    return cached('apple|%s|%d' % (cc, int(n)), 3600, build) or []


def apple_search(kw, page=1, size=30, cc='cn'):
    d = http_json(APPLE_SEARCH % (_q(kw), int(size or 30), str(cc or 'cn')), timeout=12)
    out = []
    for r in (d.get('results') or []):
        art = str(r.get('artworkUrl100') or '').replace('100x100', '300x300')
        out.append(song(str(r.get('trackId') or ''), r.get('trackName') or '',
                        r.get('artistName') or '', r.get('collectionName') or '',
                        '', round(int(r.get('trackTimeMillis') or 0) / 1000), art,
                        'apple', {'preview': r.get('previewUrl') or ''}))
    return out, len(out)


# ---------------------------------------------------------------- #
# 咪咕 / 千千 / JOOX / 汽水（按平台接口尽力取，取不到就跨源兜底）
# ---------------------------------------------------------------- #

def migu_search(kw, page=1, size=30):
    d = http_json(MIGU_SEARCH % (_q(kw), int(size or 30)), timeout=10)
    out = []
    for s in (d.get('musics') or d.get('songs') or []):
        rid = str(s.get('id') or s.get('copyrightId') or s.get('songId') or '')
        if not rid:
            continue
        out.append(song(rid, s.get('songName') or s.get('name') or '',
                        s.get('singerName') or s.get('singer') or '',
                        s.get('albumName') or '',
                        '', int(s.get('duration') or 0) // 1000 if int(s.get('duration') or 0) > 1000 else int(s.get('duration') or 0),
                        s.get('cover') or s.get('picL') or '', 'migu', {}))
    return out, len(out)


def joox_search(kw, page=1, size=30):
    d = http_json(JOOX_SEARCH % _q(kw), timeout=10)
    out = []
    arr = ((d.get('songs') or {}).get('data') or d.get('data') or {}).get('songs') if isinstance(d.get('songs') or d.get('data'), dict) else None
    for s in (arr or []):
        rid = str(s.get('song_id') or s.get('id') or '')
        if not rid:
            continue
        artists = s.get('artists') or []
        out.append(song(rid, s.get('name') or s.get('song_name') or '',
                        '、'.join([a.get('name', '') for a in artists if a.get('name')]),
                        '', '', int(s.get('duration') or 0) // 1000,
                        '', 'joox', {}))
    return out, len(out)


def _kw_fallback(kw, size=30):
    """平台接口不可用时，用全网聚合取同名热歌兜底，保证分类页不空白"""
    try:
        lst, _ = do_search(kw or '热歌', 'all', 1, size)
        return lst
    except Exception:
        return []


# ---------------------------------------------------------------- #
# 歌单/榜单 → 曲目
# ---------------------------------------------------------------- #

def _coll_tracks(source, cid, max_page=3, size=100):
    source = str(source or '').lower()
    out = []
    if source == 'netease':
        info = tracks_of_playlist(cid)
        return info.get('list') or []
    if source == 'kugou':
        for p in range(1, max_page + 1):
            try:
                lst = kugou_rank_songs(cid, p, size)
            except Exception:
                break
            if not lst:
                break
            out.extend(lst)
            if len(lst) < size:
                break
        return out
    if source == 'qq':
        for p in range(1, max_page + 1):
            try:
                lst = qq_rank_songs(cid, p, size)
            except Exception:
                break
            if not lst:
                break
            out.extend(lst)
            if len(lst) < size:
                break
        return out
    return out


# ---------------------------------------------------------------- #
# 条目编码：壳只认字符串 id，这里把 源/曲号/歌名/歌手 全塞进去
# ---------------------------------------------------------------- #

def _song_ref(it):
    return 's|%s|%s|%s|%s|%s|%s' % (
        it.get('source') or '', it.get('id') or '', int(it.get('duration') or 0),
        _q(it.get('name')), _q(it.get('artist')), _q(it.get('cover')))


def _coll_ref(it):
    return 'p|%s|%s|%s|%s' % (
        it.get('source') or '', it.get('id') or '',
        _q(it.get('name')), _q(it.get('cover')))


def _parse_ref(ref):
    parts = str(ref or '').split('|')
    return parts[0] if parts else '', parts[1:]


def _item_out(it):
    """把内部条目转成同时兼容 vod_* 与音乐字段的结构"""
    if not it:
        return None
    typ = it.get('type') or 'song'
    is_coll = typ in ('playlist', 'toplist')
    vid = _coll_ref(it) if is_coll else _song_ref(it)
    name = it.get('name') or ''
    artist = it.get('artist') or ''
    cover = it.get('cover') or ''
    remarks = artist
    if not remarks:
        if typ == 'playlist':
            remarks = '歌单 · %s 首' % (it.get('track_count') or it.get('count') or 0)
        elif typ == 'toplist':
            remarks = '榜单 · %s 首' % (it.get('count') or 0)
    out = {
        'vod_id': vid,
        'vod_name': name,
        'vod_pic': cover,
        'vod_remarks': remarks,
        'vod_actor': artist,
        'vod_director': artist,
        'type_name': CLASS_NAME.get(it.get('source'), it.get('source') or ''),
        # 音乐类壳字段
        'id': vid,
        'name': name,
        'artist': artist,
        'cover': cover,
        'duration': int(it.get('duration') or 0),
        'type': typ,
        'source': it.get('source') or '',
        'extra': it.get('extra') or {},
    }
    if it.get('count'):
        out['count'] = it.get('count')
    return out


def _items_out(lst):
    return [x for x in (_item_out(i) for i in (lst or [])) if x]


# ---------------------------------------------------------------- #
# 各分类取数
# ---------------------------------------------------------------- #

def _cat_jx(pg, size=30):
    out = []
    pls = []
    try:
        pls = do_toplists()
    except Exception:
        pls = []
    if pg <= 1:
        out.extend(pls[:8])
        try:
            out.extend(do_recommend(24))
        except Exception:
            pass
    else:
        out.extend(pls[(pg - 1) * 12: pg * 12])
        try:
            out.extend(do_search('热歌', 'all', pg, size)[0])
        except Exception:
            pass
    return out, 99


def _cat_daily(pg):
    try:
        pool = do_recommend(120)
    except Exception:
        pool = []
    if not pool:
        pool = _kw_fallback('每日推荐', 60)
    if not pool:
        return [], 1
    day = int(time.strftime('%j'))
    size = 30
    step = max(1, len(pool) // size)
    start = (day * step) % len(pool)
    out = pool[start:] + pool[:start]
    return out[:size], 1


def _cat_rank(pg, extend):
    plat = str((extend or {}).get('plat') or 'all').lower()
    try:
        lst = do_toplists()
    except Exception:
        lst = []
    if plat not in ('all', '', 'none'):
        lst = [x for x in lst if str(x.get('source')).lower() == plat]
    return lst, 1


def _cat_netease(pg, extend):
    cat = (extend or {}).get('cat') or (extend or {}).get('class') or '全部'
    try:
        lst, more = do_category_playlists({'cat': cat, 'page': pg, 'page_size': 30})
    except Exception:
        lst, more = [], False
    if not lst and pg == 1:
        lst = _kw_fallback(cat if cat != '全部' else '热歌', 30)
    return lst, (pg + 1 if more else pg)


def _cat_qq(pg):
    try:
        lst = qq_toplists()
    except Exception:
        lst = []
    if not lst:
        return _kw_fallback('热歌', 30), 1
    return lst, 1


def _cat_kugou(pg):
    try:
        lst = kugou_ranks()
    except Exception:
        lst = []
    if not lst:
        return _kw_fallback('酷狗热歌', 30), 1
    return lst, 1


def _cat_kuwo(pg):
    try:
        lst, _ = do_search('热歌', 'kuwo', pg, 30)
    except Exception:
        lst = []
    if not lst:
        lst = _kw_fallback('酷我热歌', 30)
    return lst, 99


def _cat_apple(pg, extend):
    cc = (extend or {}).get('cc') or (extend or {}).get('area') or 'cn'
    try:
        lst = apple_chart(cc, 50)
    except Exception:
        lst = []
    if not lst:
        lst = _kw_fallback('apple music', 30)
    return lst, 1


def _cat_migu(pg):
    try:
        lst, _ = migu_search('热歌', pg, 30)
    except Exception:
        lst = []
    if not lst:
        lst = _kw_fallback('咪咕热歌', 30)
    return lst, 1


def _cat_qianqian(pg):
    # 千千（原百度音乐）公开接口已关闭签名，这里走聚合热歌兜底
    return _kw_fallback('千千音乐热歌', 30), 1


def _cat_joox(pg):
    try:
        lst, _ = joox_search('热歌', pg, 30)
    except Exception:
        lst = []
    if not lst:
        lst = _kw_fallback('joox 热歌', 30)
    return lst, 1


def _cat_soda(pg):
    # 汽水音乐无公开接口，取抖音/汽水向热歌同源结果
    lst = _kw_fallback('抖音热歌', 30)
    return lst, 1


def _cat_diag():
    try:
        rep = run_selftest()
    except Exception as e:
        rep = {'checks': [{'name': '自检异常', 'ok': False, 'detail': str(e)}], 'ok': False}
    out = []
    for c in rep.get('checks') or []:
        out.append(song('diag|%s' % (c.get('item') or c.get('name')),
                        ('✔ ' if c.get('ok') else '✘ ') + str(c.get('item') or c.get('name')),
                        str(c.get('detail') or ''), '', '', 0, '', 'diag', {}))
    out.append(song('diag|version', '✔ 服务自检', '版本 %s · %s' % (VERSION, SPIDER_VERSION),
                    '', '', 0, '', 'diag', {}))
    return out, 1


def _route(tid):
    t = str(tid or '').strip().lower()
    sub = ''
    for sep in (':', '#'):
        if sep in t:
            head, _, tail = t.partition(sep)
            if head in _ALIAS or head in CLASS_IDS:
                t, sub = head, tail.strip()
            break
    canon = _ALIAS.get(t) or (t if t in CLASS_IDS else 'jx')
    return canon, sub


def _filters_json():
    cats = [{'n': '全部', 'v': '全部'}]
    for g in CATEGORY_GROUPS:
        for c in g['items']:
            cats.append({'n': '%s·%s' % (g['name'], c), 'v': c})
    return {
        'jx': [],
        'daily': [],
        'rank': [{'key': 'plat', 'name': '平台', 'value': [
            {'n': '全部', 'v': 'all'},
            {'n': '网易云', 'v': 'netease'},
            {'n': '酷狗', 'v': 'kugou'},
            {'n': 'QQ音乐', 'v': 'qq'},
        ]}],
        'netease': [{'key': 'cat', 'name': '分类', 'value': cats}],
        'apple': [{'key': 'cc', 'name': '地区', 'value': [
            {'n': '中国', 'v': 'cn'}, {'n': '美国', 'v': 'us'},
            {'n': '日本', 'v': 'jp'}, {'n': '香港', 'v': 'hk'},
        ]}],
    }


# ---------------------------------------------------------------- #
# 蜘蛛本体
# ---------------------------------------------------------------- #

class Spider(object):
    """壳加载入口：模块里必须有 Spider 类"""

    def __init__(self):
        self.extend = ''
        self.inited = False

    # ---------------- 生命周期 ----------------

    def init(self, extend=''):
        self.extend = extend if isinstance(extend, str) else json.dumps(extend)
        self.inited = True
        return None

    def destroy(self):
        return None

    def manualVideoCheck(self):
        return False

    def action(self, action=''):
        return ''

    def getName(self):
        return 'Zaka 音乐'

    def getVersion(self):
        return SPIDER_VERSION

    # ---------------- 首页 ----------------

    def homeContent(self, filter=True):
        try:
            lst, _ = _cat_jx(1)
        except Exception:
            lst = []
        return {
            'class': [{'type_id': i, 'type_name': n} for i, n in CLASS_DEFS],
            'filters': _filters_json(),
            'list': _items_out(lst),
        }

    def homeVideoContent(self):
        try:
            lst = do_recommend(20)
        except Exception:
            lst = []
        return {'list': _items_out(lst)}

    # ---------------- 分类 ----------------

    def categoryContent(self, tid, pg, filter=None, extend=None):
        pg = int(pg or 1)
        extend = extend if isinstance(extend, dict) else {}
        if not extend and isinstance(filter, dict):
            extend = filter
        canon, sub = _route(tid)
        if sub and canon == 'netease' and not extend.get('cat'):
            extend = dict(extend, cat=sub)
        if sub and canon == 'apple' and not extend.get('cc'):
            extend = dict(extend, cc=sub)

        try:
            if canon == 'jx':
                lst, pagecount = _cat_jx(pg)
            elif canon == 'daily':
                lst, pagecount = _cat_daily(pg)
            elif canon == 'rank':
                lst, pagecount = _cat_rank(pg, extend)
            elif canon == 'netease':
                lst, pagecount = _cat_netease(pg, extend)
            elif canon == 'qq':
                lst, pagecount = _cat_qq(pg)
            elif canon == 'kugou':
                lst, pagecount = _cat_kugou(pg)
            elif canon == 'kuwo':
                lst, pagecount = _cat_kuwo(pg)
            elif canon == 'apple':
                lst, pagecount = _cat_apple(pg, extend)
            elif canon == 'migu':
                lst, pagecount = _cat_migu(pg)
            elif canon == 'qianqian':
                lst, pagecount = _cat_qianqian(pg)
            elif canon == 'joox':
                lst, pagecount = _cat_joox(pg)
            elif canon == 'soda':
                lst, pagecount = _cat_soda(pg)
            elif canon == 'diag':
                lst, pagecount = _cat_diag()
            else:  # 我的歌单 / 本地歌单 / 本地音乐 由壳本地管理，这里不塞数据
                lst, pagecount = [], 1
        except Exception:
            lst, pagecount = _kw_fallback('热歌', 30), 1

        out = _items_out(lst)
        return {
            'list': out,
            'page': pg,
            'pagecount': max(1, int(pagecount or 1)),
            'limit': len(out),
            'total': len(out) if pagecount in (1, 0) else max(len(out), 999),
        }

    # ---------------- 搜索 ----------------

    def searchContent(self, key, quick=False, pg='1'):
        pg = int(pg or 1)
        try:
            lst, _ = do_search(key, 'all', pg, 30)
        except Exception:
            lst = []
        if pg == 1:
            try:
                qq_lst, _ = qq_search(key, 1, 20)
                seen = set()
                merged = []
                for it in lst + (qq_lst or []):
                    k = (norm_name(it.get('name')), norm_artist(it.get('artist')))
                    if k in seen:
                        continue
                    seen.add(k)
                    merged.append(it)
                lst = merged
            except Exception:
                pass
        if not lst:
            try:
                lst = apple_search(key, 1, 20)[0]
            except Exception:
                lst = []
        return {'list': _items_out(lst)}

    # ---------------- 详情 ----------------

    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        kind, parts = _parse_ref(vid)
        if not parts:
            return {'list': []}

        if kind == 'p':
            source = parts[0] if len(parts) > 0 else ''
            cid = parts[1] if len(parts) > 1 else ''
            title = _uq(parts[2]) if len(parts) > 2 else ''
            cover = _uq(parts[3]) if len(parts) > 3 else ''
            tracks = _coll_tracks(source, cid)
            if not tracks:
                return {'list': []}
            name = title or (tracks[0].get('album') or '')
            play_url = '#'.join(['%s - %s$%s' % (t.get('name') or '未知',
                                                 t.get('artist') or '',
                                                 _song_ref(t)) for t in tracks])
            first = tracks[0]
            vod = {
                'vod_id': vid,
                'vod_name': name or '歌单',
                'vod_pic': cover or first.get('cover') or '',
                'type_name': CLASS_NAME.get(source, source),
                'vod_year': '',
                'vod_area': '',
                'vod_remarks': '%s 首' % len(tracks),
                'vod_actor': '',
                'vod_director': '',
                'vod_content': '共 %s 首 · 来源 %s' % (len(tracks), source),
                'vod_play_from': '音乐',
                'vod_play_url': play_url,
                # 音乐类壳常用字段
                'name': name or '歌单',
                'cover': cover or first.get('cover') or '',
                'list': [_song_ref(t) for t in tracks],
            }
            return {'list': [vod]}

        # 单曲
        source = parts[0] if len(parts) > 0 else ''
        sid = parts[1] if len(parts) > 1 else ''
        dur = int(parts[2] or 0) if len(parts) > 2 else 0
        name = _uq(parts[3]) if len(parts) > 3 else ''
        artist = _uq(parts[4]) if len(parts) > 4 else ''
        cover = _uq(parts[5]) if len(parts) > 5 else ''
        vod = {
            'vod_id': vid,
            'vod_name': name,
            'vod_pic': cover,
            'type_name': CLASS_NAME.get(source, source),
            'vod_remarks': artist,
            'vod_actor': artist,
            'vod_director': artist,
            'vod_content': '%s - %s' % (name, artist),
            'vod_play_from': '音乐',
            'vod_play_url': '%s - %s$%s' % (name, artist, vid),
            'name': name,
            'artist': artist,
            'cover': cover,
            'duration': dur,
        }
        return {'list': [vod]}

    # ---------------- 播放 ----------------

    def _play_header(self, source, url):
        if source == 'netease':
            return {'User-Agent': UA_PC, 'Referer': 'https://music.163.com/'}
        if source == 'kuwo':
            return {'User-Agent': UA_OK, 'Referer': 'http://www.kuwo.cn/'}
        if source == 'kugou':
            return {'User-Agent': UA_PC, 'Referer': 'https://www.kugou.com/'}
        if source == 'qq':
            return {'User-Agent': UA_PC, 'Referer': 'https://y.qq.com/'}
        if source == 'apple':
            return {'User-Agent': UA_PC, 'Referer': 'https://music.apple.com/'}
        return {'User-Agent': UA_PC}

    def playerContent(self, flag, id, vipFlags=None):
        kind, parts = _parse_ref(id)
        if kind != 's' or len(parts) < 2:
            return {'parse': 0, 'playUrl': '', 'url': '', 'header': {}}
        source = parts[0]
        sid = parts[1]
        dur = int(parts[2] or 0) if len(parts) > 2 else 0
        name = _uq(parts[3]) if len(parts) > 3 else ''
        artist = _uq(parts[4]) if len(parts) > 4 else ''
        info = None
        try:
            info = resolve_play(sid, source, {}, name, artist, dur)
        except Exception:
            info = None
        if not info or not info.get('url'):
            trial = self._trial_play(source, sid, name, artist, dur)
            if trial:
                return {'parse': 0, 'playUrl': '', 'url': trial,
                        'header': self._play_header(source, trial), 'jar': ''}
            return {'parse': 0, 'playUrl': '', 'url': '', 'header': {}}
        url = info['url']
        return {
            'parse': 0,
            'playUrl': '',
            'url': url,
            'header': self._play_header(source, url),
            'jar': '',
        }

    def _trial_play(self, source, sid, name, artist, duration=0):
        """整曲拿不到时的兜底：先本平台直链，再酷我严格匹配，最后 Apple 试听"""
        if source == 'kuwo' and str(sid).isdigit():
            try:
                u = kuwo_url(sid)
                if u:
                    return u
            except Exception:
                pass
        kw = '%s %s' % (name, (artist or '').split('、')[0])
        try:
            cands, _ = kuwo_search(kw, 1, 10)
            for c in _pick(cands, name, artist, need_score=6)[:3]:
                u = kuwo_url(c['id'])
                if u:
                    return u
        except Exception:
            pass
        try:
            lst, _ = apple_search(kw, 1, 5, 'cn')
            for c in _pick(lst, name, artist, need_score=6)[:2]:
                p = (c.get('extra') or {}).get('preview') or ''
                if p:
                    return p
        except Exception:
            pass
        return ''

    # ---------------- 直播 / 本地代理 ----------------

    def liveContent(self, url):
        return {'class': [], 'list': []}

    def localProxy(self, param):
        """把带防盗链的音频转一次本地代理，壳里取流更稳"""
        if not isinstance(param, dict):
            return None
        url = param.get('url') or ''
        if not url:
            return None
        try:
            r = http_open(url, self._play_header(param.get('source') or '', url), 20)
            data = r.read()
            ctype = r.headers.get('Content-Type') or 'audio/mpeg'
            return [200, ctype, data]
        except Exception:
            return None


# ------------------------------------------------------------------ #
# 兼容层：部分壳按 init_spider(extend) 的方式初始化插件
# 这里所有名字都在模块顶层先定义好，任何调用顺序都不会出现
# UnboundLocalError: local variable '...' referenced before assignment
# ------------------------------------------------------------------ #
extend_to_set = set()      # 始终是 set，绝不留给壳自己去猜
_SPIDER_SINGLETON = None


def _spider_instance():
    """全局只有一个 Spider 实例，重复调用不会重复初始化"""
    global _SPIDER_SINGLETON
    if _SPIDER_SINGLETON is None:
        try:
            _SPIDER_SINGLETON = Spider()
            _SPIDER_SINGLETON.init('')
        except Exception:
            _SPIDER_SINGLETON = None
    return _SPIDER_SINGLETON


def init_spider(extend='', *args, **kwargs):
    """壳的初始化入口：签名宽松，传 dict / str / 不传都行，永不抛错"""
    global extend_to_set
    try:
        if isinstance(extend, dict):
            extend_to_set = set(str(k) for k in extend.keys())
            ext = json.dumps(extend, ensure_ascii=False)
        elif isinstance(extend, (list, tuple, set)):
            extend_to_set = set(str(x) for x in extend)
            ext = ''
        elif extend:
            extend_to_set = set(str(extend).replace(',', ' ').split())
            ext = str(extend)
        else:
            ext = ''
    except Exception:
        extend_to_set = set()
        ext = ''
    sp = _spider_instance()
    if sp is not None:
        try:
            sp.init(ext)
        except Exception:
            pass
    return sp


def init(extend='', *args, **kwargs):     # TVBox 习惯的短名字
    return init_spider(extend, *args, **kwargs)


def destroy(*args, **kwargs):
    global _SPIDER_SINGLETON
    _SPIDER_SINGLETON = None
    return None


def getName():
    return 'Zaka 音乐'


def getVersion():
    return SPIDER_VERSION


def homeContent(filter=True):
    return _spider_instance().homeContent(filter)


def homeVideoContent():
    return _spider_instance().homeVideoContent()


def categoryContent(tid, pg=1, filter=None, extend=None):
    return _spider_instance().categoryContent(tid, pg, filter, extend)


def searchContent(key, quick=False, pg='1'):
    return _spider_instance().searchContent(key, quick, pg)


def detailContent(ids):
    return _spider_instance().detailContent(ids)


def playerContent(flag='', id='', vipFlags=None):
    return _spider_instance().playerContent(flag, id, vipFlags)


def localProxy(param):
    return _spider_instance().localProxy(param)


spider = None


def _module_boot_spider():
    """被当模块导入时，先建好实例，壳直接取 mod.spider 也不会是 None"""
    global spider
    spider = _spider_instance()
    return spider


try:
    _module_boot_spider()
except Exception:
    spider = None


if __name__ == '__main__':
    sys.exit(main())

# ====兼容增强层(自动注入)====
def _zx():
 C=globals().get('Spider')
 if not isinstance(C,type):return
 def _o(u):
  try:
   from urllib.parse import urlsplit
   s=urlsplit(u) if isinstance(u,str) and '://' in u else None
   return s.scheme+'://'+s.netloc+'/' if s and s.netloc else ''
  except Exception:return ''
 def _h(m,u):
  b=''
  for k in('base','host','baseUrl','hostUrl','domain','siteUrl','url'):
   v=getattr(m,k,None)
   if isinstance(v,str) and v.startswith('http'):b=v;break
  d={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36'}
  r=b or _o(u)
  if r:d['Referer']=r
  return d
 P=getattr(C,'playerContent',None)
 if callable(P) and not getattr(P,'_zx',0):
  def playerContent(self,flag,id,vipFlags=None):
   r=None
   for a in((flag,id,vipFlags),(flag,id),(flag,)):
    try:
     r=P(self,*a);break
    except TypeError:continue
    except Exception:break
   if not isinstance(r,dict):r={}
   u=r.get('url') or r.get('playUrl') or ''
   if not u and isinstance(id,str):
    t=id.split('$')[-1].strip()
    if t[:4].lower()=='http' or t[:6].lower()=='ftp://':u=t
   hd=r.get('header')
   if not isinstance(hd,dict):hd=r.get('headers') if isinstance(r.get('headers'),dict) else {}
   hd=dict(hd or {})
   lo=set(str(k).lower() for k in hd)
   df=_h(self,u)
   if 'user-agent' not in lo:hd['User-Agent']=df['User-Agent']
   if 'referer' not in lo and df.get('Referer'):hd['Referer']=df['Referer']
   o={'parse':int(r.get('parse') or 0),'playUrl':r.get('playUrl') or '','url':u,'header':hd}
   for k,v in r.items():
    if k not in o:o[k]=v
   return o
  playerContent._zx=1
  C.playerContent=playerContent
 def g(n,e):
  F=getattr(C,n,None)
  if not callable(F) or getattr(F,'_zx',0):return
  def w(self,*a,**k):
   try:
    r=F(self,*a,**k)
    return r if isinstance(r,(dict,list)) else e()
   except TypeError:
    try:
     r=F(self,*a)
     return r if isinstance(r,(dict,list)) else e()
    except Exception:return e()
   except Exception:return e()
  w._zx=1
  setattr(C,n,w)
 g('homeContent',lambda:{'class':[]})
 g('categoryContent',lambda:{'list':[],'page':1,'pagecount':1,'limit':20,'total':0})
 g('detailContent',lambda:{'list':[]})
 g('searchContent',lambda:{'list':[]})
 I=getattr(C,'init',None)
 if callable(I) and not getattr(I,'_zx',0):
  def init(self,*a,**k):
   try:
    r=I(self,*a,**k)
   except TypeError:
    try:r=I(self)
    except TypeError:r=None
   return r if r is not None else self
  init._zx=1
  C.init=init
try:
 _zx()
except Exception:pass
# ====增强层结束====
