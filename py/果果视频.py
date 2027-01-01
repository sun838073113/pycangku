# -*- coding: utf-8 -*-
"""
1. 站点形态：原生 Android APP（com.grass.mh，平台代號 dle）逆向寫源；分類/列表/詳情/搜索走 JSON API，
   響應 encData 為 AES-CBC（key=iv=token[2:18]）；播放走站內 m3u8 decode 接口回 AES-128 清單。
2. 播放链路：①動態域名 dle.json 下發基址池，逐個驗 /api/sys/live；②遊客登錄
   POST /api/user/traveler/{path}/login，body AES-ECB 加密 encStr，path/key 由時間戳+uuid 派生；
   ③詳情 getVideoById 取 videoUrl/authKey/cdnList；④player 回 localProxy 清單地址，
   由源內帶完整 APP header 拉 /api/m3u8/decode/dynamic?path={videoUrl}（缺 header 回 200 空體，
   宿主播放器不透傳 Authorization/deviceId/t/s，直交 dynamic 必空清單，實機驗證），
   預覽路徑尾綴 -0-10.m3u8 剝除後回正片清單；判據 EXTINF 總時長與 playTime 對賬；
   坑：av/authPath 對 canWatch=false 只回預覽，dynamic 才是正片路；分片/KEY 絕對地址交播放器直連，
   分片/KEY 需 UA（無 UA 403），player header 只留 UA；清單代理內探首分片，死線自動換 cdn。
3. 列表解析手法：getClassifyVideos?pageSize=20&page=&classifyId=&type=（1 最新/2 熱門），
   total 為官方全量；卡片 coverImg/authCoverImg 為 list，圖片僅前 100 字節 XOR 加密
   （ImageCryptUtils.xorEncode(bytes,100,key) 逆向確認，全檔 XOR 會把海報解成花圖），
   走 localProxy 只解前 100 字節並按魔數回 ctype，domain 424/XML 時換 authDomain/備用圖片域重試。
4. 分类手法：classifyList 實拉 15 分類靜態硬編碼（home 零網路），篩選 type 兩值逐組實測出片且互不重疊。
5. 典型故障与定位：①列表全空→先查動態域名是否輪換（dle.json）與 token 是否過期重登；
   ②播放空清單→dynamic 缺完整 header（須源內代理拉清單）或 videoUrl 預覽尾綴未剝；
   ③海報花圖/不出→XOR 解過頭（只解前 100 字節）或圖片域 424 回 XML 須換域；
   ④詳情 canWatch=false→reasonType 2 付費/3 次數，dynamic+剝尾綴仍回正片，勿退預覽；
   ⑤videoUrl=".m3u8" 且 playTime 空→站方遮罩條目（新帳號同樣遮罩），無路徑可取，remarks 標需 VIP/次數；
   ⑥首屏 homeVideo/首分類空→冷啟動登錄+任務阻塞，任務改背景執行、空結果重登重試一次。
6. 约束：成人源代號檔名、日志只打 stage/計數/布爾；設備種子存宿主持久儲存跨實例同一帳號，token 不落盤；
   每日任務積分自動領取（status=2），積分足夠且非 VIP 時自動兌換；簽到需 VIP 不強行。
   補充：分流判定原生無殼（dex 明文、無 Flutter/libapp），Unicorn 觸發六項全未命中，不需原生模擬。
   補充：渠道三來源已查——簽名塊無 VasDolly、manifest meta 不參與登錄、遊客登錄不帶 chCode 實測通。
   補充：請求 header 全集逐字對齊 APP（deviceId/t/s/Authorization/UA 尾綴），缺一可能回空或 400。
   補充：搜索 searchType=1 視頻、2 動態、3 空；本源只取視頻，關鍵詞原樣傳不做繁簡轉換。
   補充：短視頻分類實拉 total=0 不收錄，避免空分類；專題 station 不作一級分類。
   補充：清單形態 AES-128 KEY 絕對地址、分片絕對地址、無廣告目錄證據，故 AdFilter none 不套代理。
   補充：海報 XOR key 見 UiBuildConfig，只解前 100 字節，解密後以 PIL 完整解碼驗證（非只看魔數）。
"""

import base64
import hashlib
import json
import re
import threading
import time
import uuid
from urllib.parse import quote, unquote, urlparse, parse_qsl, urljoin
from base.spider import Spider as BaseSpider

try:
    from Crypto.Cipher import AES as _CryptoAES
except Exception:
    _CryptoAES = None


