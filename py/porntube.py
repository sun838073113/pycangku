import base64
import hashlib
import json

try:
    from base.spider import BaseSpider
except Exception:
    class BaseSpider:
        pass

try:
    import requests
except Exception:
    requests = None

try:
    from urllib import request as _urlreq
    from urllib import error as _urlerr
except Exception:
    _urlreq = None
    _urlerr = None

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
REFERER = "https://porntube.cool/"
API_HOSTS = [
    "https://v2.cdn199.com",
    "https://v2.kekecdn.net",
    "https://v2.luchu.org",
    "https://v2.madou.ws",
    "https://v2.papapa.biz",
    "https://v2.tianmtv.com",
    "https://v2.xiaoshuo.info",
    "https://v2.xiaoshuo.la",
]
API_KEY = "xxx"
API_VERSION = "260901"
CATEGORIES = [
    ("hot", "当前最热"),
    ("recent", "最近更新"),
    ("high", "站长推荐"),
    ("hd", "会员专享视频"),
    ("recent_hot", "最近加精"),
    ("10mins", "10分钟以上"),
    ("20mins", "20分钟以上"),
    ("month_discuss", "本月讨论"),
    ("month_favs", "本月收藏"),
    ("favs", "收藏最多"),
    ("month_hot", "本月最热"),
    ("last_month_hot", "上月最热"),
    ("c0", "国产传媒全集"),
    ("c1", "麻豆视频"),
    ("c2", "91制片厂"),
    ("c3", "玩偶姐姐"),
    ("c4", "小鸟酱专题"),
    ("c5", "糖心Vlog"),
    ("c6", "天美传媒"),
    ("c7", "蜜桃传媒"),
    ("c8", "皇家华人"),
    ("c9", "星空传媒"),
    ("ca", "精东影业"),
    ("cc", "成人头条"),
    ("cd", "乌鸦传媒"),
    ("cl", "开心鬼传媒"),
    ("japan", "日本高清AV"),
    ("banana", "汝工作室"),
    ("swag", "台湾Swag全集"),
    ("torture_all", "重口系列"),
    ("gcsm", "国产SM[全集]"),
    ("pissvids", "欧美重口 (pissvids)"),
]

