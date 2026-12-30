# -*- coding: utf-8 -*-
import json
import time
from base.spider import Spider

class Spider(Spider):
    def getName(self):
        return "Cam4直播"

    def init(self, extend=""):
        self.base = "https://zh.cam4.com"
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
        }
        return self

    def homeContent(self, filter):
        classes = [
            {"type_id": "all", "type_name": "全部"},
            {"type_id": "female", "type_name": "女性"},
            {"type_id": "male", "type_name": "男性"},
            {"type_id": "couples", "type_name": "情侣"},
            {"type_id": "shemale", "type_name": "变性"},
        ]
        return {"class": classes}

    def categoryContent(self, tid, pg, filter, extend):
        if not pg:
            pg = 1
        params = f"?directoryJson=true&online=true&url=true&page={pg}"
        if tid == "female":
            params += "&gender=female"
        elif tid == "male":
            params += "&gender=male"
        elif tid == "couples":
            params += "&broadcastType=male_female_group"
        elif tid == "shemale":
            params += "&gender=shemale"

        url = f"{self.base}/directoryCams{params}"
        rsp = self.fetch(url, headers=self.headers)
        data = rsp.text
        try:
            jRoot = json.loads(data)
        except Exception:
            return {"list": []}

        videos = []
        for u in jRoot.get("users", []):
            title = f"{u.get('username')} ({u.get('countryCode', '')})"
            if "age" in u:
                title += f" - {u['age']}岁"
            if "resolution" in u:
                res = u["resolution"].split(":")[-1]
                title += f" [HD:{res}]"
            video = {
                "vod_id": u.get("hlsPreviewUrl"),
                "vod_name": title,
                "vod_pic": u.get("snapshotImageLink", ""),
                "vod_remarks": u.get("statusMessage", ""),
            }
            videos.append(video)

        result = {
            "list": videos,
            "page": int(pg),
            "pagecount": 9999,
            "limit": 90,
            "total": len(videos)
        }
        return result

    def detailContent(self, ids):
        id = ids[0]
        vod = {
            "vod_id": id,
            "vod_name": "Cam4直播",
            "vod_pic": "",
            "vod_play_from": "Cam4",
            "vod_play_url": f"直播源${id}",
        }
        return {"list": [vod]}

    def playerContent(self, flag, id, vipFlags):
        play_url = id
        return {
            "parse": 0,
            "playUrl": "",
            "url": play_url,
            "header": self.headers
        }

    def searchContent(self, key, quick, pg="1"):
        url = f"{self.base}/directoryCams?directoryJson=true&online=true&url=true&showTag={key}&page={pg}"
        rsp = self.fetch(url, headers=self.headers)
        data = rsp.text
        try:
            jRoot = json.loads(data)
        except Exception:
            return {"list": []}

        videos = []
        for u in jRoot.get("users", []):
            title = f"{u.get('username')} ({u.get('countryCode', '')})"
            video = {
                "vod_id": u.get("hlsPreviewUrl"),
                "vod_name": title,
                "vod_pic": u.get("snapshotImageLink", ""),
                "vod_remarks": u.get("statusMessage", ""),
            }
            videos.append(video)
        return {"list": videos}

    def isVideoFormat(self, url):
        return ".m3u8" in url

    def manualVideoCheck(self):
        return True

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
