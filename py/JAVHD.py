# -*- coding: utf-8 -*-
import sys,re,json
from urllib.parse import quote,unquote
sys.path.append('..')
try:
    from base.spider import Spider
except ImportError:
    class Spider:
        def __init__(self):pass
class Spider(Spider):
    def init(self,extend=''):
        self.hdr={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36','Accept':'application/json','X-Requested-With':'XMLHttpRequest'}
    def _get(self,url,jsonmode=False,html=False):
        hdr={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36'}
        if not html:hdr.update({'Accept':'application/json','X-Requested-With':'XMLHttpRequest'})
        try:
            import urllib.parse as up
            url=up.quote(url,safe=':/?=&%.-_')
        except Exception:pass
        for _ in range(4):
            try:
                import requests
                r=requests.get(url,headers=hdr,timeout=20)
                txt=r.text
            except Exception:
                try:
                    import urllib.request
                    req=urllib.request.Request(url,headers=hdr)
                    txt=urllib.request.urlopen(req,timeout=20).read().decode('utf-8',errors='ignore')
                except Exception:return '' if not jsonmode else {}
            m=re.search(r'<meta\s+http-equiv="refresh"\s+content="0;url=\'([^\']+)\'"',txt)
            if m:
                url=m.group(1) if m.group(1).startswith('http') else 'https://javhd.com'+m.group(1)
                continue
            return json.loads(txt) if jsonmode else txt
        return {} if jsonmode else ''
    def _cards(self,t):
        out=[]
        for c in re.findall(r'<thumb-component\s+type-thumb="video"\s+(?:item-id="\d+"\s+)?video-id="(\d+)"\s+link-content="([^"]+)"\s+url-thumb="([^"]+)"\s+video-preview="([^"]*)"(?:\s+has-label="([^"]*)")?\s+title="([^"]+)"',t):
            out.append({'vid':c[0],'link':c[1],'pic':c[2],'preview':c[3],'label':c[4] or 'free','title':c[5]})
        return out
    def homeContent(self,filter=False):
        return {'class':[{'type_id':'justadded','type_name':'最新'},{'type_id':'popular','type_name':'热门'},{'type_id':'top','type_name':'最多播放'}],'list':self.homeVideoContent()}
    def _pic(self,th):
        if isinstance(th,dict):
            for k in ('1130x706','940x530','468x264','374x233'):
                if th.get(k):return th[k]
            return next(iter(th.values()),'')
        return ''
    def homeVideoContent(self):
        j=self._get('https://javhd.com/en/api/content_block?block=custom&pgid=1339887660&isCasting=1&count=24&offset=0&castingPosition=8',True)
        out=[]
        for i in j.get('template',[]):
            if isinstance(i,dict) and i.get('id'):
                out.append({'vod_id':'https://javhd.com'+i.get('studioUrl',''),'vod_name':i.get('title',''),'vod_pic':self._pic(i.get('thumbs')),'vod_remarks':''})
        return out
    def categoryContent(self,tid,pg='1',filter=False,extend={}):
        j=self._get(f'https://javhd.com/en/japanese-porn-videos/{tid}/all/{pg}',True)
        if not j:return {'list':[]}
        items=self._cards(j.get('template',''))
        import math
        pc=max(1,int(math.ceil(j.get('results_count',0)/max(1,j.get('per_page',24)))))
        return {'list':[{'vod_id':i['link'],'vod_name':i['title'],'vod_pic':i['pic'],'vod_remarks':'VIP' if i['label']!='free' else '','vod_content':i['label']} for i in items],'page':int(pg),'pagecount':pc,'limit':j.get('per_page',24),'total':j.get('results_count',0)}
    def detailContent(self,ids):
        if not isinstance(ids,list):ids=[ids]
        u=ids[0]
        if re.fullmatch(r'\d+',u):u=f'https://javhd.com/en/id/{u}/'
        h=self._get(u,html=True)
        if not h:return {'list':[]}
        m=re.search(r'content-path="/en/player_api\?videoId=(\d+)&amp;is_trailer=\d+"',h)
        if not m:m=re.search(r'content-id="(\d+)"',h)
        if not m:return {'list':[]}
        cid=m.group(1)
        t=re.search(r'<title>([^<]*)</title>',h)
        name=(t.group(1).split('|')[0].strip() if t else '')
        p=re.search(r'--playerPoster:\s*url\(([^)]+)\)',h)
        pic=p.group(1) if p else ''
        d=re.search(r'<meta\s+name="description"\s+content="([^"]*)"',h)
        desc=d.group(1) if d else ''
        return {'list':[{'vod_id':u,'vod_name':name,'vod_pic':pic,'vod_content':desc,'vod_play_from':'javhd','vod_play_url':f'完整版$https://javhd.com/en/player_api?videoId={cid}&is_trailer=0'}]}
    def searchContent(self,key,quick=False,pg='1'):
        j=self._get('https://javhd.com/en/search?q='+quote(key),True)
        if not j:return {'list':[]}
        items=self._cards(j.get('template',''))
        return {'list':[{'vod_id':i['link'],'vod_name':i['title'],'vod_pic':i['pic'],'vod_remarks':'VIP' if i['label']!='free' else '','vod_content':i['label']} for i in items]}
    def playerContent(self,flag,id,vipFlags):
        j=self._get(id,True)
        if not j or not j.get('sources'):return {}
        s=sorted(j['sources'],key=lambda x:x.get('res',0),reverse=True)[0]
        return {'parse':0,'url':s.get('src','')}
    def localProxy(self,param):
        return []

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