_SBOX = (
    0x63, 0x7c, 0x77, 0x7b, 0xf2, 0x6b, 0x6f, 0xc5, 0x30, 0x01, 0x67, 0x2b, 0xfe, 0xd7, 0xab, 0x76,
    0xca, 0x82, 0xc9, 0x7d, 0xfa, 0x59, 0x47, 0xf0, 0xad, 0xd4, 0xa2, 0xaf, 0x9c, 0xa4, 0x72, 0xc0,
    0xb7, 0xfd, 0x93, 0x26, 0x36, 0x3f, 0xf7, 0xcc, 0x34, 0xa5, 0xe5, 0xf1, 0x71, 0xd8, 0x31, 0x15,
    0x04, 0xc7, 0x23, 0xc3, 0x18, 0x96, 0x05, 0x9a, 0x07, 0x12, 0x80, 0xe2, 0xeb, 0x27, 0xb2, 0x75,
    0x09, 0x83, 0x2c, 0x1a, 0x1b, 0x6e, 0x5a, 0xa0, 0x52, 0x3b, 0xd6, 0xb3, 0x29, 0xe3, 0x2f, 0x84,
    0x53, 0xd1, 0x00, 0xed, 0x20, 0xfc, 0xb1, 0x5b, 0x6a, 0xcb, 0xbe, 0x39, 0x4a, 0x4c, 0x58, 0xcf,
    0xd0, 0xef, 0xaa, 0xfb, 0x43, 0x4d, 0x33, 0x85, 0x45, 0xf9, 0x02, 0x7f, 0x50, 0x3c, 0x9f, 0xa8,
    0x51, 0xa3, 0x40, 0x8f, 0x92, 0x9d, 0x38, 0xf5, 0xbc, 0xb6, 0xda, 0x21, 0x10, 0xff, 0xf3, 0xd2,
    0xcd, 0x0c, 0x13, 0xec, 0x5f, 0x97, 0x44, 0x17, 0xc4, 0xa7, 0x7e, 0x3d, 0x64, 0x5d, 0x19, 0x73,
    0x60, 0x81, 0x4f, 0xdc, 0x22, 0x2a, 0x90, 0x88, 0x46, 0xee, 0xb8, 0x14, 0xde, 0x5e, 0x0b, 0xdb,
    0xe0, 0x32, 0x3a, 0x0a, 0x49, 0x06, 0x24, 0x5c, 0xc2, 0xd3, 0xac, 0x62, 0x91, 0x95, 0xe4, 0x79,
    0xe7, 0xc8, 0x37, 0x6d, 0x8d, 0xd5, 0x4e, 0xa9, 0x6c, 0x56, 0xf4, 0xea, 0x65, 0x7a, 0xae, 0x08,
    0xba, 0x78, 0x25, 0x2e, 0x1c, 0xa6, 0xb4, 0xc6, 0xe8, 0xdd, 0x74, 0x1f, 0x4b, 0xbd, 0x8b, 0x8a,
    0x70, 0x3e, 0xb5, 0x66, 0x48, 0x03, 0xf6, 0x0e, 0x61, 0x35, 0x57, 0xb9, 0x86, 0xc1, 0x1d, 0x9e,
    0xe1, 0xf8, 0x98, 0x11, 0x69, 0xd9, 0x8e, 0x94, 0x9b, 0x1e, 0x87, 0xe9, 0xce, 0x55, 0x28, 0xdf,
    0x8c, 0xa1, 0x89, 0x0d, 0xbf, 0xe6, 0x42, 0x68, 0x41, 0x99, 0x2d, 0x0f, 0xb0, 0x54, 0xbb, 0x16,
)
_INV_SBOX = [0] * 256
for _i, _v in enumerate(_SBOX):
    _INV_SBOX[_v] = _i
_RCON = (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36, 0x6c, 0xd8, 0xab, 0x4d)


def _gmul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        hi = a & 0x80
        a = (a << 1) & 0xff
        if hi:
            a ^= 0x1b
        b >>= 1
    return r


