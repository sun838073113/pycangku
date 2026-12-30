# coding=utf-8
import json
from base.spider import Spider as BaseSpider
import os

class Spider(BaseSpider):

    def getName(self):
        return "py动作测试"

    def init(self, extend=""):
        self.port = 9980

    def homeContent(self, filter):
        return {
            'class': [
                {'type_id': 'action', 'type_name': '动作'},
            ]
        }

    def homeVideoContent(self):
        return {'list': []}

    def categoryContent(self, tid, pg, filter, extend):
        if int(pg) > 1:
            return {'list': [], 'page': pg}
        return {'list': self._action_list(), 'page': pg}

    def detailContent(self, ids):
        return {'list': []}

    def searchContent(self, key, quick, pg="1"):
        return {'list': []}

    def playerContent(self, flag, id, vipFlags):
        return {'parse': 0, 'url': id}

    def action(self, action_str):
        try:
            obj = json.loads(action_str)
            act = obj.get('action', action_str)
            value = obj.get('value', '')
        except (json.JSONDecodeError, TypeError):
            act = action_str
            value = ''

        if act == '单项输入':
            if isinstance(value, dict) and "text" in value:
                url = value["text"]
                if not url.startswith(('http://', 'https://')):
                    url = 'https://' + url
                return self._handle_webview(url)

        return f'py动作: {act}\n数据: {json.dumps(value, ensure_ascii=False) if value else "无"}'

    def _handle_webview(self, value):
        return {'action': {'actionId': 'OPEN_URL', 'type': 'browser', 'title': 'browser',
                           'height': -50, 'textZoom': 100, 'url': value}}

    # ==================== 数据列表 ====================
    def _action_list(self):
        return [
            self._vod('访问网址', {'actionId': '单项输入', 'id': 'text', 'type': 'input',
                                 'title': '网址输入', 'tip': '请输入网址', 'value': '',
                                 'msg': '请输入网址'}),
            self._vod('youtube', {'actionId': 'OPEN_URL', 'type': 'browser', 'title': 'browser',
                                  'height': -260, 'textZoom': 70, 'url': 'https://m.youtube.com'}),
            self._vod('ebo seks', {'actionId': 'OPEN_URL', 'type': 'browser', 'title': 'browser',
                                  'height': -260, 'textZoom': 70, 'url': 'https://eboseks.one/cat/18-let/'}),
          self._vod('老色胚', {'actionId': 'OPEN_URL', 'type': 'browser', 'title': 'browser',
                                  'height': -260, 'textZoom': 70, 'url': 'https://www.laidhub.com//shorties/ph61311f5650048'}),
                                  self._vod('Anysex', {'actionId': 'OPEN_URL', 'type': 'browser', 'title': 'browser',
                                  'height': -260, 'textZoom': 70, 'url': 'https://theporndude.com/zh/shorties/ph61311f5650048'}),
                                   self._vod('Xvdes', {'actionId': 'OPEN_URL', 'type': 'browser', 'title': 'browser',
                                  'height': -260, 'textZoom': 70, 'url': 'https://www.xvideos.com/shorties/ph61311f5650048'}),
                                  self._vod('XNXX', {'actionId': 'OPEN_URL', 'type': 'browser', 'title': 'browser',
                                  'height': -260, 'textZoom': 70, 'url': 'https://m.drtuber.com/##1/shorties/ph61311f5650048'}),
                                   self._vod('pornhub', {'actionId': 'OPEN_URL', 'type': 'browser', 'title': 'browser',
                                  'height': -260, 'textZoom': 70, 'url': 'https://cn.pornhub.com/shorties/ph61311f5650048'}),

 self._vod('JavRyo[密]', {
    'actionId': 'OPEN_URL',
    'type': 'browser',
    'title': 'browser',
    "style": "fullscreen",
    'height': -260,
    'textZoom': 70,
    'url': 'file:///storage/emulated/0/纯福利1/html/JavRyo[密].html'
}),
 self._vod('catemby', {
    'actionId': 'OPEN_URL',
    'type': 'browser',
    'title': 'browser',
    "style": "fullscreen",
    'height': -260,
    'textZoom': 70,
    'url': 'file:///storage/emulated/0/纯福利1/html/catemby.html'
}),
self._vod('Nostr推荐优化版2', {
    'actionId': 'OPEN_URL',
    'type': 'browser',
    'title': 'browser',
    "style": "fullscreen",
    'height': -260,
    'textZoom': 70,
    'url': 'file:///storage/emulated/0/纯福利1/html/Nostr推荐优化版2.html'
}),

        ]

    @staticmethod
    def _vod(name, config):
        return {
            'vod_id': json.dumps(config, ensure_ascii=False),
            'vod_name': name,
            'vod_tag': 'action'
        }

    def destroy(self):
        pass

    def isVideoFormat(self, url):
        pass

    def manualVideoCheck(self):
        pass

    def localProxy(self, param):
        pass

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
