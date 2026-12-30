# -*- coding: utf-8 -*-
#!/usr/bin/python
# ============================================================
# 遇见短视频 - 随机短视频 TVBox py 数据源
# 接口: api.yujn.cn (www.yujn.cn 遇见API)
#   每次请求返回 1 条随机短视频(快手 kwimgs 直链 mp4)
#   分类: zzxjj(小姐姐) xjj(小姐姐精选) nvda(女大学生)
#         heisis(黑丝) manzhan(漫展)
# 封面: 视频接口无封面字段, 按分类从站内对应图源接口取图作为列表封面
#   zzxjj -> xjjtp(小姐姐图)  xjj -> jk(JK图)
#   nvda  -> hlx_zipai(自拍图集)  heisis -> heisi(黑丝图)
#   manzhan -> cosplay(COS图集)
# 加载方式: 影视仓 / EasyBox / TVBox 系列壳子的 Python 源(T4Loader)
# ============================================================
import sys
import json

try:
    sys.path.append('..')
    from base.spider import Spider
except ImportError:
    # 本地调试用的桩基类; T4Loader 壳子内会命中上面的真实基类
    import requests

    class Spider(object):
        def fetch(self, url, headers=None):
            return requests.get(url, headers=headers, timeout=12)

        def log(self, msg):
            print(msg)