# ---- 純 Python AES 兜底（宿主無 Crypto 時用；ECB/CBC 加解密）----
_SBOX = []
_INV_SBOX = [0] * 256
_RCON = [1, 2, 4, 8, 16, 32, 64, 128, 27, 54]


def _init_sbox():
    if _SBOX:
        return
    p = q = 1
    sbox = [0] * 256
    while True:
        p = p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)
        q ^= (q << 1) & 0xFF
        q ^= (q << 2) & 0xFF
        q ^= (q << 4) & 0xFF
        q &= 0xFF
        if q & 0x80:
            q ^= 0x09
        q &= 0xFF
        x = q
        s = q
        for _ in range(4):
            s = ((s << 1) | (s >> 7)) & 0xFF
            x ^= s
        sbox[p] = (x ^ 0x63) & 0xFF
        if p == 1:
            break
    sbox[0] = 0x63
    _SBOX.extend(sbox)
    for i, v in enumerate(sbox):
        _INV_SBOX[v] = i


def _xtime(a):
    return ((a << 1) ^ (0x1B if a & 0x80 else 0)) & 0xFF


def _gmul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _xtime(a)
        b >>= 1
    return r


class Spider(BaseSpider):
    _host = ""
    _token = ""
    _uid = ""
    _device = ""
    _economy_day = ""
    _img_domain = ""
    _auth_img_domain = ""
    _lock = threading.Lock()
    _playlist_cache = {}

    CLASSES = [(14, '力推'), (16, '甜萌'), (38, '短视频'), (26, '乱伦'), (31, '最新'), (18, '网黄'), (20, '猎奇'), (17, '动漫'), (15, '国产'), (19, '岛国'), (22, '偷窥'), (21, '综艺'), (23, '厂牌'), (27, '三级'), (24, '海外')]
    CONFIG_URLS = [
        "https://d2kdbhhom9x2pv.cloudfront.net/dle.json",
        "https://tc-bj-alijs-1324672756.cos.ap-beijing.myqcloud.com/dle.json",
    ]
    FALLBACK_HOSTS = [
        "https://xM2QQbX.i9mkkgge.work",
        "https://b9xgRAC.be47vqcn.work",
        "https://CV8gRXW.20i4ze60.work",
    ]
    IMG_KEY = b"2020-zq3-888"
    IMG_XOR_LEN = 100
    IMG_FALLBACK_DOMAINS = [
        "https://ivc2zvlu1n4x.dcjrsb.com",
        "https://9jf2fw7ok73h.asigoo.com",
        "https://u53zvdsuiqvv.kgjci.com",
    ]

    def __init__(self):
        self.extend = ""
        self.classes = [{"type_id": str(c[0]), "type_name": c[1]} for c in self.CLASSES]
        filt = [{"key": "type", "name": "排序", "value": [
            {"n": "最新", "v": "1"}, {"n": "热门", "v": "2"}]}]
        self.filters = {str(c[0]): filt for c in self.CLASSES}

    def getName(self):
        return "dle"

    def init(self, extend=""):
        self.extend = extend or ""

    # ---------- 基礎 ----------
    @staticmethod
    def _parse_extend(extend):
        if not extend:
            return {}
        if isinstance(extend, dict):
            return extend
        s = str(extend).strip().strip("{}")
        out = {}
        for part in re.split(r"[,;]", s):
            if "=" in part:
                k, v = part.split("=", 1)
                out[k.strip().strip("\"'")] = v.strip().strip("\"'")
        return out

    @staticmethod
    def _norm_ids(ids):
        if ids is None:
            return ""
        if isinstance(ids, (list, tuple)):
            if not ids:
                return ""
            ids = ids[0]
        if isinstance(ids, bytes):
            ids = ids.decode("utf-8", errors="ignore")
        return str(ids).strip()

    def _log(self, stage, ok, n=0):
        try:
            self.log({"stage": stage, "ok": bool(ok), "n": int(n)})
        except Exception:
            pass

    def _device_id(self):
        if Spider._device:
            return Spider._device
        dev = ""
        try:
            dev = str(self.getCache("dle_device") or "")
        except Exception:
            dev = ""
        if not dev:
            dev = hashlib.md5(uuid.uuid4().hex.encode()).hexdigest()
            try:
                self.setCache("dle_device", dev)
            except Exception:
                pass
        Spider._device = dev
        return dev

    def _headers(self):
        t = str(int(time.time() * 1000))
        ua = ("Mozilla/5.0 (Linux; Android 14; 23113RKC6C) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0.6099.43 Mobile Safari/537.36"
              ";SuiRui/sly/ver=1.0.9")
        if Spider._uid:
            ua += ";uid=" + Spider._uid
        ua += ";dataTime=" + t + ";package=com.sina.weibo.d11162767264152609"
        h = {"Content-Type": "application/json", "Accept": "application/json",
             "appVersion": "1.0.9", "deviceId": self._device_id(), "device": "Android",
             "deviceBrand": "POCO", "deviceModel": "23113RKC6C", "systemVersion": "14",
             "systemName": "Android", "t": t,
             "s": hashlib.md5(t[3:8].encode()).hexdigest(), "User-Agent": ua}
        if Spider._token:
            h["Authorization"] = Spider._token
        return h

    def _fetch(self, url, data=None, timeout=20):
        if data is not None:
            return self.post(url, data=data, headers=self._headers(), timeout=timeout)
        return self.fetch(url, headers=self._headers(), timeout=timeout)

    @staticmethod
    def _resp_text(resp):
        try:
            return resp.text or ""
        except Exception:
            try:
                return resp.content.decode("utf-8", "ignore")
            except Exception:
                return ""

    @staticmethod
    def _resp_bytes(resp):
        try:
            c = resp.content
            if isinstance(c, bytes):
                return c
        except Exception:
            pass
        return Spider._resp_text(resp).encode("utf-8", "ignore")

    def _ensure_host(self):
        if Spider._host:
            return Spider._host
        ext = self._parse_extend(self.extend)
        candidates = []
        if ext.get("host"):
            candidates.append(str(ext["host"]).rstrip("/"))
        for cfg in self.CONFIG_URLS:
            try:
                r = self.fetch(cfg, headers={"User-Agent": "Mozilla/5.0"}, timeout=12)
                arr = json.loads(self._resp_text(r))
                if isinstance(arr, list):
                    candidates.extend(str(x).rstrip("/") for x in arr if x)
                    break
            except Exception:
                continue
        candidates.extend(self.FALLBACK_HOSTS)
        seen = set()
        for host in candidates:
            if host in seen:
                continue
            seen.add(host)
            try:
                r = self.fetch(host + "/api/sys/live", headers=self._headers(), timeout=12)
                j = json.loads(self._resp_text(r))
                if j.get("code") == 200:
                    Spider._host = host
                    self._log("host", True)
                    return host
            except Exception:
                continue
        Spider._host = candidates[0] if candidates else self.FALLBACK_HOSTS[0]
        self._log("host", False)
        return Spider._host

    def _login(self):
        host = self._ensure_host()
        dev = self._device_id()
        ts = int(time.time())
        path = format(ts, "x").rjust(8, "0")[:8] + uuid.uuid4().hex[:16]
        off = ts % 8
        key = path[off:off + 16][::-1].encode()
        body = {"deviceId": dev, "bza": dev[len(dev) // 2], "code": ""}
        enc = base64.b64encode(_aes_ecb_encrypt(key, json.dumps(body).encode())).decode()
        try:
            r = self._fetch(host + "/api/user/traveler/" + path + "/login",
                            data=json.dumps({"encStr": enc}))
            j = json.loads(self._resp_text(r))
            if j.get("code") == 200 and j.get("data"):
                dec = _aes_ecb_decrypt(key, base64.b64decode(j["data"]))
                user = json.loads(dec.decode("utf-8", "ignore"))
                Spider._token = str(user.get("token") or "")
                Spider._uid = str(user.get("userId") or "")
                if user.get("imgDomain"):
                    Spider._img_domain = str(user["imgDomain"])
                self._log("login", bool(Spider._token))
                return bool(Spider._token)
        except Exception as e:
            self._log("login", False)
            try:
                self.log({"stage": "login_err", "error": type(e).__name__})
            except Exception:
                pass
        return False

    def _ensure_login(self):
        if Spider._token:
            return True
        with Spider._lock:
            if Spider._token:
                return True
            return self._login()

    def _unwrap(self, resp):
        try:
            j = json.loads(self._resp_text(resp))
        except Exception:
            return None, 0
        code = j.get("code")
        if j.get("encData") and Spider._token:
            try:
                k = Spider._token[2:18].encode()
                dec = _aes_cbc_decrypt(k, k, base64.b64decode(j["encData"]))
                return json.loads(dec.decode("utf-8", "ignore")), code
            except Exception:
                return None, code
        return j.get("data"), code

    def _api(self, path, body=None):
        data = json.dumps(body) if body is not None else None
        for attempt in range(2):
            try:
                self._ensure_login()
                resp = self._fetch(self._ensure_host() + path, data=data)
                out, code = self._unwrap(resp)
            except Exception:
                out, code = None, 0
            if out is not None and code not in (1001, 1003, 302):
                return out
            if attempt == 0:
                # 首呼空結果多為冷啟動 token/host 未就緒：清 token 重登、必要時換 host 再試一次
                with Spider._lock:
                    Spider._token = ""
                    Spider._uid = ""
                    if code == 0:
                        Spider._host = ""
        return out

    def _economy(self):
        # 背景執行，不阻塞首屏列表（冷啟動同步跑任務曾令 homeVideo/首分類空回）
        day = time.strftime("%Y-%m-%d")
        with Spider._lock:
            if Spider._economy_day == day:
                return
            Spider._economy_day = day
        try:
            t = threading.Thread(target=self._economy_run, daemon=True)
            t.start()
        except Exception:
            pass

    def _economy_run(self):
        try:
            info = self._api("/api/signIn/findInfo") or {}
            data = info.get("data") or {}
            for m in data.get("missionList") or []:
                if m.get("status") == 2:
                    self._api("/api/signIn/receiveIntegral", {"id": m.get("missionId")})
            info = self._api("/api/signIn/findInfo") or {}
            data = info.get("data") or {}
            integral = int(data.get("integral") or 0)
            user = self._api("/api/user/base/info") or {}
            if integral >= 50 and not int(user.get("vipRemainderDays") or 0):
                ex = self._api("/api/signIn/getExchangeList") or {}
                tiers = sorted(ex.get("data") or [], key=lambda x: int(x.get("integral") or 0))
                affordable = [x for x in tiers if int(x.get("integral") or 0) <= integral]
                if affordable:
                    self._api("/api/signIn/exchange",
                              {"exchangeId": affordable[-1].get("exchangeId")})
            self._log("economy", True, integral)
        except Exception:
            self._log("economy", False)

    # ---------- 卡片 ----------
    def _pic(self, item, domain, auth_domain=""):
        cover = item.get("coverImg") or item.get("authCoverImg") or item.get("verticalImg") or ""
        if isinstance(cover, list):
            cover = cover[0] if cover else ""
        cover = str(cover or "")
        if not cover:
            return ""
        if cover.startswith("http"):
            return self._proxy_url({"url": cover, "img": "1"}, "cover.webp")
        path = "/" + cover.lstrip("/")
        url = (domain or Spider._img_domain or "").rstrip("/") + path
        params = {"url": url, "img": "1"}
        alt_dom = (auth_domain or Spider._auth_img_domain or "").rstrip("/")
        if alt_dom and alt_dom + path != url:
            params["alt"] = alt_dom + path
        return self._proxy_url(params, "cover.webp")

    def _proxy_url(self, params, tail=""):
        try:
            base = str(self.getProxyUrl() or "").strip().rstrip("?&")
        except Exception:
            base = ""
        if not base:
            return str(params.get("url") or "")
        keys = [kv.split("=", 1)[0] for kv in urlparse(base).query.split("&") if kv]
        qs = "&".join(k + "=" + quote(str(v), safe="") for k, v in params.items())
        if tail:
            qs += "&file=" + quote(tail, safe="")
        if "do" not in keys:
            qs = "do=py&" + qs
        url = base + ("&" if "?" in base else "?") + qs
        return url

    @staticmethod
    def _fmt_time(sec):
        try:
            sec = int(sec or 0)
        except Exception:
            return ""
        if sec <= 0:
            return ""
        h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
        return ("%d:%02d:%02d" % (h, m, s)) if h else ("%d:%02d" % (m, s))

    def _card(self, item, domain, auth_domain=""):
        vid = str(item.get("videoId") or "")
        title = str(item.get("title") or "").replace("$", " ").replace("#", " ").strip()
        remarks = self._fmt_time(item.get("playTime"))
        price = item.get("price") or 0
        try:
            if float(price) > 0:
                remarks = (remarks + " " if remarks else "") + str(int(float(price))) + "币"
        except Exception:
            pass
        if not item.get("playTime") and len(str(item.get("videoUrl") or "")) <= 6:
            remarks = (remarks + " " if remarks else "") + "需VIP/次数"
        return {"vod_id": vid, "vod_name": title,
                "vod_pic": self._pic(item, domain, auth_domain),
                "vod_remarks": remarks}

    def _cards(self, payload):
        if not isinstance(payload, dict):
            return [], 0
        items = payload.get("data") or payload.get("videoList") or []
        domain = payload.get("domain") or ""
        auth_domain = payload.get("authDomain") or ""
        if domain:
            Spider._img_domain = domain
        if auth_domain:
            Spider._auth_img_domain = auth_domain
        if not domain:
            domain = auth_domain
        out, seen = [], set()
        for it in items:
            if not isinstance(it, dict):
                continue
            vid = str(it.get("videoId") or "")
            if not vid or vid in seen:
                continue
            seen.add(vid)
            out.append(self._card(it, domain, auth_domain))
        total = payload.get("total")
        if total is None:
            total = payload.get("count") or len(out)
        return out, int(total or 0)

    # ---------- 介面 ----------
    def homeContent(self, filter):
        return {"class": self.classes, "filters": self.filters if filter else {}}

    def homeVideoContent(self):
        try:
            self._economy()
            payload = self._api("/api/video/getClassifyVideos?pageSize=20&page=1&classifyId="
                                + str(self.CLASSES[0][0]) + "&type=1")
            cards, _ = self._cards(payload)
            return {"list": cards}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg or 1)
        ext = self._parse_extend(extend)
        typ = str(ext.get("type") or "1")
        if typ not in ("1", "2"):
            typ = "1"
        try:
            self._economy()
            payload = self._api("/api/video/getClassifyVideos?pageSize=20&page=%d&classifyId=%s&type=%s"
                                % (page, quote(str(tid)), typ))
            cards, total = self._cards(payload)
            if not cards and page == 1:
                payload = self._api("/api/video/getClassifyVideos?pageSize=20&page=1&classifyId=%s&type=%s"
                                    % (quote(str(tid)), typ))
                cards, total = self._cards(payload)
            pagecount = min((total + 19) // 20, 1000) if total else page  # 深頁上限：實測 page>~1100 服務端回空，pagecount 封頂 1000 防翻到空頁，total 仍官方全量
            return {"list": cards, "page": page, "pagecount": max(pagecount, 1),
                    "limit": 20, "total": total}
        except Exception:
            return {"list": [], "page": page, "pagecount": page, "limit": 20, "total": 0}

    def searchContent(self, key, quick, pg="1"):
        page = int(pg or 1)
        try:
            payload = self._api("/api/search/keyWord/new?pageSize=20&page=%d&searchWord=%s&searchType=1"
                                % (page, quote(str(key or ""))))
            cards, total = self._cards(payload)
            return {"list": cards, "page": page,
                    "pagecount": max((total + 19) // 20, 1), "limit": 20, "total": total}
        except Exception:
            return {"list": [], "page": page}

    def detailContent(self, ids):
        raw = self._norm_ids(ids)
        if not raw:
            return {"list": []}
        vid = raw.split("$")[-1].split("|")[0].strip()
        try:
            det = self._api("/api/video/getVideoById?videoId=" + quote(vid))
            if not isinstance(det, dict) or not det.get("videoId"):
                raise ValueError("empty detail")
            pic = self._pic(det, Spider._img_domain, Spider._auth_img_domain) if det.get("coverImg") else ""
            tags = det.get("tagTitles") or []
            if isinstance(tags, list):
                tag_str = ",".join(str(x.get("name") if isinstance(x, dict) else x) for x in tags)
            else:
                tag_str = str(tags)
            classify = det.get("classify") or {}
            remarks = self._fmt_time(det.get("playTime"))
            price = det.get("payablePrice") or det.get("price") or 0
            try:
                if float(price) > 0 and not det.get("purchased"):
                    remarks = (remarks + " " if remarks else "") + str(int(float(price))) + "币"
            except Exception:
                pass
            if len(str(det.get("videoUrl") or "")) <= 6:
                remarks = (remarks + " " if remarks else "") + "需VIP/次数"
            lines, urls = [], []
            cdn_list = det.get("cdnList") or []
            seen = set()
            for c in cdn_list:
                if not isinstance(c, dict):
                    continue
                line = str(c.get("line") or "EO专线")
                cid = str(c.get("id") or "")
                name = line if line not in seen else line + cid[-2:]
                seen.add(line)
                lines.append(name)
                urls.append("正片$" + vid + "|" + cid)
            if not lines:
                lines, urls = ["EO专线"], ["正片$" + vid]
            vod = {"vod_id": vid,
                   "vod_name": str(det.get("title") or "").replace("$", " ").strip(),
                   "vod_pic": pic, "vod_remarks": remarks,
                   "vod_year": str(det.get("createdAt") or "")[:4],
                   "vod_area": "", "vod_actor": str(det.get("nickName") or ""),
                   "vod_director": "",
                   "vod_content": tag_str,
                   "type_name": str(classify.get("classifyTitle") or "") if isinstance(classify, dict) else "",
                   "vod_play_from": "$$$".join(lines),
                   "vod_play_url": "$$$".join(urls)}
            return {"list": [vod]}
        except Exception:
            self._log("detail", False)
            return {"list": [{"vod_id": vid, "vod_name": "视频", "vod_pic": "",
                              "vod_remarks": "", "vod_content": "",
                              "vod_play_from": "EO专线", "vod_play_url": "正片$" + vid}]}

    _PLAYER_UA = ("Mozilla/5.0 (Linux; Android 14; 23113RKC6C) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.6099.43 Mobile Safari/537.36")

    def playerContent(self, flag, id, vipFlags):
        raw = self._norm_ids(id)
        pid = raw.split("$")[-1].strip()
        vid = pid.split("|")[0].strip()
        cdn_id = pid.split("|", 1)[1].strip() if "|" in pid else ""
        # dynamic 清單缺完整 APP header 回 200 空體，宿主播放器不透傳自定義 header，
        # 故清單走 localProxy 由源內帶 header 拉取；分片/KEY 絕對地址直連，只需 UA。
        proxy = self._proxy_url({"m3u8": "1", "vid": vid, "cdn": cdn_id}, "index.m3u8")
        if "proxy" in proxy or "do=py" in proxy:
            self._log("player", True)
            return {"parse": 0, "url": proxy,
                    "header": {"User-Agent": self._PLAYER_UA}}
        try:
            det = self._api("/api/video/getVideoById?videoId=" + quote(vid))
            path = re.sub(r"-\d+-\d+(\.m3u8)$", r"\1", str((det or {}).get("videoUrl") or ""))
            url = self._ensure_host() + "/api/m3u8/decode/dynamic?path=" + path
            if cdn_id:
                url += "&id=" + quote(cdn_id)
            header = self._headers()
            header.pop("Content-Type", None)
            header.pop("Accept-Encoding", None)
            return {"parse": 0, "url": url, "header": header}
        except Exception:
            self._log("player", False)
            return {"parse": 0, "url": "", "header": {"User-Agent": self._PLAYER_UA}}

    def _fetch_playlist(self, vid, cdn_id):
        """源內帶完整 header 拉 dynamic 清單；回 (playlist_bytes, first_seg_url) 或 (None, '')。"""
        cache_key = vid + "|" + cdn_id
        cached = Spider._playlist_cache.get(cache_key)
        if cached and time.time() - cached[0] < 300:
            return cached[1], cached[2]
        det = self._api("/api/video/getVideoById?videoId=" + quote(vid))
        if not isinstance(det, dict):
            return None, ""
        path = str(det.get("videoUrl") or "")
        if len(path) <= 6:
            cw = self._api("/api/video/can/watch?videoId=" + quote(vid)) or {}
            path = str(cw.get("videoUrl") or path)
        if len(path) <= 6:
            self._log("playlist_masked", False)
            return None, ""
        path = re.sub(r"-\d+-\d+(\.m3u8)$", r"\1", path)
        cdn_ids = []
        if cdn_id:
            cdn_ids.append(cdn_id)
        for c in det.get("cdnList") or []:
            cid = str(c.get("id") or "") if isinstance(c, dict) else ""
            if cid and cid not in cdn_ids:
                cdn_ids.append(cid)
        if not cdn_ids:
            cdn_ids = [""]
        host = self._ensure_host()
        fallback = None
        for cid in cdn_ids:
            url = host + "/api/m3u8/decode/dynamic?path=" + path
            if cid:
                url += "&id=" + quote(cid)
            try:
                resp = self.fetch(url, headers=self._headers(), timeout=20)
                text = self._resp_text(resp)
            except Exception:
                continue
            if not text.startswith("#EXTM3U") or "#EXTINF" not in text:
                continue
            text = self._absolutize_playlist(text, url)
            segs = [l.strip() for l in text.splitlines()
                    if l.strip() and not l.strip().startswith("#")]
            first_seg = segs[0] if segs else ""
            body = text.encode("utf-8")
            if fallback is None:
                fallback = (body, first_seg)
            if first_seg and self._probe_segment(first_seg):
                Spider._playlist_cache[cache_key] = (time.time(), body, first_seg)
                self._log("playlist", True, len(segs))
                return body, first_seg
            self._log("playlist_seg_dead", False)
        if fallback:
            Spider._playlist_cache[cache_key] = (time.time(), fallback[0], fallback[1])
            return fallback
        return None, ""

    @staticmethod
    def _absolutize_playlist(text, base_url):
        out = []
        for line in text.splitlines():
            s = line.strip()
            if s and not s.startswith("#") and not s.startswith("http"):
                line = urljoin(base_url, s)
            elif 'URI="' in line:
                line = re.sub(r'URI="([^"]+)"',
                              lambda m: 'URI="' + (m.group(1) if m.group(1).startswith("http")
                                                   else urljoin(base_url, m.group(1))) + '"',
                              line)
            out.append(line)
        return "\n".join(out) + "\n"

    def _probe_segment(self, url):
        try:
            resp = self.fetch(url, headers={"User-Agent": self._PLAYER_UA,
                                            "Range": "bytes=0-1023"}, timeout=3)
            code = int(getattr(resp, "status_code", 0) or 0)
            return code in (200, 206) and len(self._resp_bytes(resp)) > 0
        except Exception:
            return False

    @staticmethod
    def _img_ctype(data):
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return "image/webp"
        if data[:3] == b"\xff\xd8\xff":
            return "image/jpeg"
        if data[:4] == b"\x89PNG":
            return "image/png"
        if data[:4] in (b"GIF8",):
            return "image/gif"
        return ""

    def _decode_img(self, raw):
        """圖片僅前 100 字節 XOR（逆向確認）；回 (ctype, bytes) 或 ('', b'')。"""
        if not raw or raw[:1] == b"<":
            return "", b""
        ctype = self._img_ctype(raw)
        if ctype:
            return ctype, raw
        buf = bytearray(raw)
        key = self.IMG_KEY
        for i in range(min(self.IMG_XOR_LEN, len(buf))):
            buf[i] ^= key[i % len(key)]
        dec = bytes(buf)
        ctype = self._img_ctype(dec)
        if ctype:
            return ctype, dec
        return "", b""

    def localProxy(self, param):
        try:
            params = {}
            if isinstance(param, dict):
                for k, v in param.items():
                    params[k] = v[0] if isinstance(v, list) and v else v
            elif isinstance(param, (bytes, bytearray)):
                params = dict(parse_qsl(bytes(param).decode("utf-8", "ignore").lstrip("?")))
            elif isinstance(param, str):
                params = dict(parse_qsl(param.lstrip("?")))
            if params.get("m3u8"):
                vid = str(params.get("vid") or "").strip()
                cdn_id = str(params.get("cdn") or "").strip()
                if not vid:
                    return [502, "text/plain", b"no vid"]
                body, _ = self._fetch_playlist(vid, cdn_id)
                if body:
                    return [200, "application/vnd.apple.mpegurl", body]
                return [502, "text/plain", b"playlist unavailable"]
            url = unquote(str(params.get("url") or ""))
            if not re.match(r"^https?://", url, re.I):
                return [502, "text/plain", b"invalid url"]
            candidates = [url]
            alt = unquote(str(params.get("alt") or ""))
            if alt and alt not in candidates:
                candidates.append(alt)
            if params.get("img"):
                parsed = urlparse(url)
                for dom in self.IMG_FALLBACK_DOMAINS:
                    cand = dom + parsed.path
                    if cand not in candidates:
                        candidates.append(cand)
            for cand in candidates:
                try:
                    resp = self.fetch(cand, headers={"User-Agent": self._PLAYER_UA},
                                      timeout=15)
                    raw = self._resp_bytes(resp)
                except Exception:
                    continue
                if not raw:
                    continue
                if params.get("img"):
                    ctype, dec = self._decode_img(raw)
                    if ctype:
                        return [200, ctype, dec]
                    continue
                return [200, "application/octet-stream", raw]
            return [502, "text/plain", b"empty"]
        except Exception:
            return [502, "text/plain", b"proxy error"]

    def isVideoFormat(self, url):
        u = str(url or "")
        return bool(re.search(r"\.(m3u8|mp4)(\?|&|#|$)", u, re.I)
                    or "m3u8=1" in u or "file=index.m3u8" in u)

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass


class _PureAES:
    def __init__(self, key):
        _init_sbox()
        nk = len(key) // 4
        self.nr = nk + 6
        w = [list(key[i * 4:(i + 1) * 4]) for i in range(nk)]
        for i in range(nk, 4 * (self.nr + 1)):
            t = list(w[i - 1])
            if i % nk == 0:
                t = [_SBOX[t[1]] ^ _RCON[i // nk - 1], _SBOX[t[2]], _SBOX[t[3]], _SBOX[t[0]]]
            elif nk > 6 and i % nk == 4:
                t = [_SBOX[x] for x in t]
            w.append([w[i - nk][j] ^ t[j] for j in range(4)])
        self.w = w

    def _add_rk(self, s, rnd):
        for c in range(4):
            for r in range(4):
                s[c * 4 + r] ^= self.w[rnd * 4 + c][r]

    def encrypt_block(self, blk):
        s = list(blk)
        self._add_rk(s, 0)
        for rnd in range(1, self.nr + 1):
            s = [_SBOX[x] for x in s]
            s = self._shift_rows(s)
            if rnd < self.nr:
                s = self._mix_columns(s)
            self._add_rk(s, rnd)
        return bytes(s)

    @staticmethod
    def _shift_rows(s):
        out = [0] * 16
        for r in range(4):
            for c in range(4):
                out[c * 4 + r] = s[((c + r) % 4) * 4 + r]
        return out

    @staticmethod
    def _inv_shift_rows(s):
        out = [0] * 16
        for r in range(4):
            for c in range(4):
                out[c * 4 + r] = s[((c - r) % 4) * 4 + r]
        return out

    @staticmethod
    def _mix_columns(s):
        out = [0] * 16
        for c in range(4):
            a = s[c * 4:(c + 1) * 4]
            out[c * 4 + 0] = _gmul(a[0], 2) ^ _gmul(a[1], 3) ^ a[2] ^ a[3]
            out[c * 4 + 1] = a[0] ^ _gmul(a[1], 2) ^ _gmul(a[2], 3) ^ a[3]
            out[c * 4 + 2] = a[0] ^ a[1] ^ _gmul(a[2], 2) ^ _gmul(a[3], 3)
            out[c * 4 + 3] = _gmul(a[0], 3) ^ a[1] ^ a[2] ^ _gmul(a[3], 2)
        return out

    @staticmethod
    def _inv_mix_columns(s):
        out = [0] * 16
        for c in range(4):
            a = s[c * 4:(c + 1) * 4]
            out[c * 4 + 0] = _gmul(a[0], 14) ^ _gmul(a[1], 11) ^ _gmul(a[2], 13) ^ _gmul(a[3], 9)
            out[c * 4 + 1] = _gmul(a[0], 9) ^ _gmul(a[1], 14) ^ _gmul(a[2], 11) ^ _gmul(a[3], 13)
            out[c * 4 + 2] = _gmul(a[0], 13) ^ _gmul(a[1], 9) ^ _gmul(a[2], 14) ^ _gmul(a[3], 11)
            out[c * 4 + 3] = _gmul(a[0], 11) ^ _gmul(a[1], 13) ^ _gmul(a[2], 9) ^ _gmul(a[3], 14)
        return out

    def decrypt_block(self, blk):
        s = list(blk)
        self._add_rk(s, self.nr)
        for rnd in range(self.nr - 1, -1, -1):
            s = self._inv_shift_rows(s)
            s = [_INV_SBOX[x] for x in s]
            self._add_rk(s, rnd)
            if rnd > 0:
                s = self._inv_mix_columns(s)
        return bytes(s)


def _aes_ecb_encrypt(key, data):
    pad = 16 - len(data) % 16
    data = data + bytes([pad]) * pad
    if _CryptoAES is not None:
        return _CryptoAES.new(key, _CryptoAES.MODE_ECB).encrypt(data)
    aes = _PureAES(key)
    return b"".join(aes.encrypt_block(data[i:i + 16]) for i in range(0, len(data), 16))


def _aes_ecb_decrypt(key, data):
    if _CryptoAES is not None:
        out = _CryptoAES.new(key, _CryptoAES.MODE_ECB).decrypt(data)
    else:
        aes = _PureAES(key)
        out = b"".join(aes.decrypt_block(data[i:i + 16]) for i in range(0, len(data), 16))
    return out[:-out[-1]] if out and 0 < out[-1] <= 16 else out


def _aes_cbc_decrypt(key, iv, data):
    if _CryptoAES is not None:
        out = _CryptoAES.new(key, _CryptoAES.MODE_CBC, iv).decrypt(data)
    else:
        aes = _PureAES(key)
        prev = iv
        parts = []
        for i in range(0, len(data), 16):
            blk = data[i:i + 16]
            dec = aes.decrypt_block(blk)
            parts.append(bytes(a ^ b for a, b in zip(dec, prev)))
            prev = blk
        out = b"".join(parts)
    return out[:-out[-1]] if out and 0 < out[-1] <= 16 else out
