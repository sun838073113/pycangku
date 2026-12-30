#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
聚合音乐 · 采集源（零依赖，只用标准库）

这是给壳加载的「源文件」：壳会找里面的 Spider 类。
音源走酷我 / 酷狗 / 网易云，搜索、取流、跨源补播都在本文件内完成，
不需要另外启动任何服务。

Python 3.6+，不用 pip 装任何东西。
"""

import base64
import concurrent.futures as cf
import gzip
import hashlib
import json
import os
import random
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

VERSION = '1.1.1-py'

UA_PC = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
         '(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36')
UA_MOBILE = ('Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 '
             '(KHTML, like Gecko) Chrome/122.0.0.0 Mobile Safari/537.36')
UA_OKHTTP = 'okhttp/3.10.0'

START_TIME = time.time()
VERBOSE = os.environ.get('MUSIC_LOG', '') == '1'
# ----------------------------------------------------------------------
# 网络：IPv4 优先（机场/家用网络里 IPv6 常是黑洞，先试 IPv4 能省一半超时）
# ----------------------------------------------------------------------

_orig_getaddrinfo = socket.getaddrinfo


def _getaddrinfo_v4first(host, port, family=0, type=0, proto=0, flags=0):
    infos = _orig_getaddrinfo(host, port, family, type, proto, flags)
    if family == 0 and infos:
        infos = sorted(infos, key=lambda x: 0 if x[0] == socket.AF_INET else 1)
    return infos


try:
    socket.getaddrinfo = _getaddrinfo_v4first
except Exception:
    pass

# 不校验证书（部分音源站点证书链老旧，校验会直接失败）
_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE
_OPENER = urllib.request.build_opener(urllib.request.HTTPSHandler(context=_SSL_CTX))


def http_open(url, headers=None, data=None, method=None, timeout=8.0):
    """发一个请求，返回响应对象；4xx/5xx 也当响应对象返回（方便看状态码）。"""
    hdrs = {
        'User-Agent': UA_PC,
        'Accept': '*/*',
        'Accept-Language': 'zh-CN,zh;q=0.9',
    }
    if headers:
        for k, v in headers.items():
            if v is None:
                continue
            hdrs[k] = str(v)
    if isinstance(data, str):
        data = data.encode('utf-8')
    req = urllib.request.Request(url, data=data, method=method or ('POST' if data else 'GET'))
    for k, v in hdrs.items():
        req.add_header(k, v)
    try:
        return _OPENER.open(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        return e


def _decompress(body, headers):
    enc = ''
    try:
        enc = (headers.get('Content-Encoding') or '').lower()
    except Exception:
        pass
    try:
        if 'gzip' in enc:
            return gzip.decompress(body)
        if 'deflate' in enc:
            return zlib.decompress(body)
    except Exception:
        return body
    return body


def fetch_buf(url, headers=None, data=None, method=None, timeout=8.0):
    resp = http_open(url, headers=headers, data=data, method=method, timeout=timeout)
    try:
        raw = resp.read()
    finally:
        try:
            resp.close()
        except Exception:
            pass
    body = _decompress(raw, resp.headers)
    return {
        'status': getattr(resp, 'status', None) or resp.getcode(),
        'headers': resp.headers,
        'body': body,
        'text': body.decode('utf-8', 'replace'),
    }


def _loads_loose(text):
    t = (text or '').strip().lstrip('\ufeff')
    try:
        return json.loads(t, strict=False)
    except Exception:
        pass
    start = -1
    for p in (t.find('{'), t.find('[')):
        if p >= 0 and (start < 0 or p < start):
            start = p
    if start >= 0:
        s = t[start:]
        end = max(s.rfind('}'), s.rfind(']'))
        if end > 0:
            s = s[:end + 1]
            s = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', s)
            return json.loads(s, strict=False)
    raise ValueError('bad json: ' + t[:160])


def fetch_json(url, headers=None, data=None, method=None, timeout=8.0):
    r = fetch_buf(url, headers=headers, data=data, method=method, timeout=timeout)
    return _loads_loose(r['text'])


# ----------------------------------------------------------------------
# 酷我 kuwo
# ----------------------------------------------------------------------

KUWO_IMG = 'https://img1.kuwo.cn/star/albumcover/'

_TAG_RE = re.compile(r'<[^>]*>')


def safe_int(v, default=0):
    """把 '302' / '5:02' / '302.0' 这类都稳妥转成秒数，脏数据不炸。"""
    try:
        t = str(v).strip()
        if not t:
            return default
        if ':' in t:
            total = 0
            for part in t.split(':'):
                total = total * 60 + int(float(part))
            return total
        return int(float(t))
    except Exception:
        return default


def strip_tags(v):
    s = '' if v is None else str(v)
    s = _TAG_RE.sub('', s)
    return (s.replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
             .replace('&quot;', '"').replace('&nbsp;', ' ').strip())


def kuwo_cover(short):
    if not short:
        return ''
    if re.match(r'^https?://', str(short)):
        return str(short)
    return KUWO_IMG + str(short).lstrip('/')


def search_kuwo(q, page, size):
    pn = max(0, (page or 1) - 1)
    url = ('http://search.kuwo.cn/r.s?client=kt&all=' + urllib.parse.quote(q) +
           '&pn=' + str(pn) + '&rn=' + str(size) +
           '&uid=794762570&ver=kwplayer_ar_9.2.2.1&vipver=1&show_copyright_off=1&newver=1'
           '&ft=music&cluster=0&strategy=2012&encoding=utf8&rformat=json&vermerge=1&mobi=1')
    d = fetch_json(url, headers={'User-Agent': UA_MOBILE})
    arr = d.get('abslist') or d.get('musiclist') or []
    out = []
    for s in arr:
        rid = str(s.get('DC_TARGETID') or str(s.get('MUSICRID') or '').replace('MUSIC_', ''))
        if not rid:
            continue
        out.append({
            'id': rid,
            'name': s.get('SONGNAME') or s.get('NAME') or '',
            'artist': s.get('ARTIST') or s.get('FARTIST') or '',
            'album': s.get('ALBUM') or '',
            'album_id': str(s.get('ALBUMID') or ''),
            'duration': safe_int(s.get('DURATION')),
            'cover': kuwo_cover(s.get('web_albumpic_short') or s.get('hts_MVPIC')),
            'source': 'kuwo',
            'extra': {'rid': rid, 'album_id': str(s.get('ALBUMID') or '')},
        })
    try:
        total = int(float(d.get('TOTAL') or len(out)))
    except Exception:
        total = len(out)
    return {'total': total, 'list': out}


def kuwo_play_url(rid):
    # 主通道：antiserver 直链
    try:
        r = fetch_buf('http://antiserver.kuwo.cn/anti.s?type=convert_url&format=mp3&response=url'
                      '&rid=MUSIC_' + urllib.parse.quote(rid) + '&usetag=1',
                      headers={'User-Agent': UA_MOBILE}, timeout=8)
        t = (r['text'] or '').strip()
        if re.match(r'^https?://', t, re.I):
            return t
    except Exception:
        pass
    # 备用通道：nmobi convert_url_with_sign
    d = fetch_json('http://nmobi.kuwo.cn/mobi.s?f=web&source=kwplayer_ar_9.2.2.1'
                   '&type=convert_url_with_sign&br=320kmp3&rid=' + urllib.parse.quote(rid),
                   headers={'User-Agent': UA_OKHTTP}, timeout=8)
    u = ((d.get('data') or {}).get('url') if isinstance(d, dict) else None)
    if u:
        return str(u).replace('$', '&')
    raise RuntimeError('kuwo: no play url')


def kuwo_recommend(limit):
    """推荐位用酷狗 TOP500 的歌曲，保证每一条都能直接出流。"""
    d = fetch_json('http://mobilecdnbj.kugou.com/api/v3/rank/song?rankid=8888&page=1'
                   '&pagesize=' + str(limit or 20) + '&format=json',
                   headers={'User-Agent': UA_PC}, timeout=8)
    arr = ((d.get('data') or {}).get('info') or []) if isinstance(d, dict) else []
    out = []
    for s in arr:
        authors = '、'.join([str((a or {}).get('author_name') or '') for a in (s.get('authors') or [])]).strip('、')
        h = s.get('hash') or s.get('320hash') or s.get('hash_high') or ''
        cover = str(s.get('album_sizable_cover') or '').replace('{size}', '240')
        fname = str(s.get('filename') or '')
        out.append({
            'id': h,
            'name': strip_tags(s.get('songname') or fname),
            'artist': strip_tags(authors or (fname.split(' - ')[0] if ' - ' in fname else '')),
            'album': str(s.get('album_id') or ''),
            'album_id': str(s.get('album_id') or ''),
            'duration': s.get('duration') or s.get('duration_high') or 0,
            'cover': cover,
            'source': 'kugou',
            'extra': {'hash': h, 'album_id': str(s.get('album_id') or '')},
        })
    return out


# ----------------------------------------------------------------------
# 酷狗 kugou
# ----------------------------------------------------------------------


def kugou_cover(p):
    if not p:
        return ''
    if re.match(r'^https?://', str(p)):
        return str(p)
    return 'https://imge.kugou.com/stdmusic/240/' + str(p).lstrip('/')


def search_kugou(q, page, size):
    url = ('https://songsearch.kugou.com/song_search_v2?keyword=' + urllib.parse.quote(q) +
           '&page=' + str(page) + '&pagesize=' + str(size) +
           '&platform=WebFilter&userid=0&clientver=2000&iscorrection=1'
           '&privilege_filter=0&filter=10&area_code=1&tag=em')
    d = fetch_json(url, headers={'User-Agent': UA_PC, 'Referer': 'https://www.kugou.com/'}, timeout=8)
    data = (d.get('data') or {}) if isinstance(d, dict) else {}
    arr = data.get('lists') or []
    out = []
    for s in arr:
        h = s.get('FileHash') or s.get('HQFileHash') or s.get('SQFileHash') or ''
        if not h:
            continue
        out.append({
            'id': h,
            'name': strip_tags(s.get('SongName') or s.get('OriSongName') or ''),
            'artist': strip_tags(s.get('SingerName') or ''),
            'album': strip_tags(s.get('AlbumName') or ''),
            'album_id': str(s.get('AlbumID') or ''),
            'duration': safe_int(s.get('Duration')),
            'cover': kugou_cover(s.get('Image')),
            'source': 'kugou',
            'extra': {
                'hash': h,
                'album_id': str(s.get('AlbumID') or ''),
                'hq_hash': s.get('HQFileHash') or '',
                'sq_hash': s.get('SQFileHash') or '',
            },
        })
    try:
        total = int(float(data.get('total') or len(out)))
    except Exception:
        total = len(out)
    return {'total': total, 'list': out}


def kugou_play_url(h, extra=None):
    extra = extra or {}
    mid = ''.join(random.choice('0123456789abcdef') for _ in range(32))
    cookie = 'kg_mid=%s; kg_dfid=%s' % (mid, mid)

    def try_cloud(ch, br):
        key = hashlib.md5((str(ch).lower() + 'kgcloudv2').encode()).hexdigest()
        d = fetch_json('https://trackercdn.kugou.com/i/v2/?key=' + key +
                       '&hash=' + urllib.parse.quote(ch) + '&br=' + br +
                       '&appid=1005&pid=2&cmd=25&behavior=play&album_id=0',
                       headers={'User-Agent': UA_PC, 'Cookie': cookie,
                                'Referer': 'https://www.kugou.com/'}, timeout=8)
        urls = d.get('url') or d.get('urls') or []
        return urls[0] if urls else None

    def try_wwwapi():
        d = fetch_json('https://wwwapi.kugou.com/yy/index.php?r=play/getdata&hash=' +
                       urllib.parse.quote(h) + '&album_id=' +
                       urllib.parse.quote(str(extra.get('album_id') or '')) +
                       '&dfid=' + mid + '&mid=' + mid + '&platid=4',
                       headers={'User-Agent': UA_PC, 'Cookie': cookie,
                                'Referer': 'https://www.kugou.com/'}, timeout=8)
        return ((d.get('data') or {}).get('play_url') or '') or None

    # 四档音质 + 网页接口一起并发打，谁先给地址用谁（按优先级择优）
    plans = []
    seen = set()
    for ch, br in [(h, 'hq'), (extra.get('hq_hash'), 'hq'),
                   (extra.get('sq_hash'), 'flac'), (h, '320kmp3')]:
        if not ch or (ch, br) in seen:
            continue
        seen.add((ch, br))
        plans.append(_POOL.submit(try_cloud, ch, br))
    plans.append(_POOL.submit(try_wwwapi))

    got = {}
    idx = {job: i for i, job in enumerate(plans)}
    try:
        for job in cf.as_completed(plans, timeout=8):
            try:
                got[idx[job]] = job.result()
            except Exception:
                pass
    except Exception:
        pass
    for job, i in idx.items():
        if i not in got:
            try:
                got[i] = job.result(timeout=0)
            except Exception:
                pass
    for i in sorted(got):
        if got[i]:
            return got[i]
    raise RuntimeError('kugou: no play url')


# ----------------------------------------------------------------------
# AES-128-CBC 加密（网易云 weapi 要用）
#   标准库没有 AES，这里按 FIPS-197 自己实现加密方向，只有 100 来行
# ----------------------------------------------------------------------

WY_NONCE = b'0CoJUm6Qyw8W8jud'
WY_IV = b'0102030405060708'
WY_PUBKEY_B64 = (
    'MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDgtQn2JZ34ZC28NWYpAUd98iZ37BUrX/aKzmFbt7cl'
    'FSs6sXqHauqKWqdtLkF2KexO40H1YTX8z2lSgBBOAxLsvaklV8k4cBFK9snQXE9/DDaFt6Rr7iVZMld'
    'czhC0JNgTz+SHXT6CBHuX3e9SdB1Ua44oncaTWz7OBGLbCiK45wIDAQAB'
)


def _gmul(a, b):
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p


def _gpow(a, n):
    r = 1
    while n:
        if n & 1:
            r = _gmul(r, a)
        a = _gmul(a, a)
        n >>= 1
    return r


def _build_sbox():
    sb = [0] * 256
    for i in range(256):
        inv = 0 if i == 0 else _gpow(i, 254)
        x = inv
        s = x
        for _ in range(4):
            x = ((x << 1) | (x >> 7)) & 0xFF
            s ^= x
        sb[i] = s ^ 0x63
    return sb


SBOX = _build_sbox()
RCON = [0x00, 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36]


def _expand_key(key):
    w = [list(key[i * 4:(i + 1) * 4]) for i in range(4)]
    for i in range(4, 44):
        t = list(w[i - 1])
        if i % 4 == 0:
            t = t[1:] + t[:1]
            t = [SBOX[b] for b in t]
            t[0] ^= RCON[i // 4]
        w.append([w[i - 4][j] ^ t[j] for j in range(4)])
    rounds = []
    for r in range(11):
        rk = []
        for c in range(4):
            rk.extend(w[r * 4 + c])
        rounds.append(rk)
    return rounds


def _mix_columns(s):
    out = [0] * 16
    for c in range(4):
        a0, a1, a2, a3 = s[c * 4:c * 4 + 4]
        out[c * 4 + 0] = _gmul(a0, 2) ^ _gmul(a1, 3) ^ a2 ^ a3
        out[c * 4 + 1] = a0 ^ _gmul(a1, 2) ^ _gmul(a2, 3) ^ a3
        out[c * 4 + 2] = a0 ^ a1 ^ _gmul(a2, 2) ^ _gmul(a3, 3)
        out[c * 4 + 3] = _gmul(a0, 3) ^ a1 ^ a2 ^ _gmul(a3, 2)
    return out


def _aes_encrypt_block(block, rks):
    s = [block[i] ^ rks[0][i] for i in range(16)]
    for rnd in range(1, 11):
        s = [SBOX[b] for b in s]
        ns = [0] * 16
        for c in range(4):
            for r in range(4):
                ns[c * 4 + r] = s[((c + r) % 4) * 4 + r]
        s = ns
        if rnd != 10:
            s = _mix_columns(s)
        s = [s[i] ^ rks[rnd][i] for i in range(16)]
    return bytes(s)


def aes_128_cbc_encrypt(data, key, iv):
    if isinstance(data, str):
        data = data.encode('utf-8')
    rks = _expand_key(key)
    pad = 16 - (len(data) % 16)
    data = data + bytes([pad]) * pad
    out = bytearray()
    prev = iv
    for i in range(0, len(data), 16):
        blk = bytes(a ^ b for a, b in zip(data[i:i + 16], prev))
        enc = _aes_encrypt_block(blk, rks)
        out += enc
        prev = enc
    return bytes(out)


def _der_collect(buf, out):
    """简易 DER 遍历，把里面所有 INTEGER 读出来（这里只需要 modulus 和指数）。"""
    i = 0
    n = len(buf)
    while i < n:
        tag = buf[i]
        i += 1
        if i >= n:
            break
        ln = buf[i]
        i += 1
        if ln & 0x80:
            k = ln & 0x7F
            ln = int.from_bytes(buf[i:i + k], 'big')
            i += k
        body = buf[i:i + ln]
        if tag == 0x02:
            out.append(int.from_bytes(body, 'big'))
        elif tag == 0x30:
            _der_collect(body, out)
        elif tag == 0x03:
            # BIT STRING：头一个字节是未用位数，后面才是真正的公钥序列
            _der_collect(body[1:] if body[:1] == b'\x00' else body, out)
        i += ln


def _load_wy_pubkey():
    der = base64.b64decode(WY_PUBKEY_B64)
    ints = []
    _der_collect(der, ints)
    if len(ints) >= 2:
        return ints[0], ints[1]
    return 0, 65537


WY_N, WY_E = _load_wy_pubkey()


def _rsa_encrypt(text):
    data = text.encode('utf-8')[::-1]
    if len(data) < 128:
        data = b'\x00' * (128 - len(data)) + data
    m = int.from_bytes(data, 'big')
    c = pow(m, WY_E, WY_N)
    return c.to_bytes(128, 'big').hex()


def weapi_form(obj):
    text = json.dumps(obj, separators=(',', ':'), ensure_ascii=False)
    secret = ''.join(random.choice('0123456789abcdef') for _ in range(16))
    # 两层 AES：第一层加密明文，结果先转 base64 再用随机密钥加密，最后整体再 base64
    inner = base64.b64encode(aes_128_cbc_encrypt(text, WY_NONCE, WY_IV)).decode()
    params = base64.b64encode(aes_128_cbc_encrypt(inner, secret.encode(), WY_IV)).decode()
    enc_sec_key = _rsa_encrypt(secret)
    return ('params=' + urllib.parse.quote(params, safe='') +
            '&encSecKey=' + urllib.parse.quote(enc_sec_key, safe=''))


def weapi(pathname, obj):
    body = weapi_form(obj)
    return fetch_json('https://music.163.com/weapi' + pathname + '?csrf_token=',
                      data=body,
                      headers={
                          'Content-Type': 'application/x-www-form-urlencoded',
                          'User-Agent': UA_PC,
                          'Referer': 'https://music.163.com/',
                          'Cookie': 'os=pc; appver=8.9.70; osver=; deviceId=py-music-dl',
                      },
                      timeout=10)


def search_netease(q, page, size):
    offset = (max(1, page or 1) - 1) * size
    d = weapi('/search/get', {'s': q, 'type': 1, 'limit': size, 'offset': offset, 'total': True})
    r = d.get('result') or {}
    arr = r.get('songs') or []
    out = []
    for s in arr:
        artists = s.get('artists') or s.get('ar') or []
        album = s.get('album') or s.get('al') or {}
        try:
            dur = int(round((s.get('duration') or s.get('dt') or 0) / 1000))
        except Exception:
            dur = 0
        out.append({
            'id': str(s.get('id')),
            'name': s.get('name') or '',
            'artist': '、'.join([str((a or {}).get('name') or '') for a in artists]).strip('、'),
            'album': album.get('name') or '',
            'album_id': str(album.get('id') or ''),
            'duration': dur,
            'cover': album.get('picUrl') or '',
            'source': 'netease',
            'extra': {'song_id': str(s.get('id'))},
        })
    try:
        total = int(r.get('songCount') or r.get('total') or len(out))
    except Exception:
        total = len(out)
    return {'total': total, 'list': out}


def netease_play_url(song_id):
    return 'https://music.163.com/song/media/outer/url?id=' + urllib.parse.quote(str(song_id)) + '.mp3'


# ----------------------------------------------------------------------
# 聚合搜索
# ----------------------------------------------------------------------

SEARCHERS = {
    'kuwo': search_kuwo,
    'kugou': search_kugou,
    'netease': search_netease,
}

SOURCE_ORDER = ['kuwo', 'kugou', 'netease']


def do_search(q, source, page, size):
    src = str(source or 'all').lower()
    if src != 'all' and src in SEARCHERS:
        r = SEARCHERS[src](q, page, size)
        return {'total': r['total'], 'list': r['list']}

    results = []

    def work(k):
        try:
            results.append((k, SEARCHERS[k](q, page, size)['list']))
        except Exception:
            results.append((k, []))

    threads = [threading.Thread(target=work, args=(k,)) for k in SOURCE_ORDER]
    for t in threads:
        t.daemon = True
        t.start()
    for t in threads:
        t.join(timeout=12)

    order = {k: i for i, k in enumerate(SOURCE_ORDER)}
    results.sort(key=lambda x: order.get(x[0], 99))

    seen = set()
    lists = [lst for _, lst in results]
    max_len = max([len(x) for x in lists] + [0])
    out = []
    for i in range(max_len):
        for lst in lists:
            if i >= len(lst):
                continue
            it = lst[i]
            key = (str(it.get('name', '')) + '|' + str(it.get('artist', ''))).lower()
            if key in seen:
                continue
            seen.add(key)
            out.append(it)
    return {'total': len(out), 'list': out}


# ----------------------------------------------------------------------
# 取流：本源直链 → 跨源补播
# ----------------------------------------------------------------------

_POOL = cf.ThreadPoolExecutor(max_workers=32, thread_name_prefix='music')
PLAY_CACHE = {}
CACHE_LOCK = threading.Lock()
CACHE_TTL = int(os.environ.get('PLAY_CACHE_TTL') or '120')


def cache_get(key):
    with CACHE_LOCK:
        it = PLAY_CACHE.get(key)
        if not it:
            return None
        if it['exp'] < time.time():
            PLAY_CACHE.pop(key, None)
            return None
        return it


def cache_set(key, url, ttl=None):
    with CACHE_LOCK:
        if len(PLAY_CACHE) > 800:
            for k in list(PLAY_CACHE.keys())[:200]:
                PLAY_CACHE.pop(k, None)
        PLAY_CACHE[key] = {'url': url, 'exp': time.time() + (ttl or CACHE_TTL)}


def resolve_play_url(song_id, source=None, extra=None):
    src = str(source or '').lower()
    if src == 'kuwo':
        return kuwo_play_url(song_id)
    if src == 'kugou':
        return kugou_play_url(song_id, extra)
    if src == 'netease':
        return netease_play_url(song_id)
    # 没给源：按 id 形态猜
    if re.match(r'^\d+$', song_id):
        try:
            return kuwo_play_url(song_id)
        except Exception:
            return netease_play_url(song_id)
    if re.match(r'^[0-9A-Fa-f]{32}$', song_id):
        return kugou_play_url(song_id, extra)
    raise RuntimeError('unknown source: ' + str(source))


def clean_title(v):
    """把「平凡之路-《后会无期》电影主题曲」这类尾巴剪掉，只留歌名本体。"""
    t = str(v or '')
    t = re.sub(r'[\(（\[【《][^\)）\]】》]*[\)）\]】》]', ' ', t)
    t = re.split(r'\s*[-–—]\s*', t)[0]
    t = re.sub(r'\s+', ' ', t).strip()
    return t or str(v or '').strip()


def norm_name(v):
    s = str(v or '').lower()
    s = _TAG_RE.sub('', s)
    s = re.sub(r'[（(【\[].*?[）)】\]]', '', s)
    s = re.sub(r'[\s·・\-—_.,!?\'\u2018\u2019"、]', '', s)
    return s


def _stream_total_bytes(resp):
    """从 Content-Range / Content-Length 里取这首音频的总字节数。"""
    try:
        cr = resp.headers.get('Content-Range') or ''
    except Exception:
        cr = ''
    m = re.search(r'/(\d+)\s*$', cr)
    if m:
        return int(m.group(1))
    try:
        cl = resp.headers.get('Content-Length')
    except Exception:
        cl = None
    if cl and str(cl).isdigit():
        return int(cl)
    return None


def open_audio_stream(url, range_header=None, expect_sec=None):
    """打开上游音频流；只有真出音频（类型/状态码/大小都对）才返回响应对象。"""
    headers = {'User-Agent': UA_PC, 'Referer': 'https://www.kuwo.cn/', 'Accept': '*/*'}
    if range_header:
        headers['Range'] = range_header
    try:
        resp = http_open(url, headers=headers, timeout=10)
    except Exception:
        return None
    code = getattr(resp, 'status', None) or 0
    try:
        ct = (resp.headers.get('Content-Type') or '').lower()
    except Exception:
        ct = ''
    ok_type = ('audio' in ct) or ('video' in ct) or ('octet-stream' in ct) or ct == ''
    if code < 200 or code >= 400 or not ok_type:
        try:
            resp.close()
        except Exception:
            pass
        return None

    # 有些源对无版权/付费歌会给一段占位音频（几十秒的广告音），
    # 用「总字节数 ÷ 歌曲时长」估一下码率，明显不够的就是片段，别当正片放出去
    total = _stream_total_bytes(resp)
    try:
        sec = float(expect_sec or 0)
    except Exception:
        sec = 0
    if total:
        if sec > 5 and sec < 3600:
            if total * 8.0 / sec < 24000:      # 低于 24kbps，基本可以断定是试听/占位
                try:
                    resp.close()
                except Exception:
                    pass
                return None
        elif total < 200000:                    # 时长未知但文件小得离谱，同样可疑
            try:
                resp.close()
            except Exception:
                pass
            return None
    return resp


def cross_candidates(name, artist, exclude_source, _expect_sec=None):
    """某源取不到流时，用「歌名+歌手」去别的源找同一首歌，返回可尝试的直链。
    多个源并行搜、每个源里的几条也并行解析，别一条条排队。"""
    if not norm_name(name):
        return []
    first_artist = str(artist or '').split('、')[0].split('&')[0].split('/')[0]
    clean = clean_title(name)
    kw = (clean + ' ' + first_artist).strip() if first_artist else clean
    want = norm_name(clean) or norm_name(name)

    def by_source(src):
        try:
            lst = SEARCHERS[src](kw, 1, 8)['list']
        except Exception:
            return src, []
        picks = []
        for x in lst:
            nx = norm_name(clean_title(x.get('name'))) or norm_name(x.get('name'))
            if not nx:
                continue
            if nx == want:
                picks.insert(0, x)
            elif nx in want or want in nx:
                picks.append(x)
        picks = picks[:5]
        if not picks:
            return src, []
        futs = []
        for x in picks:
            futs.append((x, _POOL.submit(resolve_play_url, x['id'], x['source'], x.get('extra'))))
        urls = []
        for x, f in futs:
            try:
                u = f.result(timeout=6)
            except Exception:
                continue
            if u:
                urls.append((u, x.get('duration')))
        return src, urls

    srcs = [x for x in SOURCE_ORDER if x != exclude_source]
    jobs = {_POOL.submit(by_source, src): src for src in srcs}
    found = {}
    try:
        for job in cf.as_completed(jobs, timeout=8):
            try:
                src, urls = job.result()
            except Exception:
                continue
            if urls:
                found[src] = urls
    except Exception:
        pass   # 个别源太慢就跳过，别拖住整个播放

    out = []
    for src in srcs:          # 按源顺序拼，保证优先级稳定
        for item in found.get(src, []):
            out.append(item)
        if len(out) >= 10:
            break
    return out[:10]


def open_best_stream(song_id, source, extra, meta, range_header=None):
    """依次尝试：缓存 → 本源直链 → 跨源候选，返回第一个真能出音频的流。"""
    name = (meta or {}).get('name')
    expect = (meta or {}).get('duration')
    key = '%s:%s:%s' % (source or '', song_id, norm_name(name))

    cached = cache_get(key)
    if cached:
        resp = open_audio_stream(cached['url'], range_header, expect)
        if resp:
            return resp, cached['url']
        with CACHE_LOCK:
            PLAY_CACHE.pop(key, None)

    try:
        u = resolve_play_url(song_id, source, extra)
        if u:
            resp = open_audio_stream(u, range_header, expect)
            if resp:
                cache_set(key, u)
                return resp, u
    except Exception:
        pass

    alts = cross_candidates(name, (meta or {}).get('artist'),
                            str(source or '').lower(), expect)
    if alts:
        # 前三个候选并行探，谁先探出真音频用谁；顺序优先，多余的下场后关掉
        futures = [(u, _POOL.submit(open_audio_stream, u, range_header, sec)) for u, sec in alts[:5]]
        got = []
        for u, f in futures:
            try:
                got.append((u, f.result(timeout=12)))
            except Exception:
                got.append((u, None))
        picked = None
        for u, resp in got:
            if resp and picked is None:
                picked = (resp, u)
            elif resp:
                try:
                    resp.close()
                except Exception:
                    pass
        if picked:
            cache_set(key, picked[1])
            return picked

    raise RuntimeError('无可用播放地址（源方限制）')


def guess_ext_by_url(u):
    m = re.search(r'\.([A-Za-z0-9]{2,5})$', str(u).split('?')[0])
    return m.group(1).lower() if m else 'mp3'


def mime_of_ext(ext):
    return {
        'mp3': 'audio/mpeg', 'flac': 'audio/flac', 'm4a': 'audio/mp4',
        'aac': 'audio/aac', 'ogg': 'audio/ogg', 'wav': 'audio/wav', 'mp4': 'video/mp4',
    }.get(ext, 'audio/mpeg')


def safe_filename(name):
    s = re.sub(r'[\\/:*?"<>|\r\n]', '_', str(name or 'music'))
    return s[:120] or 'music'


# ======================================================================
# 壳采集源接口（TVBox / 影视仓 / 海阔类 Python 源）
#
#   壳加载本文件时找的就是下面这个 Spider 类，类名必须叫 Spider，
#   没有这个类就会报 "模块中没有 Spider 类"。
# ======================================================================

SRC_NAME = '聚合音乐'
PAGE_SIZE = 30

HEADERS = {
    'User-Agent': UA_PC,
    'Referer': 'https://www.kuwo.cn/',
}

CATEGORIES = [
    {'type_id': 'recommend', 'type_name': '推荐'},
    {'type_id': 'kuwo', 'type_name': '酷我'},
    {'type_id': 'kugou', 'type_name': '酷狗'},
    {'type_id': 'netease', 'type_name': '网易云'},
]

SOURCE_LABEL = {
    'kuwo': '酷我',
    'kugou': '酷狗',
    'netease': '网易云',
}


# ----------------------------------------------------------------------
# 播放地址：本源直链 → 真伪校验 → 跨源补播（同歌换源）
# ----------------------------------------------------------------------

def audio_probe(url, expect_sec=0, timeout=3.0):
    """短超时探一下：能不能出声，以及跟随重定向后的最终地址。
    返回 (ok, final_url)。壳直接拿最终地址拉流，少跳一次、少一次失败。"""
    headers = {'User-Agent': UA_PC, 'Referer': 'https://www.kuwo.cn/',
               'Accept': '*/*', 'Range': 'bytes=0-2047'}
    resp = None
    try:
        resp = http_open(url, headers=headers, timeout=timeout)
    except Exception:
        return False, ''

    ok = False
    final = ''
    try:
        code = getattr(resp, 'status', None) or 0
        ct = (resp.headers.get('Content-Type') or '').lower()
        final = getattr(resp, 'url', '') or url
        ok_type = ('audio' in ct) or ('video' in ct) or ('octet-stream' in ct) or ct == ''
        ok = (200 <= code < 400) and ok_type
        if ok:
            total = _stream_total_bytes(resp)
            try:
                sec = float(expect_sec or 0)
            except Exception:
                sec = 0
            if total:
                if sec > 5 and sec < 3600:
                    if total * 8.0 / sec < 24000:      # 试听/占位音，不算数
                        ok = False
                elif total < 200000:
                    ok = False
    except Exception:
        ok = False
    finally:
        try:
            if resp is not None:
                resp.close()
        except Exception:
            pass
    return ok, (final if ok else '')


def pick_first_playable(cands, total_timeout=6.0):
    """一批候选直链并行探，谁先出声用谁。"""
    cands = [c for c in (cands or []) if c and c[0]]
    if not cands:
        return ''
    jobs = {}
    try:
        for u, d in cands[:10]:
            jobs[_POOL.submit(audio_probe, u, d, 3.0)] = u
    except Exception:
        return cands[0][0]

    try:
        for job in cf.as_completed(list(jobs), timeout=total_timeout):
            try:
                ok, final = job.result()
            except Exception:
                continue
            if ok:
                return final or jobs.get(job, '')
    except Exception:
        pass
    finally:
        for job in list(jobs):
            try:
                job.cancel()
            except Exception:
                pass
    return ''


def same_song_candidates(name, artist='', exclude_source=''):
    """同名不同版本的兜底：拿歌名把三个源都搜一遍，挑同名的，
    并行解析直链。有的版本被版权挡、有的能放，换一条就出声。"""
    clean = clean_title(name) or str(name or '')
    want = norm_name(clean)
    if not want:
        return []

    queries = [clean]
    a0 = str(artist or '').split('、')[0].split('&')[0].split('/')[0].strip()
    if a0:
        queries.append((clean + ' ' + a0).strip())

    buckets = []
    lock = threading.Lock()

    def grab(src, kw):
        try:
            lst = SEARCHERS[src](kw, 1, 12)['list']
        except Exception:
            return
        with lock:
            buckets.append(lst)

    ths = []
    for kw in queries:
        for src in SOURCE_ORDER:
            t = threading.Thread(target=grab, args=(src, kw))
            t.daemon = True
            ths.append(t)
    for t in ths:
        t.start()
    for t in ths:
        t.join(timeout=8)

    picks = []
    seen = set()
    for lst in buckets:
        for x in lst:
            nx = norm_name(clean_title(x.get('name'))) or norm_name(x.get('name'))
            if not nx:
                continue
            if not (nx == want or nx in want or want in nx):
                continue
            k = str(x.get('source') or '') + '|' + str(x.get('id') or '')
            if k in seen:
                continue
            seen.add(k)
            picks.append(x)
    picks = picks[:12]
    if not picks:
        return []

    futs = []
    for x in picks:
        try:
            futs.append((x, _POOL.submit(resolve_play_url, x['id'], x['source'], x.get('extra'))))
        except Exception:
            continue

    out = []
    for x, fu in futs:
        try:
            u = fu.result(timeout=5)
        except Exception:
            continue
        if u:
            out.append((u, x.get('duration')))
    return out[:10]


def best_play_url(song_id, source, extra, name, artist, duration):
    """拿一个真能出声的直链；本源的链接不顶用就自动换源、换版本。"""
    key = '%s:%s:%s' % (source or '', song_id, norm_name(name))

    cached = cache_get(key)
    if cached:
        return cached['url']

    # 1) 本源直链，短超时验一下是不是真音频
    try:
        u = resolve_play_url(song_id, source, extra)
        if u:
            ok, final = audio_probe(u, duration, 3.0)
            if ok:
                cache_set(key, final or u)
                return final or u
    except Exception:
        pass

    # 2) 本源不行：换源 + 同名换版本，两路同时找，谁先出声用谁
    cands = []
    jobs = []
    try:
        jobs.append(_POOL.submit(cross_candidates, name, artist, source, duration))
    except Exception:
        pass
    try:
        jobs.append(_POOL.submit(same_song_candidates, name, artist, source))
    except Exception:
        pass

    for job in jobs:
        try:
            cands.extend(job.result(timeout=7) or [])
        except Exception:
            continue

    hit = pick_first_playable(cands, 6.0)
    if hit:
        cache_set(key, hit)
        return hit

    return ''


# ----------------------------------------------------------------------
# 歌曲条目 → 壳认的 vod 结构
# ----------------------------------------------------------------------

def _b64e(text):
    return base64.urlsafe_b64encode(text.encode('utf-8')).decode('ascii').rstrip('=')


def _b64d(text):
    s = str(text or '').strip()
    if not s:
        return ''
    s += '=' * (-len(s) % 4)
    try:
        return base64.urlsafe_b64decode(s.encode('ascii')).decode('utf-8')
    except Exception:
        return ''


def pack_id(item):
    payload = {
        'i': str(item.get('id') or ''),
        's': str(item.get('source') or ''),
        'n': str(item.get('name') or ''),
        'a': str(item.get('artist') or ''),
        'd': item.get('duration') or 0,
    }
    extra = item.get('extra') or {}
    if extra:
        payload['x'] = extra
    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
    return _b64e(raw)


def unpack_id(vid):
    raw = _b64d(vid)
    if raw:
        try:
            d = json.loads(raw)
            if isinstance(d, dict) and d.get('i'):
                return d
        except Exception:
            pass
    # 兜底：壳没走 encode（比如直接塞了个歌曲 id）
    s = str(vid or '').strip()
    if re.match(r'^\d+$', s):
        return {'i': s, 's': 'kuwo', 'n': '', 'a': '', 'd': 0, 'x': {}}
    if re.match(r'^[0-9A-Fa-f]{32}$', s):
        return {'i': s, 's': 'kugou', 'n': '', 'a': '', 'd': 0, 'x': {}}
    return {'i': s, 's': '', 'n': '', 'a': '', 'd': 0, 'x': {}}


def to_vod(item):
    name = str(item.get('name') or '')
    artist = str(item.get('artist') or '')
    album = str(item.get('album') or '')
    src = str(item.get('source') or '')
    return {
        'vod_id': pack_id(item),
        'vod_name': name,
        'vod_pic': str(item.get('cover') or ''),
        'vod_remarks': artist or SOURCE_LABEL.get(src, ''),
        'vod_actor': artist,
        'vod_area': album,
        'vod_lang': SOURCE_LABEL.get(src, ''),
        'vod_year': '',
        'vod_director': '',
        'vod_content': (name + (' - ' + artist if artist else '') +
                        ('  「%s」' % SOURCE_LABEL[src] if src in SOURCE_LABEL else '')),
    }


def to_vod_list(items):
    out = []
    for it in (items or []):
        try:
            out.append(to_vod(it))
        except Exception:
            continue
    return out


def _as_page(v, default=1):
    try:
        n = int(str(v).strip())
        return n if n > 0 else default
    except Exception:
        return default


# ----------------------------------------------------------------------
# Spider：壳要的就是这个类
# ----------------------------------------------------------------------

class Spider(object):

    def __init__(self):
        self.extend = ''

    # 壳初始化时调用，有的壳会塞进来站点扩展配置
    def init(self, extend=''):
        self.extend = extend or ''
        return None

    # 首页分类
    def homeContent(self, filter=None):
        return {'class': list(CATEGORIES), 'filters': {}}

    # 首页直接铺内容（部分壳会调）
    def homeVideoContent(self):
        try:
            items = kuwo_recommend(PAGE_SIZE)
        except Exception:
            items = []
        return {'list': to_vod_list(items)}

    # 分类翻页
    def categoryContent(self, tid='recommend', pg='1', filter=None, extend=None, *args, **kwargs):
        page = _as_page(pg, 1)
        tid = str(tid or 'recommend')
        items = []
        try:
            if tid in ('recommend', '', 'all'):
                items = kuwo_recommend(PAGE_SIZE)
            else:
                # 音源分类本身没有关键词，用榜单铺底，保证点进去不是空的
                items = kuwo_recommend(PAGE_SIZE)
        except Exception:
            items = []
        return {
            'list': to_vod_list(items),
            'page': page,
            'pagecount': 9999 if items else 1,
            'limit': PAGE_SIZE,
            'total': PAGE_SIZE if items else 0,
        }

    # 详情：一首歌就是一条播放地址
    def detailContent(self, ids=None, *args, **kwargs):
        if isinstance(ids, str):
            ids = [ids]
        out = []
        for vid in (ids or []):
            d = unpack_id(vid)
            name = d.get('n') or '未知歌曲'
            artist = d.get('a') or ''
            src = d.get('s') or ''
            item = {
                'vod_id': str(vid),
                'vod_name': name,
                'vod_pic': '',
                'vod_remarks': artist,
                'vod_actor': artist,
                'vod_area': '',
                'vod_director': '',
                'vod_year': '',
                'vod_content': name + (' - ' + artist if artist else ''),
                'vod_play_from': '音乐',
                'vod_play_url': '%s$%s' % (
                    name.replace('$', ' ').replace('#', ' '), str(vid)),
            }
            out.append(item)
        return {'list': out}

    # 搜索
    def searchContent(self, key='', quick=False, pg='1', *args, **kwargs):
        page = 1
        # 有的壳第二个参数直接传页码，不是 quick
        if isinstance(quick, str) and quick.isdigit():
            page = int(quick)
        elif isinstance(quick, int) and not isinstance(quick, bool) and quick > 0:
            page = int(quick)
        else:
            page = _as_page(pg, 1)

        kw = str(key or '').strip()
        if not kw:
            return {'list': []}
        try:
            items = do_search(kw, 'all', page, PAGE_SIZE)['list']
        except Exception:
            items = []
        return {'list': to_vod_list(items)}

    # 播放：返回解析后的直链，壳直接拉流
    def playerContent(self, flag='', vid='', vipFlags=None, *args, **kwargs):
        d = unpack_id(vid)
        sid = d.get('i') or ''
        src = d.get('s') or ''
        name = d.get('n') or ''
        artist = d.get('a') or ''
        dur = d.get('d') or 0
        extra = d.get('x') or {}

        url = ''
        try:
            url = best_play_url(sid, src, extra, name, artist, dur)
        except Exception:
            url = ''

        # 连跨源都拿不到，退回本源直链（壳自己可能带 UA 能放）
        if not url:
            try:
                url = resolve_play_url(sid, src, extra) or ''
            except Exception:
                url = ''

        return {
            'parse': 0,
            'playUrl': '',
            'url': url,
            'header': dict(HEADERS),
        }

    # ---- 下面几个是部分壳用的别名，指向同一套实现 ----
    def search(self, *a, **k):
        return self.searchContent(*a, **k)

    def detail(self, *a, **k):
        return self.detailContent(*a, **k)

    def player(self, *a, **k):
        return self.playerContent(*a, **k)

    def home(self, *a, **k):
        return self.homeContent(*a, **k)

    def category(self, *a, **k):
        return self.categoryContent(*a, **k)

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
