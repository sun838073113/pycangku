# -*- coding: utf-8 -*-
"""YouTube 頻道 FilmsByJosh (@filmsbyjoshh) 點播插件
列表：youtubei browse 接口（全部 299 部，支援翻頁）
播放：youtubei player 接口提直鏈 MP4（360p 音畫合併，免嗅探）"""
import re
import json
import requests

CHANNEL_ID = "UCIqRE6_Rti3_QxiSB3PKQSw"
VIDEOS_TAB_PARAMS = "EgZ2aWRlb3PyBgQKAjoA"
YT_API_KEY = "AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8"
YT_BROWSE_URL = "https://www.youtube.com/youtubei/v1/browse?key=" + YT_API_KEY
YT_PLAYER_URL = "https://www.youtube.com/youtubei/v1/player?key=" + YT_API_KEY
UA = ("Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36")
PAGE_SIZE = 30


class Spider:
    def getName(self):
        return "py_filmsbyjosh2"

    def init(self, extend=""):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": UA,
                                     "Content-Type": "application/json"})
        # 翻頁用：存每頁的 continuation token
        self._cont_tokens = {}

    def _clean(self, s):
        return re.sub(r"\s+", " ", (s or "")).strip()

    def _api(self, endpoint, payload):
        r = self.session.post(endpoint, json=payload, timeout=25)
        return r.json()

    def _parse_browse_videos(self, data):
        """從 browse 響應提取影片列表和下一頁 token。"""
        vods = []
        next_token = ""
        try:
            tabs = data["contents"]["twoColumnBrowseResultsRenderer"]["tabs"]
            for t in tabs:
                tr = t.get("tabRenderer", {})
                if tr.get("title") == "Videos" and tr.get("selected"):
                    rg = tr["content"]["richGridRenderer"]
                    for it in rg.get("contents", []):
                        if "richItemRenderer" in it:
                            lvm = it["richItemRenderer"].get("content", {}).get(
                                "lockupViewModel", {})
                            if lvm.get("contentType") != "LOCKUP_CONTENT_TYPE_VIDEO":
                                continue
                            vid = lvm.get("contentId", "")
                            if not vid:
                                continue
                            meta = lvm.get("metadata", {}).get(
                                "lockupMetadataViewModel", {})
                            title = meta.get("title", {}).get("content", "")
                            # 縮圖
                            pic = ""
                            try:
                                thumbs = lvm["contentImage"]["thumbnailViewModel"][
                                    "image"]["sources"]
                                pic = thumbs[-1].get("url", "") if thumbs else ""
                            except Exception:
                                pass
                            # 觀看數/時間等 metadata
                            remarks = ""
                            try:
                                for md in meta.get("metadata", {}).get("rows", []):
                                    for part in md.get("metadataParts", []):
                                        txt = part.get("text", {}).get("content", "")
                                        if txt:
                                            remarks = (remarks + " " + txt).strip()
                            except Exception:
                                pass
                            vods.append({
                                "vod_id": vid,
                                "vod_name": self._clean(title) or vid,
                                "vod_pic": pic,
                                "vod_remarks": self._clean(remarks),
                            })
                        elif "continuationItemRenderer" in it:
                            next_token = it["continuationItemRenderer"][
                                "continuationEndpoint"][
                                "continuationCommand"]["token"]
        except Exception:
            pass
        # continuation 響應的結構不同
        if not vods:
            try:
                items = data["onResponseReceivedActions"][0][
                    "appendContinuationItemsAction"]["continuationItems"]
                for it in items:
                    if "richItemRenderer" in it:
                        lvm = it["richItemRenderer"].get("content", {}).get(
                            "lockupViewModel", {})
                        if lvm.get("contentType") != "LOCKUP_CONTENT_TYPE_VIDEO":
                            continue
                        vid = lvm.get("contentId", "")
                        if not vid:
                            continue
                        meta = lvm.get("metadata", {}).get(
                            "lockupMetadataViewModel", {})
                        title = meta.get("title", {}).get("content", "")
                        pic = ""
                        try:
                            thumbs = lvm["contentImage"]["thumbnailViewModel"][
                                "image"]["sources"]
                            pic = thumbs[-1].get("url", "") if thumbs else ""
                        except Exception:
                            pass
                        vods.append({
                            "vod_id": vid,
                            "vod_name": self._clean(title) or vid,
                            "vod_pic": pic,
                            "vod_remarks": "",
                        })
                    elif "continuationItemRenderer" in it:
                        next_token = it["continuationItemRenderer"][
                            "continuationEndpoint"][
                            "continuationCommand"]["token"]
            except Exception:
                pass
        return vods, next_token

    def _get_page(self, pg):
        """取第 pg 頁影片列表。"""
        pg = int(pg)
        client = {"clientName": "WEB", "clientVersion": "2.20241001"}
        if pg == 1:
            data = self._api(YT_BROWSE_URL, {
                "browseId": CHANNEL_ID,
                "params": VIDEOS_TAB_PARAMS,
                "context": {"client": client}})
            vods, token = self._parse_browse_videos(data)
            if token:
                self._cont_tokens[2] = token
            return vods
        # pg > 1：用存的 token；沒有就從頭翻到目標頁
        token = self._cont_tokens.get(pg)
        if not token:
            # 從第1頁開始逐頁翻到目標頁
            vods = self._get_page(1)
            for p in range(2, pg + 1):
                tok = self._cont_tokens.get(p)
                if not tok:
                    return []
                data = self._api(YT_BROWSE_URL, {
                    "continuation": tok,
                    "context": {"client": client}})
                vods, ntok = self._parse_browse_videos(data)
                if ntok:
                    self._cont_tokens[p + 1] = ntok
                if p == pg:
                    return vods
            return []
        data = self._api(YT_BROWSE_URL, {
            "continuation": token,
            "context": {"client": client}})
        vods, ntok = self._parse_browse_videos(data)
        if ntok:
            self._cont_tokens[pg + 1] = ntok
        return vods

    def _get_stream_url(self, vid):
        """多客戶端嘗試拿直鏈（ANDROID → WEB → TVHTML5）。"""
        clients = [
            {"clientName": "ANDROID", "clientVersion": "20.10.38",
             "androidSdkVersion": 33},
            {"clientName": "WEB", "clientVersion": "2.20241001"},
            {"clientName": "TVHTML5", "clientVersion": "7.20241001"},
        ]
        for client in clients:
            try:
                r = self.session.post(
                    YT_PLAYER_URL,
                    json={"videoId": vid,
                          "context": {"client": client},
                          "racyCheckOk": True,
                          "contentCheckOk": True},
                    timeout=20)
                data = r.json()
                # 檢查是否可播
                status = data.get("playabilityStatus", {}).get("status", "")
                if status not in ("OK", ""):
                    continue
                sd = data.get("streamingData", {})
                best = ""
                for f in sd.get("formats", []):
                    url = f.get("url", "")
                    if not url:
                        continue
                    if "video/mp4" in f.get("mimeType", ""):
                        if f.get("itag") == 22:
                            return url
                        if not best:
                            best = url
                if best:
                    return best
                for f in sd.get("formats", []):
                    if f.get("url"):
                        return f["url"]
            except Exception:
                continue
        return ""

    def _is_restricted(self, vid):
        """快速檢查是否為年齡限制片（LOGIN_REQUIRED）。"""
        try:
            r = self.session.post(
                YT_PLAYER_URL,
                json={"videoId": vid,
                      "context": {"client": {"clientName": "ANDROID",
                                             "clientVersion": "20.10.38",
                                             "androidSdkVersion": 33}},
                      "racyCheckOk": True, "contentCheckOk": True},
                timeout=8)
            status = r.json().get("playabilityStatus", {}).get("status", "")
            return status == "LOGIN_REQUIRED"
        except Exception:
            return False

    def _mark_restricted(self, vods):
        """並行檢測並標註年齡限制影片。"""
        from concurrent.futures import ThreadPoolExecutor
        def check(v):
            if self._is_restricted(v["vod_id"]):
                v["vod_name"] = "【🔒🔞】" + v["vod_name"]
            return v
        with ThreadPoolExecutor(max_workers=5) as ex:
            return list(ex.map(check, vods))

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4|m4v|flv|ts|webm)(\?|$)", url or "", re.I))

    def manualVideoCheck(self):
        return False

    def homeContent(self, filter):
        return {"class": [{"type_id": "all", "type_name": "全部影片"}],
                "filters": {}}

    def homeVideoContent(self):
        try:
            return {"list": self._get_page(1)[:PAGE_SIZE]}
        except Exception as e:
            return {"list": [{"vod_id": "debug://error",
                              "vod_name": "【診斷】列表抓取失敗: %s" % str(e)[:60],
                              "vod_pic": "", "vod_remarks": ""}]}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            vods = self._get_page(pg)
            vods = self._mark_restricted(vods)
            return {"list": vods, "page": int(pg), "pagecount": 9999,
                    "limit": PAGE_SIZE, "total": 999999}
        except Exception:
            return {"list": []}

    def detailContent(self, ids):
        vid = ids[0]
        vod = {"vod_id": vid, "vod_name": "", "vod_pic": "",
               "vod_play_from": "YouTube", "vod_play_url": ""}
        try:
            if vid.startswith("debug://"):
                vod["vod_name"] = vid
                return {"list": [vod]}
            vod["vod_name"] = vid
            stream = self._get_stream_url(vid)
            if stream:
                vod["vod_play_url"] = "正片$%s" % stream
            else:
                vod["vod_play_url"] = "正片$https://www.youtube.com/watch?v=%s" % vid
        except Exception:
            pass
        return {"list": [vod]}

    def searchContent(self, key, quick):
        # 簡單實現：翻前3頁找標題匹配
        try:
            out = []
            for pg in (1, 2, 3):
                for v in self._get_page(pg):
                    if key.lower() in v["vod_name"].lower() and \
                       v["vod_id"] not in [x["vod_id"] for x in out]:
                        out.append(v)
            return {"list": out}
        except Exception:
            return {"list": []}

    def playerContent(self, flag, id, vipFlags):
        if id.startswith("http") and "googlevideo.com" in id:
            return {"parse": 0, "url": id,
                    "header": {"User-Agent": UA,
                               "Referer": "https://www.youtube.com/"}}
        stream = self._get_stream_url(id)
        if stream:
            return {"parse": 0, "url": stream,
                    "header": {"User-Agent": UA,
                               "Referer": "https://www.youtube.com/"}}
        return {"parse": 1, "url": "https://www.youtube.com/watch?v=%s" % id,
                "header": {"User-Agent": UA}}

    def localProxy(self, param):
        return None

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
