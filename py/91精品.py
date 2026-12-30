import json
import requests
from base.spider import Spider

class Spider(Spider):
    def __init__(self):
        self.siteUrl = "https://ypsrpgrpv3l.ys91h.top"
        self.apiUrl = "https://api.heiapi.cc/api.php/provide/vod"
        self.header = {"Referer": self.siteUrl + "/"}
        self.classes = []
        self.filterData = {}

    def getName(self):
        return "91精品"

    def init(self, extend=""):
        try:
            r = requests.get(self.siteUrl + "/class.json", headers=self.header, timeout=10)
            data = r.json()
            for item in data:
                self.classes.append({
                    "type_id": str(item.get("type_id", "")),
                    "type_name": item.get("type_name", "")
                })
        except Exception:
            pass
        if not self.classes:
            self.classes = [
                {"type_id": "49", "type_name": "国产自拍"},
                {"type_id": "56", "type_name": "麻豆传媒"},
                {"type_id": "73", "type_name": "日本无码"},
                {"type_id": "102", "type_name": "美女写真"},
            ]
        return

    def homeContent(self, filter):
        result = self.categoryContent("", 1, filter, {})
        result["class"] = self.classes
        return result

    def homeVideoContent(self):
        return self.categoryContent("", 1, False, {})

    def categoryContent(self, tid, pg, filter, extend):
        params = {"ac": "detail", "pg": str(pg), "limit": "20"}
        if tid:
            params["t"] = tid
        sort = extend.get("sort", "")
        if sort and sort != "latest":
            params["sort"] = sort
        try:
            r = requests.get(self.apiUrl, params=params, headers=self.header, timeout=15)
            data = r.json()
        except Exception:
            return {"list": [], "page": pg, "pagecount": 0, "limit": 20, "total": 0}
        return self._parseList(data, pg)

    def detailContent(self, ids):
        if isinstance(ids, list):
            ids = ids[0]
        try:
            r = requests.get(self.apiUrl, params={"ac": "detail", "ids": ids}, headers=self.header, timeout=15)
            data = r.json()
        except Exception:
            return {"list": []}
        return self._parseDetail(data)

    def searchContent(self, key, quick, pg="1"):
        try:
            r = requests.get(self.apiUrl, params={"ac": "detail", "wd": key, "pg": str(pg), "limit": "20"}, headers=self.header, timeout=15)
            data = r.json()
        except Exception:
            return {"list": [], "page": int(pg), "pagecount": 0, "limit": 20, "total": 0}
        return self._parseList(data, int(pg))

    def searchContentPage(self, key, quick, pg):
        return self.searchContent(key, quick, pg)

    def playerContent(self, flag, id, vipFlags):
        return {
            "parse": 0,
            "url": id,
            "header": self.header,
            "playUrl": "",
            "jx": 0
        }

    def localProxy(self, param):
        return [404, "text/plain", ""]

    def _parseList(self, data, pg):
        videos = []
        for item in data.get("list", []):
            videos.append({
                "vod_id": str(item.get("vod_id", "")),
                "vod_name": item.get("vod_name", ""),
                "vod_pic": item.get("vod_pic", "") or item.get("vod_pic_thumb", ""),
                "vod_remarks": item.get("vod_remarks", "") or item.get("type_name", ""),
                "vod_year": str(item.get("vod_year", "")),
                "vod_area": item.get("vod_area", ""),
            })
        return {
            "list": videos,
            "page": data.get("page", pg),
            "pagecount": data.get("pagecount", 0),
            "limit": data.get("limit", 20),
            "total": data.get("total", 0)
        }

    def _parseDetail(self, data):
        videos = []
        for item in data.get("list", []):
            vod = {
                "vod_id": str(item.get("vod_id", "")),
                "vod_name": item.get("vod_name", ""),
                "vod_pic": item.get("vod_pic", "") or item.get("vod_pic_thumb", ""),
                "type_name": item.get("type_name", ""),
                "vod_year": str(item.get("vod_year", "")),
                "vod_area": item.get("vod_area", ""),
                "vod_remarks": item.get("vod_remarks", ""),
                "vod_actor": item.get("vod_actor", ""),
                "vod_director": item.get("vod_director", ""),
                "vod_content": item.get("vod_content", ""),
            }
            play_from = item.get("vod_play_from", "heihei")
            play_url = item.get("vod_play_url", "")
            if play_url:
                urls = []
                for line in play_url.split("$$$"):
                    for ep in line.split("#"):
                        if "$" in ep:
                            name, url = ep.split("$", 1)
                            urls.append(name + "$" + url)
                        else:
                            urls.append("第1集$" + ep)
                vod["vod_play_from"] = play_from
                vod["vod_play_url"] = "#".join(urls)
            else:
                vod["vod_play_from"] = ""
                vod["vod_play_url"] = ""
            videos.append(vod)
        return {"list": videos}

    def isVideoFormat(self, url):
        return True

    def manualVideoCheck(self):
        return False

    def getHeaders(self):
        return self.header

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
