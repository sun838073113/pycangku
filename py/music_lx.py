# -*- coding: utf-8 -*-
# TVBox 音乐源（桥接版）
# 作用：把本机跑的 LX 音乐 API 服务 (http://127.0.0.1:5566 的 /api/music/*)
#      转成 TVBox 蜘蛛能吃的格式：分类 / 榜单 / 搜索 / 播放直链
# 依赖：纯标准库，无第三方包
#
# TVBox 里的写法：
#   {"api": "./py/music_lx.py", "ext": "http://127.0.0.1:5566"}
# ext 也可以写成 JSON：
#   {"api": "./py/music_lx.py",
#    "ext": "{\"site\":\"http://127.0.0.1:5566\",\"source\":\"wy\",\"search\":[\"wy\",\"tx\"]}"}

import sys
import json
import time
import base64
import hashlib
import urllib.parse
import urllib.request

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    _BaseSpider = object

DEFAULT_SITE = "http://127.0.0.1:5566"
UA = "Mozilla/5.0 (Linux; Android 11; Mobile) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"

# 只保留这四路：咪咕(mg) / 汽水音乐(qs) 已按要求下线，不在分类里出现
PLATFORMS = [
    ("wy", "网易云"),
    ("tx", "QQ音乐"),
    ("kg", "酷狗"),
    ("kw", "酷我"),
]
PLATFORM_NAME = dict(PLATFORMS)

# 已下线平台：任何来源都兜住，不让它们从搜索/榜单/直链任一口子漏进来
DISABLED_SOURCES = ("mg", "qs")
FALLBACK_SOURCE = "wy"

BOARD_CACHE_TTL = 1800
# 播放列表缓存有效期（秒）。vid 里只存 token+下标，真正的歌曲列表放这里，
# 这样详情页才能一次给出整张歌单，播放器才有“下一曲”。
PLAYLIST_TTL = 1800
PLAYLIST_MAX = 128


def _b64(text):
    raw = base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii")
    return raw.rstrip("=")


def _unb64(text):
    raw = str(text)
    pad = (-len(raw)) % 4
    return base64.urlsafe_b64decode((raw + "=" * pad).encode("ascii")).decode("utf-8", "ignore")


def _abs(site, url):
    if not url:
        return ""
    if url.startswith("//"):
        return "http:" + url
    if url.startswith("/"):
        return site.rstrip("/") + url
    return url


