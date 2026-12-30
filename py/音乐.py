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
VERSION = '2.0.0-py-fixed'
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
    <audio id="au" controls preload="none">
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
            ctype = resp