def _expand_key(key):
    nk = 8
    nr = 14
    w = []
    for i in range(nk):
        w.append(list(key[4 * i:4 * i + 4]))
    for i in range(nk, 4 * (nr + 1)):
        temp = list(w[i - 1])
        if i % nk == 0:
            temp = [_SBOX[temp[1]] ^ _RCON[i // nk - 1], _SBOX[temp[2]], _SBOX[temp[3]], _SBOX[temp[0]]]
        elif i % nk == 4:
            temp = [_SBOX[x] for x in temp]
        w.append([w[i - nk][j] ^ temp[j] for j in range(4)])
    return w, nr


def _add_round_key(state, w, rnd):
    for c in range(4):
        word = w[4 * rnd + c]
        for r in range(4):
            state[4 * c + r] ^= word[r]


def _inv_shift_rows(state):
    out = [0] * 16
    for r in range(4):
        for c in range(4):
            out[4 * c + r] = state[4 * ((c - r) % 4) + r]
    return out


def _inv_mix_columns(state):
    out = [0] * 16
    for c in range(4):
        col = state[4 * c:4 * c + 4]
        out[4 * c + 0] = _gmul(col[0], 14) ^ _gmul(col[1], 11) ^ _gmul(col[2], 13) ^ _gmul(col[3], 9)
        out[4 * c + 1] = _gmul(col[0], 9) ^ _gmul(col[1], 14) ^ _gmul(col[2], 11) ^ _gmul(col[3], 13)
        out[4 * c + 2] = _gmul(col[0], 13) ^ _gmul(col[1], 9) ^ _gmul(col[2], 14) ^ _gmul(col[3], 11)
        out[4 * c + 3] = _gmul(col[0], 11) ^ _gmul(col[1], 13) ^ _gmul(col[2], 9) ^ _gmul(col[3], 14)
    return out


def _aes256_decrypt_block(block, w, nr):
    state = list(block)
    _add_round_key(state, w, nr)
    for rnd in range(nr - 1, 0, -1):
        state = _inv_shift_rows(state)
        state = [_INV_SBOX[x] for x in state]
        _add_round_key(state, w, rnd)
        state = _inv_mix_columns(state)
    state = _inv_shift_rows(state)
    state = [_INV_SBOX[x] for x in state]
    _add_round_key(state, w, 0)
    return bytes(state)


def _evp_key_iv(password, salt):
    out = b""
    prev = b""
    while len(out) < 48:
        prev = hashlib.md5(prev + password + salt).digest()
        out += prev
    return out[:32], out[32:48]


def _cryptojs_decrypt(text):
    raw = base64.b64decode(text)
    if raw[:8] != b"Salted__":
        return None
    salt = raw[8:16]
    data = raw[16:]
    key, iv = _evp_key_iv(API_KEY.encode(), salt)
    w, nr = _expand_key(key)
    plain = b""
    for i in range(0, len(data), 16):
        block = data[i:i + 16]
        if len(block) != 16:
            return None
        dec = _aes256_decrypt_block(block, w, nr)
        prev = data[i - 16:i] if i > 0 else iv
        plain += bytes([dec[j] ^ prev[j] for j in range(16)])
    if not plain:
        return None
    pad = plain[-1]
    if pad < 1 or pad > 16:
        return None
    return plain[:-pad]


def _post_json(url, payload):
    data = json.dumps(payload).encode()
    if requests is not None:
        try:
            r = requests.post(url, data=data, headers={"Content-Type": "application/json", "User-Agent": UA, "Referer": REFERER}, timeout=15)
            if r.status_code == 200:
                return r.text
        except Exception:
            pass
    if _urlreq is not None:
        try:
            req = _urlreq.Request(url, data=data, headers={"Content-Type": "application/json", "User-Agent": UA, "Referer": REFERER}, method="POST")
            with _urlreq.urlopen(req, timeout=15) as resp:
                return resp.read().decode("utf-8", "ignore")
        except Exception:
            return None
    return None


def _api(url_path, extra):
    base = {
        "app": "porntube.cool",
        "isStandalone": False,
        "theLink": "novaluenull",
        "uuid": "novalue",
        "url": url_path,
        "version": API_VERSION,
        "deviceInfo": {},
    }
    base.update(extra or {})
    for host in API_HOSTS:
        try:
            raw = _post_json(host + "/js", base)
            if not raw:
                continue
            obj = json.loads(raw)
            cipher = obj.get("r")
            if not cipher:
                continue
            plain = _cryptojs_decrypt(cipher)
            if plain is None:
                continue
            return json.loads(plain.decode("utf-8", "ignore"))
        except Exception:
            continue
    return None


def _vod(item):
    if not isinstance(item, dict):
        return None
    pics = item.get("thumbnails") or item.get("thumbNails") or []
    pic = pics[0] if pics else ""
    remarks = ""
    dur = item.get("durationStr") or ""
    views = item.get("views")
    if dur:
        remarks = dur
    if views is not None:
        remarks = (remarks + " | " if remarks else "") + str(views)
    return {
        "vod_id": str(item.get("id") or item.get("vId") or ""),
        "vod_name": item.get("title") or "",
        "vod_pic": pic,
        "vod_actor": item.get("user") or "",
        "vod_remarks": remarks,
    }


def _vod_list(items):
    out = []
    if isinstance(items, list):
        for item in items:
            v = _vod(item)
            if v and v["vod_id"]:
                out.append(v)
    return out


def _to_int(value, default=1):
    try:
        return int(value)
    except Exception:
        try:
            return int(float(value))
        except Exception:
            return default


def _norm_id(value):
    s = str(value)
    if "$" in s:
        s = s.split("$", 1)[1] if s.split("$", 1)[1].startswith("http") else s.split("$")[-1]
    if "," in s:
        s = s.split(",")[0]
    return s.strip()


class Spider(BaseSpider):
    def getName(self):
        return "PornTube"

    def getDependence(self):
        return []

    def init(self, extend=None):
        pass

    def destroy(self):
        pass

    def homeContent(self, filter=None):
        classes = [{"type_id": tid, "type_name": name} for tid, name in CATEGORIES]
        items = _vod_list(_api("/sevenVideos?page=1&type=hot", {}))
        return {"class": classes, "list": items}

    def homeVideoContent(self):
        items = _vod_list(_api("/sevenVideos?page=1&type=hot", {}))
        return {"list": items}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        pg = _to_int(pg, 1)
        if pg < 1:
            pg = 1
        tid = str(tid or "hot")
        items = _vod_list(_api("/sevenVideos?page=" + str(pg) + "&type=" + tid, {}))
        return {"list": items, "page": pg, "pagecount": pg + 1 if len(items) >= 24 else pg, "limit": 24, "total": 0}

    def detailContent(self, ids):
        if isinstance(ids, (list, tuple)):
            raw = ids[0] if ids else ""
        else:
            raw = ids
        vid = _norm_id(raw)
        detail = _api("/sevenVideos/" + vid, {"url_search": ""})
        if not isinstance(detail, dict) or not detail.get("id"):
            return {"list": []}
        pics = detail.get("thumbnails") or []
        pic = pics[0] if pics else ""
        urls = detail.get("m3u8s") or []
        if detail.get("m3u8") and detail.get("m3u8") not in urls:
            urls = urls + [detail.get("m3u8")]
        play = "#".join("线路" + str(i + 1) + "$" + u for i, u in enumerate(urls))
        remarks = detail.get("durationStr") or ""
        if detail.get("views") is not None:
            remarks = (remarks + " | " if remarks else "") + str(detail.get("views"))
        if detail.get("size"):
            remarks = (remarks + " | " if remarks else "") + str(detail.get("size"))
        vod = {
            "vod_id": str(detail.get("id")),
            "vod_name": detail.get("title") or "",
            "vod_pic": pic,
            "vod_actor": detail.get("user") or "",
            "vod_remarks": remarks,
            "vod_content": remarks,
            "vod_play_from": "在线播放",
            "vod_play_url": play,
        }
        return {"list": [vod]}

    def searchContent(self, key, quick=False, pg=1):
        pg = _to_int(pg, 1)
        if pg < 1:
            pg = 1
        body = {
            "page": pg,
            "keywords": key or "",
            "filterCategory": "",
            "filterTimeInDays": "",
            "filterViews": "",
            "filterDurationInMins": "",
            "sortBy": "time",
            "keywordLogic": "or",
        }
        items = _vod_list(_api("/searchSevenVideos", body))
        return {"list": items, "page": pg, "pagecount": pg + 1 if len(items) >= 24 else pg, "limit": 24, "total": 0}

    def playerContent(self, flag, id, vipFlags=None):
        raw = str(id or "")
        url = raw
        if "$" in raw:
            tail = raw.split("$", 1)[1]
            if tail.startswith("http"):
                url = tail
        if not url.startswith("http"):
            vid = _norm_id(raw)
            detail = _api("/sevenVideos/" + vid, {"url_search": ""})
            if isinstance(detail, dict):
                urls = detail.get("m3u8s") or []
                if urls:
                    url = urls[0]
                elif detail.get("m3u8"):
                    url = detail.get("m3u8")
        header = {"User-Agent": UA, "Referer": REFERER}
        return {"parse": 0, "playUrl": url, "url": url, "header": header}

    def localProxy(self, param):
        return [404, "text/plain", b"", {}]

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return u.endswith(".m3u8") or u.endswith(".mp4") or u.endswith(".mov") or u.endswith(".mkv") or ".m3u8?" in u or ".mp4?" in u

    def manualVideoCheck(self, *args, **kwargs):
        url = ""
        if args:
            url = str(args[0] or "")
        return self.isVideoFormat(url)

    def action(self, *args, **kwargs):
        return {}