class Spider(_BaseSpider):

    def __init__(self):
        self.site = DEFAULT_SITE
        self.source = "wy"
        self.search_sources = ["wy"]
        self.timeout = 9
        self._board_cache = {}
        self._playlist_cache = {}

    # ---------- 初始化 ----------

    def init(self, extend=""):
        ext = extend
        if isinstance(ext, (bytes, bytearray)):
            try:
                ext = ext.decode("utf-8", "ignore")
            except Exception:
                ext = ""
        if isinstance(ext, str):
            text = ext.strip()
            if text.startswith("{"):
                try:
                    ext = json.loads(text)
                except Exception:
                    ext = text
        if isinstance(ext, dict):
            site = ext.get("site") or ext.get("url") or ext.get("api") or DEFAULT_SITE
            if isinstance(site, str) and site.strip():
                self.site = site.strip()
            src = ext.get("source") or ext.get("class")
            if isinstance(src, str) and src.strip():
                self.source = src.strip()
            search = ext.get("search") or ext.get("searchSources")
            if isinstance(search, str):
                search = [s.strip() for s in search.split(",") if s.strip()]
            if isinstance(search, list) and search:
                self.search_sources = [str(s) for s in search]
            else:
                self.search_sources = [self.source]
        elif isinstance(ext, str) and ext.strip():
            self.site = ext.strip()
        if DEFAULT_SITE not in self.site and not self.site.startswith("http"):
            self.site = "http://" + self.site
        # 兜底：咪咕/汽水音乐已下线，配置里若还写着它们，直接落到默认源
        if self.source in DISABLED_SOURCES:
            self.source = FALLBACK_SOURCE
        self.search_sources = [s for s in (self.search_sources or [self.source]) if s not in DISABLED_SOURCES]
        if not self.search_sources:
            self.search_sources = [self.source]
        return self

    def getName(self):
        return "音乐"

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        return None

    def localProxy(self, param):
        return None

    # ---------- HTTP ----------

    def _get(self, path, params=None, timeout=None):
        url = self.site.rstrip("/") + path
        if params:
            clean = dict((k, v) for k, v in params.items() if v is not None and v != "")
            url = url + "?" + urllib.parse.urlencode(clean)
        return self._request(url, None, timeout)

    def _post(self, path, payload, timeout=None):
        url = self.site.rstrip("/") + path
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        return self._request(url, body, timeout)

    def _request(self, url, body, timeout=None):
        headers = {
            "User-Agent": UA,
            "Accept": "application/json, text/plain, */*",
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=body, headers=headers)
        try:
            resp = urllib.request.urlopen(req, timeout=timeout or self.timeout)
        except Exception as e:
            self._log("请求失败 %s -> %s" % (url, e))
            return None
        try:
            raw = resp.read()
        finally:
            try:
                resp.close()
            except Exception:
                pass
        try:
            return json.loads(raw.decode("utf-8", "ignore"))
        except Exception as e:
            self._log("返回不是 JSON %s -> %s" % (url, e))
            return None

    def _log(self, msg):
        try:
            print("[music_lx] " + str(msg))
        except Exception:
            pass

    # ---------- 工具 ----------

    def _list_of(self, resp, key="list"):
        if not isinstance(resp, dict):
            return []
        data = resp.get("data")
        if isinstance(data, dict):
            items = data.get(key)
            if isinstance(items, list):
                return items
            if isinstance(data.get("list"), list):
                return data.get("list")
        if isinstance(data, list):
            return data
        if isinstance(resp.get(key), list):
            return resp.get(key)
        return []

    def _boards(self, source):
        now = time.time()
        hit = self._board_cache.get(source)
        if hit and now - hit[0] < BOARD_CACHE_TTL:
            return hit[1]
        resp = self._get("/api/music/leaderboard", {"source": source}, timeout=8)
        boards = []
        if isinstance(resp, dict) and isinstance(resp.get("data"), dict):
            for item in resp["data"].get("list") or []:
                if isinstance(item, dict) and item.get("bangid"):
                    boards.append(item)
        self._board_cache[source] = (now, boards)
        return boards

    # ---------- 播放列表缓存（关键：支持“下一曲”） ----------

    def _gc_playlist(self):
        if len(self._playlist_cache) <= PLAYLIST_MAX:
            return
        now = time.time()
        for k in [k for k, v in list(self._playlist_cache.items()) if v[0] <= now]:
            self._playlist_cache.pop(k, None)
        if len(self._playlist_cache) > PLAYLIST_MAX:
            order = sorted(self._playlist_cache.items(), key=lambda kv: kv[1][0])
            for k, _v in order[: len(order) // 2]:
                self._playlist_cache.pop(k, None)

    def _store_playlist(self, items):
        """把一批歌缓存起来，返回 token。vid 里只带 token+下标，避免 vid 过长。"""
        if not items:
            return None
        try:
            raw = json.dumps(items, ensure_ascii=False, sort_keys=True, default=str)
            token = hashlib.md5(raw.encode("utf-8")).hexdigest()[:16]
        except Exception:
            return None
        self._playlist_cache[token] = (time.time() + PLAYLIST_TTL, items)
        self._gc_playlist()
        return token

    def _unpack_vid(self, vid):
        """解析 vod_id，返回 (当前歌曲, 整张歌单或 None)"""
        if isinstance(vid, dict):
            return vid, None
        text = "" if vid is None else str(vid)
        if text.startswith("p:"):
            parts = text.split(":", 2)
            if len(parts) >= 3:
                token = parts[1]
                try:
                    idx = int(parts[2])
                except Exception:
                    idx = 0
                hit = self._playlist_cache.get(token)
                if hit and hit[0] > time.time():
                    items = hit[1]
                    if items:
                        if idx < 0 or idx >= len(items):
                            idx = 0
                        return items[idx], items
            return None, None
        if text.startswith("s:"):
            text = text[2:]
        try:
            song = json.loads(_unb64(text))
        except Exception:
            return None, None
        # 兼容老版本：{"song": {...}, "list": [...]}
        if isinstance(song, dict) and isinstance(song.get("song"), dict):
            return song["song"], (song.get("list") if isinstance(song.get("list"), list) else None)
        return (song if isinstance(song, dict) else None), None

    # ---------- 列表项 ----------

    def _vod(self, song, vid=None):
        if not isinstance(song, dict):
            return None
        name = song.get("name") or ""
        singer = song.get("singer") or ""
        if isinstance(singer, list):
            singer = "、".join([str(x) for x in singer])
        remark = singer
        interval = song.get("interval")
        if interval:
            remark = (singer + " · " + str(interval)) if singer else str(interval)
        if not vid:
            try:
                vid = "s:" + _b64(json.dumps(song, ensure_ascii=False))
            except Exception:
                return None
        return {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": song.get("img") or "",
            "vod_remarks": remark,
            "vod_tag": "",
            "vod_douban_id": 0,
            "vod_content": "歌手：" + (singer or "未知") + "\n专辑：" + str(song.get("albumName") or "") +
                           "\n时长：" + str(interval or "") + "\n来源：" + PLATFORM_NAME.get(song.get("source"), str(song.get("source") or "")),
        }

    def _vods(self, songs):
        """把一首首歌转成列表项，并把整张歌单塞进缓存，vid 指向歌单中的位置。"""
        items = []
        for s in songs or []:
            if not isinstance(s, dict):
                continue
            if str(s.get("source") or "") in DISABLED_SOURCES:
                continue
            if not s.get("songmid"):
                continue
            items.append(s)
        if not items:
            return []
        token = self._store_playlist(items)
        out = []
        for i, s in enumerate(items):
            vid = ("p:%s:%d" % (token, i)) if token else None
            v = self._vod(s, vid)
            if v:
                out.append(v)
        return out

    # ---------- TVBox 接口 ----------

    def homeContent(self, filter=False):
        classes = [{"type_id": sid, "type_name": name} for sid, name in PLATFORMS]
        return {"class": classes}

    def homeVideoContent(self):
        boards = self._boards(self.source)
        if not boards:
            return {"list": []}
        data = self._get("/api/music/leaderboard/detail",
                         {"source": self.source, "bangid": boards[0].get("bangid"), "page": 1},
                         timeout=8)
        return {"list": self._vods(self._list_of(data))}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        source = tid if tid in PLATFORM_NAME else self.source
        try:
            page = int(pg)
        except Exception:
            page = 1
        extend = extend if isinstance(extend, dict) else {}
        result = {"list": [], "page": page, "pagecount": 9999, "limit": 30, "total": 999999}

        # 咪咕/汽水已下线：老壳里若还留着这两个分类，点进来给空列表，不再出内容
        if source in DISABLED_SOURCES or str(tid) in DISABLED_SOURCES:
            result["pagecount"] = 1
            result["total"] = 0
            return result

        bangid = extend.get("bangid")
        if not bangid:
            boards = self._boards(source)
            if boards:
                bangid = boards[0].get("bangid")

        if bangid:
            data = self._get("/api/music/leaderboard/detail",
                             {"source": source, "bangid": bangid, "page": page})
            songs = self._list_of(data)
            if songs:
                result["list"] = self._vods(songs)
                total = None
                if isinstance(data, dict) and isinstance(data.get("data"), dict):
                    total = data["data"].get("total")
                if isinstance(total, int) and total > 0:
                    result["total"] = total
                    result["pagecount"] = max(1, int(total / 30) + 1)
                return result

        # 榜单拿不到时退回歌单接口
        data = self._get("/api/music/songlist", {"source": source, "page": page})
        songs = self._list_of(data)
        result["list"] = self._vods(songs)
        return result

    def detailContent(self, array):
        vid = array[0] if isinstance(array, (list, tuple)) and array else array
        song, items = self._unpack_vid(vid)
        if not isinstance(song, dict) or not song.get("songmid"):
            return {"list": []}
        # 咪咕/汽水已下线：老壳缓存的这两路 id 点进来直接无数据
        if str(song.get("source") or "") in DISABLED_SOURCES:
            return {"list": []}

        # 整张歌单作为剧集返回 —— 播放器这才有“下一曲”可切
        if not items:
            items = [song]

        episodes = []
        for s in items:
            if not isinstance(s, dict) or not s.get("songmid"):
                continue
            if str(s.get("source") or "") in DISABLED_SOURCES:
                continue
            eps_name = s.get("name") or "音乐"
            try:
                eps_id = "s:" + _b64(json.dumps(s, ensure_ascii=False))
            except Exception:
                continue
            episodes.append("%s$%s" % (eps_name, eps_id))

        if not episodes:
            return {"list": []}

        vod = self._vod(song) or {}
        vod["vod_id"] = str(vid)
        vod["vod_play_from"] = "音乐"
        vod["vod_play_url"] = "#".join(episodes)
        return {"list": [vod]}

    def searchContent(self, key, quick=False, pg="1"):
        try:
            page = int(pg)
        except Exception:
            page = 1
        keyword = key or ""
        songs = []
        for source in (self.search_sources or [self.source]):
            data = self._get("/api/music/search",
                             {"source": source, "keyword": keyword, "page": page, "limit": 30})
            got = self._list_of(data)
            if got:
                songs = got
                break
        return {"list": self._vods(songs)}

    def playerContent(self, flag, id, vipFlags=None):
        url = ""
        if isinstance(id, str) and (id.startswith("http://") or id.startswith("https://")):
            url = id
        else:
            song, _items = self._unpack_vid(id)
            if isinstance(song, dict) and song.get("songmid"):
                url = self._play_url(song)
        return {
            "parse": 0,
            "playUrl": "",
            "url": url or "",
            "header": {"User-Agent": UA, "Referer": self.site.rstrip("/") + "/"},
        }

    # ---------- 播放地址 ----------

    def _play_url(self, song):
        source = song.get("source") or self.source
        songmid = song.get("songmid")
        if not songmid:
            return ""
        if str(source) in DISABLED_SOURCES:
            return ""
        payload = {"source": source, "songmid": songmid, "songInfo": song}
        data = self._post("/api/music/music-url", payload)
        urls = self._list_of(data)
        if not urls:
            data = self._get("/api/music/music-url", {"source": source, "songmid": songmid, "quality": "320k"})
            urls = self._list_of(data)
        if not urls:
            return ""
        best = None
        for item in urls:
            if isinstance(item, dict) and item.get("url"):
                if best is None:
                    best = item
                elif str(item.get("type") or "") in ("320k", "flac", "flac24bit"):
                    best = item
                    break
        if not best:
            return ""
        return _abs(self.site, best.get("url"))


if __name__ == "__main__":
    spider = Spider()
    spider.init(DEFAULT_SITE)
    print(json.dumps(spider.homeContent(True), ensure_ascii=False)[:400])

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
