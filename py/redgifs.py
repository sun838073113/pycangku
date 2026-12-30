# coding=utf-8
import sys
import requests
import time

try:
    from base.spider import Spider
except Exception:
    class Spider(): pass

class Spider(Spider):
    def getName(self):
        return "RedGifs"

    def init(self, extend=""):
        self.api_base = "https://api.redgifs.com/v2"
        self.token = ""
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
            'Accept': 'application/json, text/plain, */*',
            'Origin': 'https://www.redgifs.com',
            'Referer': 'https://www.redgifs.com/'
        }

    def fetch_token(self):
        if self.token: return self.token
        try:
            # RedGifs 获取临时 Token 的标准接口
            url = f"{self.api_base}/auth/temporary"
            r = requests.get(url, headers=self.headers, timeout=10)
            if r.status_code == 200:
                self.token = r.json().get('token')
                return self.token
        except Exception:
            pass
        return None

    def homeContent(self, filter):
        result = {"class": [
            {"type_id": "trending", "type_name": "🔥 Trending"},
            {"type_id": "top", "type_name": "🏆 Top"},
            {"type_id": "latest", "type_name": "✨ New"}
        ], "list": []}
        result["list"] = self.categoryContent("trending", "1", False, {}).get("list", [])
        return result

    def categoryContent(self, tid, pg, filter, extend):
        result = {"list": [], "page": int(pg), "pagecount": 10, "limit": 20, "total": 200}
        token = self.fetch_token()
        if not token: return result

        # 注意：RedGifs API 的 search_text 不能留空，默认搜 trending
        url = f"{self.api_base}/gifs/search?search_text=trending&order={tid}&count=20&page={pg}"
        headers = self.headers.copy()
        headers["Authorization"] = f"Bearer {token}"

        try:
            r = requests.get(url, headers=headers, timeout=10)
            if r.status_code == 200:
                for item in r.json().get('gifs', []):
                    result["list"].append({
                        "vod_id": item['id'],
                        "vod_name": f"Video {item['id']}",
                        "vod_pic": item.get('urls', {}).get('thumbnail', ''),
                        "vod_remarks": f"👁️ {item.get('views', 0)}"
                    })
        except Exception:
            pass
        return result

    def detailContent(self, ids):
        tid = ids[0]
        token = self.fetch_token()
        headers = self.headers.copy()
        headers["Authorization"] = f"Bearer {token}"
        try:
            r = requests.get(f"{self.api_base}/gifs/{tid}", headers=headers, timeout=10)
            gif = r.json().get('gif', {})
            return {"list": [{
                "vod_id": gif['id'],
                "vod_name": gif['id'],
                "vod_pic": gif['urls'].get('thumbnail'),
                "vod_play_from": "RedGifs",
                "vod_play_url": f"HD${gif['urls'].get('hd')}#SD${gif['urls'].get('sd')}",
                "vod_content": f"Tags: {','.join(gif.get('tags', []))}"
            }]}
        except Exception:
            return {"list": []}

    def playerContent(self, flag, id, vipFlags):
        return {"parse": 0, "playUrl": "", "url": id}

    def searchContent(self, key, quick, pg=1):
        return self.categoryContent(key, pg, False, {})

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