class Spider(Spider):
    # 分类表: type_id 即接口文件名, type=json 参数必带
    CATEGORIES = [
        {'name': '小姐姐', 'id': 'zzxjj'},
        {'name': '小姐姐精选', 'id': 'xjj'},
        {'name': '女大学生', 'id': 'nvda'},
        {'name': '黑丝', 'id': 'heisis'},
        {'name': '漫展', 'id': 'manzhan'},
    ]
    # 各分类的封面图源: value 为取图方式
    #   mode=direct via=redirect -> 接口302到图床: 预取并跟随验证有效最终图URL攒池循环分配
    #   mode=direct via=inline   -> 接口直出图片:   每条列表项带独立序号参数(壳子各自取随机图)
    #   mode=img                 -> JSON 中取 img 字段(可多次请求攒池)
    #   mode=data.images         -> JSON 中取 data.images 数组(可多次请求合并)
    COVER_APIS = {
        'zzxjj':   {'api': 'xjjtp',     'mode': 'direct', 'via': 'redirect', 'times': 8},
        'xjj':     {'api': 'jk',        'mode': 'direct', 'via': 'inline'},
        'nvda':    {'api': 'hlx_zipai', 'mode': 'data.images', 'times': 2},
        'heisis':  {'api': 'heisi',     'mode': 'img',    'times': 3},
        'manzhan': {'api': 'cosplay',   'mode': 'data.images', 'times': 1},
    }
    API = 'http://api.yujn.cn/api/{tid}.php?type=json'
    PAGE_SIZE = 20    # 列表页条数(每条来自一次独立请求)
    HOME_EACH = 2     # 首页各分类抓取条数
    MAX_TRIES = 40    # 单页最大请求次数(容忍失败与重复)

    header = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                      'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36',
    }
    config = {
        'player': {},
        'filter': {},
    }

    def getName(self):
        return '遇见短视频'

    def init(self, extend=''):
        pass

    # ---------- 通用请求与数据拼接 ----------
    def _fetch_url(self, url):
        # 兼容不同版本基类 fetch 的签名差异
        try:
            return self.fetch(url, headers=self.header)
        except TypeError:
            return self.fetch(url)

    def _fetch_one(self, tid):
        rsp = self._fetch_url(self.API.format(tid=tid))
        jo = json.loads(rsp.text)
        if jo.get('code') != 200:
            return None
        vurl = (jo.get('data') or '').strip()
        if not vurl:
            return None
        title = (jo.get('title') or '').strip()
        return {'url': vurl, 'title': title}

    def _category_label(self, tid):
        for c in self.CATEGORIES:
            if c['id'] == tid:
                return c['name']
        return tid

    # ---------- 分类封面图 ----------
    def _cover_pool(self, tid):
        """返回该分类的一组有效封面图 URL(去重保序); 失败时返回空列表(不阻塞列表生成)
        redirect 模式: 请求接口并跟随302, 只保留成功取图的最终URL, 规避图床失效图"""
        cfg = self.COVER_APIS.get(tid)
        if not cfg:
            return []
        if cfg['mode'] == 'direct' and cfg.get('via') == 'inline':
            # inline 模式由 _collect 按条生成序号地址, 这里不需要池
            return []
        api_url = 'http://api.yujn.cn/api/%s.php' % cfg['api']
        times = cfg.get('times', 1)
        urls = []
        try:
            if cfg['mode'] == 'direct' and cfg.get('via') == 'redirect':
                for _ in range(max(1, times)):
                    try:
                        rsp = self._fetch_url(api_url)
                        fin = (getattr(rsp, 'url', '') or '').strip()
                        if fin and fin != api_url and ('yximgs' in fin or '.jpg' in fin or '.png' in fin or '.jpeg' in fin):
                            urls.append(fin)
                    except Exception:
                        # 跟随302后目标失效(404等), 该次取图失败, 继续下一次
                        pass
            else:
                # JSON 图源需带 type=json 参数, 多次请求合并攒池
                for _ in range(max(1, times)):
                    try:
                        rsp = self._fetch_url(api_url + '?type=json')
                        jo = json.loads(rsp.text)
                        if cfg['mode'] == 'img':
                            v = (jo.get('img') or '').strip()
                            if v.startswith('http'):
                                urls.append(v)
                        elif cfg['mode'] == 'data.images':
                            v = (jo.get('data') or {}).get('images') or []
                            urls.extend(u for u in v if isinstance(u, str) and u.startswith('http'))
                    except Exception:
                        pass
            # 去重保序(含尾部空白清理)
            out, seen = [], set()
            for u in urls:
                u = u.strip()
                if u and u not in seen:
                    seen.add(u)
                    out.append(u)
            return out
        except Exception:
            return []

    def _collect(self, tid, count):
        # redirect/JSON 图源: 拉一次封面池循环分配; inline 封面: 每条带独立序号参数
        cover_cfg = self.COVER_APIS.get(tid)
        inline = bool(cover_cfg and cover_cfg['mode'] == 'direct' and cover_cfg.get('via') == 'inline')
        covers = [] if inline else self._cover_pool(tid)
        items = []
        seen = set()
        tries = 0
        while len(items) < count and tries < self.MAX_TRIES:
            tries += 1
            try:
                one = self._fetch_one(tid)
            except Exception:
                one = None
            if not one:
                continue
            if one['url'] in seen:
                continue
            seen.add(one['url'])
            label = self._category_label(tid)
            name = one['title'] if one['title'] else '%s短视频' % label
            if inline:
                # 直出图接口每次随机一张: 带独立序号参数, 避免壳子同URL缓存同图
                pic = 'http://api.yujn.cn/api/%s.php?type=json&r=%d' % (cover_cfg['api'], len(items))
            else:
                pic = covers[len(items) % len(covers)] if covers else ''
            items.append({
                'vod_id': one['url'],
                'vod_name': name,
                'vod_pic': pic,
                'vod_remarks': '随机',
            })
        return items

    # ---------- TVBox 标准接口 ----------
    def homeContent(self, filter):
        result = {
            'class': [{'type_name': c['name'], 'type_id': c['id']} for c in self.CATEGORIES],
        }
        if filter:
            result['filters'] = {}
        return result

    def homeVideoContent(self):
        videos = []
        seen = set()
        for c in self.CATEGORIES:
            for it in self._collect(c['id'], self.HOME_EACH):
                if it['vod_id'] in seen:
                    continue
                seen.add(it['vod_id'])
                videos.append(it)
        return {'list': videos}

    def categoryContent(self, tid, pg, filter, extend):
        page_size = self.PAGE_SIZE
        # 接口无分页语义, 每次返回新的随机集合
        videos = self._collect(tid, page_size)
        return {
            'list': videos,
            'page': pg,
            'pagecount': 1,
            'limit': page_size,
            'total': page_size,
        }

    def detailContent(self, array):
        vid = array[0] if array else ''
        vod = {
            'vod_id': vid,
            'vod_name': '短视频',
            'vod_pic': '',
            'type_name': '',
            'vod_year': '',
            'vod_area': '',
            'vod_remarks': '随机',
            'vod_actor': '',
            'vod_director': '',
            'vod_content': '',
            'vod_play_from': '直链',
            'vod_play_url': '播放$' + vid,
        }
        return {'list': [vod]}

    def searchContent(self, key, quick):
        return {'list': []}

    def playerContent(self, flag, id, vipFlags):
        return {'parse': 0, 'url': id, 'header': json.dumps(self.header)}

    def isVideoFormat(self, url):
        if not url:
            return False
        if url.lower().endswith('.mp4'):
            return True
        return 'kwimgs.com' in url

    def manualVideoCheck(self):
        pass

    def localProxy(self, param):
        return [200, 'video/mp4', '']


if __name__ == '__main__':
    s = Spider()
    s.init()
    s.PAGE_SIZE = 3
    print('getName:', s.getName())
    print('homeContent class:', json.dumps(s.homeContent(False), ensure_ascii=False))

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
