# coding=utf-8
# !/usr/bin/python
import sys
import requests
from bs4 import BeautifulSoup
import re
from base.spider import Spider
import json
sys.path.append('..')
xurl = "https://ee55ff.com/video.html"
headerx = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 6.1; WOW64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/50.0.2661.87 Safari/537.36'
}
class Spider(Spider):
    global xurl
    global headerx

    def getName(self):
        return "首页"

    def init(self, extend):
        pass

    def isVideoFormat(self, url):
        pass

    def manualVideoCheck(self):
        pass

    def homeContent(self, filter):
        # https://yaselulu.autos/?page_id=9

        data = {"name": "John", "age": 31, "city": "New York"}
        res = requests.post('https://spiderscloudcn2.51111666.com/getDataInit', headers=headerx, json=data, timeout=15)
        res.encoding = "utf-8"
        json_dict = json.loads(res.text)
        menu0ListMap = json_dict["data"]["menu0ListMap"]
        result = {}
        result['class'] = []
        for item in menu0ListMap:
            if item['typeName'] == "传媒" or item['typeName'] == "视频" or item['typeName'] == "电影":
                for item1 in item['menu2List']:
                    result['class'].append({'type_id': item1['typeId2'], 'type_name': item1['typeName2']})

        return result

    def homeVideoContent(self):
        videos = []
        try:
            data = {
                "command": "WEB_GET_INFO",
                "pageNumber": 1,
                "RecordsPage": 20,
                "typeId": "24",
                "typeMid": "1",
                "languageType": "CN",
                "content": ""
            }
            res = requests.post('https://spiderscloudcn2.51111666.com/forward', headers=headerx, json=data, timeout=15)
            res.encoding = "utf-8"
            json_dict = json.loads(res.text)
            menu0ListMap = json_dict["data"]["resultList"]
            for item in menu0ListMap:
                name1 = item['vod_name'].replace("yy8ycom", "")
                pattern = r'(.*?)-(.*?)-\d+\s+'
                name = re.sub(pattern, '', name1)
                id = item['id']
                pic = item['vod_pic']
                id2 = item['vod_server_id']

                video = {
                    "vod_id": str(id) + '#' + str(id2),
                    "vod_name": name,
                    "vod_pic": pic,
                    "vod_remarks": ''
                }
                videos.append(video)
            result = {'list': videos}
            return result
        except Exception:
            pass

    def categoryContent(self, cid, pg, filter, ext):
        result = {}
        videos = []
        if not pg:
            pg = 1

        # https://yaselulu.autos/?cat=3754&paged=1

        videos = []
        try:
            data = {
                "command": "WEB_GET_INFO",
                "pageNumber": pg,
                "RecordsPage": 20,
                "typeId": cid,
                "typeMid": "1",
                "languageType": "CN",
                "content": ""
            }
            res = requests.post('https://spiderscloudcn2.51111666.com/forward', headers=headerx, json=data, timeout=15)
            res.encoding = "utf-8"
            json_dict = json.loads(res.text)
            menu0ListMap = json_dict["data"]["resultList"]
            for item in menu0ListMap:
                name1 = item['vod_name'].replace("yy8ycom", "")
                pattern = r'(.*?)-(.*?)-\d+\s+'
                name = re.sub(pattern, '', name1)
                id = item['id']
                pic = item['vod_pic']
                id2 = item['vod_server_id']

                video = {
                    "vod_id": str(id) + '#' + str(id2),
                    "vod_name": name,
                    "vod_pic": pic,
                    "vod_remarks": ''
                }
                videos.append(video)
        except Exception:
            pass

        result['list'] = videos
        result['page'] = pg
        result['pagecount'] = 9999
        result['limit'] = 90
        result['total'] = 999999
        return result

    def detailContent(self, ids):
        data2 = {"name": "John", "age": 31, "city": "New York"}
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 6.1; WOW64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/50.0.2661.87 Safari/537.36',
            'Content-Type': 'application/json'
        }
        res1 = requests.post('https://spiderscloudcn2.51111666.com/getDataInit', headers=headers, json=data2, timeout=15)

        js1 = json.loads(res1.text)

        did = ids[0]
        cid, svid = did.split("#")
        videos = []
        result = {}
        data = {
            "command": "WEB_GET_INFO_DETAIL",
            "type_Mid": "1",
            "id": cid,
            "languageType": "CN"
        }
        res = requests.post('https://spiderscloudcn2.51111666.com/forward', headers=headerx, json=data, timeout=15)
        res.encoding = "utf-8"

        json_dict = json.loads(res.text)
        if svid:
            purl = js1['data']['macVodLinkMap'][svid]['LINK_2'] + json_dict['data']["result"]["vod_url"]
        else:
            purl = json_dict['data']["result"]["vod_url"]

        videos.append({
            "vod_id": '',
            "vod_name": '',
            "vod_pic": "",
            "type_name": "ぃぅおか🍬 คิดถึง",
            "vod_year": "",
            "vod_area": "",
            "vod_remarks": "",
            "vod_actor": "",
            "vod_director": "",
            "vod_content": "",
            "vod_play_from": "直链播放",
            "vod_play_url": purl
        })

        result['list'] = videos
        return result

    def playerContent(self, flag, id, vipFlags):
        result = {}
        result["parse"] = 0
        result["playUrl"] = ''
        result["url"] = id
        result["header"] = headerx
        return result

    def searchContentPage(self, key, quick, page):
        # https://yaselulu.autos/?s=%E6%88%91%E7%9A%84&paged=2

        result = {}
        videos = []
        if not page:
            page = 1

        data = {
            "command": "WEB_GET_INFO",
            "pageNumber": page,
            "RecordsPage": 20,
            "typeId": "0",
            "typeMid": "1",
            "languageType": "CN",
            "content": key,
            "type": "1"
        }
        res = requests.post('https://spiderscloudcn2.51111666.com/forward', headers=headerx, json=data, timeout=15)
        res.encoding = "utf-8"
        json_dict = json.loads(res.text)
        menu0ListMap = json_dict["data"]["resultList"]
        for item in menu0ListMap:
            name = item['vod_name'].replace("yy8ycom", "")
            id = item['id']
            pic = item['vod_pic']
            id2 = item['vod_server_id']

            video = {
                "vod_id": str(id) + '#' + str(id2),
                "vod_name": name,
                "vod_pic": pic,
                "vod_remarks": ''
            }
            videos.append(video)

        result['list'] = videos
        result['page'] = page
        result['pagecount'] = 9999
        result['limit'] = 90
        result['total'] = 999999
        return result
    def searchContent(self, key, quick):
        return self.searchContentPage(key, quick, '1')


    def localProxy(self, params):
        if params['type'] == "m3u8":
            return self.proxyM3u8(params)
        elif params['type'] == "media":
            return self.proxyMedia(params)
        elif params['type'] == "ts":
            return self.proxyTs(params)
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
