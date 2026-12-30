# -*- coding: utf-8 -*-
import gzip
import json
import re
import ssl
import time
import urllib.request
from html import unescape
from urllib.parse import quote, urljoin

try:
    from base.spider import Spider as BaseSpider
except ImportError:
    class BaseSpider:
        def __init__(self):
            pass
        def getProxyUrl(self):
            return ""
        def localProxy(self, param):
            return None
        def manualVideoCheck(self):
            return False
        def isVideoFormat(self, url):
            return False
        def homeVideoContent(self):
            return {}
        def homeContent(self, filter=False):
            return {}
        def categoryContent(self, tid, pg, filter=False, extend=None):
            return {}
        def searchContent(self, key, quick, pg="1"):
            return {}
        def detailContent(self, ids):
            return {}
        def playerContent(self, flag, id, vipFlags=None):
            return {}


class _FakeResponse:
    def __init__(self, text, binary=False):
        self._text = text
        self._binary = binary

    @property
    def text(self):
        return self._text

    @property
    def content(self):
        return self._text if isinstance(self._text, bytes) else self._text.encode("utf-8", "ignore")

    @property
    def status_code(self):
        return 200


class Spider(BaseSpider):
    DEFAULT_HOST = "https://oklivetv.com"
    DEFAULT_UA = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
    )

    CLASSES = [
        {"type_id": "genre/news", "type_name": "新闻"},
        {"type_id": "genre/music", "type_name": "音乐"},
        {"type_id": "genre/sports", "type_name": "体育"},
        {"type_id": "genre/movies", "type_name": "电影"},
        {"type_id": "genre/entertainment", "type_name": "娱乐"},
        {"type_id": "genre/documentary", "type_name": "纪录"},
        {"type_id": "genre/shows", "type_name": "节目"},
        {"type_id": "genre/regional", "type_name": "地区台"},
        {"type_id": "genre/religious", "type_name": "宗教"},
        {"type_id": "genre/adult-18", "type_name": "成人"},
        {"type_id": "browse", "type_name": "全部频道"},
        {"type_id": "hd-live", "type_name": "高清"},
    ]

    def __init__(self):
        try:
            super().__init__()
        except Exception:
            pass
        self.host = self.DEFAULT_HOST
        self.ua = self.DEFAULT_UA
        self.cookie = ""
        self.timeout = 15
        self.headers = {}
        self._refresh_headers()

    def init(self, extend=""):
        config = self._parse_extend(extend)
        raw_host = str(config.get("host") or self.DEFAULT_HOST).strip().rstrip("/")
        self.host = raw_host
        self.ua = str(config.get("ua") or self.DEFAULT_UA).strip()
        self.cookie = str(config.get("cookie") or "").strip()
        self.timeout = self._safe_int(config.get("timeout"), 15, 5, 60)
        self._refresh_headers()
        return True

    def destroy(self):
        pass

    @staticmethod
    def _safe_int(value, default, minimum=None, maximum=None):
        try:
            number = int(value)
        except (TypeError, ValueError):
            number = default
        if minimum is not None:
            number = max(minimum, number)
        if maximum is not None:
            number = min(maximum, number)
        return number

    @staticmethod
    def _parse_extend(extend):
        if isinstance(extend, dict):
            return dict(extend)
        if not extend:
            return {}
        text = str(extend).strip()
        try:
            value = json.loads(text)
            return value if isinstance(value, dict) else {}
        except Exception:
            pass
        try:
            from urllib.parse import parse_qs
            parsed = parse_qs(text, keep_blank_values=True)
            return {k: v[-1] for k, v in parsed.items()}
        except Exception:
            return {}

    def _refresh_headers(self):
        self.headers = {
            "User-Agent": self.ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": self.host + "/",
        }
        if self.cookie:
            self.headers["Cookie"] = self.cookie

    def _request_raw(self, url, referer="", binary=False):
        if not url:
            return None
        target = self._abs(url)
        if not target.startswith("http"):
            target = self.host + "/" + target.lstrip("/")

        # TVBox/drpy: self.fetch() 优先
        try:
            _fetch = getattr(self, "fetch", None)
            if _fetch:
                h = dict(self.headers)
                if referer:
                    h["Referer"] = referer
                if binary:
                    h["Accept"] = "*/*"
                resp = _fetch(target, h)
                if resp is not None:
                    if isinstance(resp, str):
                        if resp and not self._is_cloudflare_text(resp):
                            return _FakeResponse(resp)
                    elif not binary:
                        if hasattr(resp, "text") and resp.text:
                            t = resp.text
                            if t and not self._is_cloudflare_text(t):
                                return _FakeResponse(t)
                        if hasattr(resp, "content") and resp.content:
                            try:
                                t = resp.content.decode("utf-8", "ignore")
                                if t and not self._is_cloudflare_text(t):
                                    return _FakeResponse(t)
                            except Exception:
                                pass
                    else:
                        if hasattr(resp, "content"):
                            return _FakeResponse(resp.content, binary=True)
                        elif hasattr(resp, "text"):
                            return _FakeResponse(resp.text.encode("utf-8", "ignore"), binary=True)
        except Exception:
            pass

        # Fallback: urllib (local testing / non-drp丫 environments)
        headers = dict(self.headers)
        headers["Accept-Encoding"] = "gzip, deflate"
        if referer:
            headers["Referer"] = referer
        if binary:
            headers["Accept"] = "*/*"

        for attempt in range(2):
            try:
                context = ssl.create_default_context()
                context.check_hostname = False
                context.verify_mode = ssl.CERT_NONE
                req = urllib.request.Request(target, headers=headers)
                with urllib.request.urlopen(req, timeout=self.timeout, context=context) as resp:
                    raw = resp.read()
                    if not binary:
                        text = self._decode_body(raw)
                        if text and not self._is_cloudflare_text(text):
                            return _FakeResponse(text)
                    else:
                        return _FakeResponse(raw, binary=True)
            except Exception:
                if attempt == 0:
                    time.sleep(0.5)
                continue
        return None

    def _decode_body(self, raw):
        try:
            if raw[:2] == b"\x1f\x8b":
                raw = gzip.decompress(raw)
            charset = "utf-8"
            head = raw[:3000].decode("ascii", "ignore").lower()
            match = re.search(r'charset=["\x27]?([\w-]+)', head)
            if match:
                charset = match.group(1)
            try:
                return raw.decode(charset, "ignore")
            except (LookupError, ValueError):
                return raw.decode("utf-8", "ignore")
        except Exception:
            try:
                return raw.decode("utf-8", "ignore")
            except Exception:
                return ""

    @staticmethod
    def _is_cloudflare_text(text):
        if not text:
            return False
        t = text.lower()
        return any(s in t for s in ("just a moment", "checking your browser", "attention required"))

    def _get_text(self, url, referer=""):
        resp = self._request_raw(url, referer=referer)
        return resp.text if resp else ""

    def _abs(self, url):
        if not url:
            return ""
        url = url.strip()
        if url.startswith("//"):
            return "https:" + url
        if url.startswith("http"):
            return url
        if url.startswith("/"):
            return self.host + url
        return self.host + "/" + url.lstrip("/")

    def _clean_title(self, t):
        t = unescape(t or "")
        t = re.sub(r"\s+", " ", t).strip()
        return t

    def _fetch_channel_links(self, text):
        out = []
        for m in re.finditer(
            r'<a[^>]+class="[^"]*clip-link[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
            text, re.S
        ):
            href, inner = m.group(1), m.group(2)
            if not re.search(r'-live/$', href) and '?p=' not in href:
                continue
            title_m = re.search(r'title="([^"]+)"', inner) or re.search(
                r'<span[^>]*class="[^"]*title[^"]*"[^>]*>([^<]+)<', inner
            )
            img_m = re.search(r'<img[^>]+src="([^"]+)"', inner)
            title = unescape(title_m.group(1)).strip() if title_m else ""
            if not title:
                title = re.sub(r'-live/?$', '', href.rstrip('/').split('/')[-1]).replace('-', ' ').title()
            out.append({
                "vod_name": self._clean_title(title),
                "vod_id": href,
                "vod_pic": self._abs(img_m.group(1) if img_m else ""),
            })
        return out

    # ---- TVBox 标准接口 --------------------------------------------------

    def homeContent(self, filter=False):
        try:
            html = self._get_text(self.host + "/")
            items = self._fetch_channel_links(html)
        except Exception:
            items = []
        if not items:
            try:
                html = self._get_text(self.host + "/browse/")
                items = self._fetch_channel_links(html)
            except Exception:
                items = []
        result = {"class": list(self.CLASSES), "list": items}
        if filter:
            result["filters"] = []
        return result

    def homeVideoContent(self):
        return self.homeContent()

    def categoryContent(self, tid, pg, filter=False, extend=None):
        page = self._safe_int(pg, 1, 1)
        url = self.host + "/" + str(tid or "browse").strip("/") + "/"
        items = []
        has_more = False
        try:
            page_url = url
            if page > 1:
                if "?" in page_url:
                    page_url = page_url + ("&" if not page_url.endswith(("?", "&")) else "") + "paged=%d" % page
                else:
                    page_url = page_url.rstrip("/") + "/page/%d/" % page
            html = self._get_text(page_url)
            items = self._fetch_channel_links(html)
            has_more = bool(items) and ("page/%d" % (page + 1) in html or "paged=%d" % (page + 1) in html)
        except Exception:
            items = []
        return {
            "page": page,
            "pagecount": (page + 1) if has_more else page,
            "limit": len(items),
            "total": len(items) if not has_more else page * 40 + 40,
            "list": items,
        }

    def searchContent(self, key, quick=False):
        try:
            html = self._get_text(self.host + "/?s=" + quote(str(key or "")))
            items = self._fetch_channel_links(html)
        except Exception:
            items = []
        return {"list": items}

    def detailContent(self, ids):
        vod_id = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        vod_id = str(vod_id or "").strip()
        if not vod_id:
            return {"list": []}
        vod_id = self._abs(vod_id)
        try:
            html = self._get_text(vod_id)
        except Exception:
            html = ""

        name = ""
        m = re.search(r'<h1[^>]*class="[^"]*entry-title[^"]*"[^>]*>(.*?)</h1>', html, re.S)
        if m:
            name = self._clean_title(re.sub(r'<[^>]+>', '', m.group(1)))
        if not name:
            m = re.search(r'<title>([^<]+)</title>', html)
            name = self._clean_title(m.group(1).split("|")[0]) if m else vod_id.rstrip("/").split("/")[-1]

        pic = ""
        m = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', html)
        if not m:
            m = re.search(r'<img[^>]+class="[^"]*thumb[^"]*"[^>]+src="([^"]+)"', html)
        if not m:
            m = re.search(r'property="og:image" content="([^"]+)"', html)
        if m:
            pic = self._abs(m.group(1))

        desc = ""
        m = re.search(r'<meta[^>]+name="description"[^>]+content="([^"]+)"', html)
        if m:
            desc = unescape(m.group(1)).strip()
        if not desc:
            m = re.search(r'<div[^>]*id="info"[^>]*>(.*?)</div>', html, re.S)
            if m:
                txt = re.sub(r'<[^>]+>', ' ', m.group(1))
                desc = re.sub(r'\s+', ' ', txt).strip()[:500]

        cats = []
        host_escaped = re.escape(self.host)
        for m in re.finditer(
            r'<a[^>]+href="' + host_escaped + r'/(?:genre|europe)/[^"]+"[^>]*>([^<]+)</a>',
            html,
        ):
            c = unescape(m.group(1)).strip()
            if c and c not in cats:
                cats.append(c)
        cname = ",".join(cats[:5])

        play_url = ""
        m = re.search(r'<iframe[^>]+src=["\x27]([^"\x27]*xplay[^"\x27]*)["\x27]', html, re.I)
        if m:
            play_url = self._abs(m.group(1))
        if not play_url:
            play_url = vod_id

        vod = {
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_remarks": "OKLiveTV",
            "vod_year": "",
            "vod_area": "",
            "vod_content": desc,
            "type_name": cname,
            "vod_play_from": "oklivetv",
            "vod_play_url": "播放地址$%s" % play_url,
        }
        return {"list": [vod]}

    def playerContent(self, flag, id, vipFlags=None):
        return {"parse": 0, "url": str(id or ""), "header": json.dumps(self.headers)}

    def isVideoFormat(self, url):
        if not url:
            return False
        ext = url.split("?")[0].split(".")[-1].lower()
        return ext in ("m3u8", "mp4", "flv", "ts", "webm", "mkv")

    def localProxy(self, param):
        return None

    def manualVideoCheck(self):
        return False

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
