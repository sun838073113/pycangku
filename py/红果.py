# -*- coding: utf-8 -*-
"""
红果短剧 · 影视+ / TVBox 蜘蛛源（内置 node 服务自启版 v3）

特点
1. 不需要先手动 nohup 起 node —— 源第一次被调用时自己把 server.js 拉起来（固定 8917）
2. 端口已在跑就复用，绝不重复起（不会出现 EADDRINUSE）
3. 缓存目录自动挑可写位置（绕开安卓 /tmp 不可写的坑）
4. 服务中途挂了，下次请求自动重拉一次再取，不会一崩到底
5. 走到哪一步、卡在哪，都能用 action("diag") 或 --check 看到

extend 写法（都可省）
{"api":"http://127.0.0.1:8917/api","dir":"/storage/emulated/0/hongguo","node":"","auto":1}
  api   服务地址，只写 host:port 也会自动补 /api；host 不是本机时不会去启动
  dir   server.js 所在目录，不填会自动找（脚本同级 / sdcard/hongguo / VodPlus/hongguo ...）
  node  node 可执行文件路径，不填自动找
  auto  1 自动启动（默认），0 只连接不启动

本地自检（Termux / 服务器上用）：
  python3 spider_hongguo.py --check
"""

import json
import os
import socket
import tempfile
import threading
import time
import traceback

try:
    import requests
except Exception:
    requests = None

from urllib.parse import urlencode, urlparse
from urllib.request import Request, build_opener, ProxyHandler

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        pass

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8917
UA = "zaka-hongguo/3.0"

# 进程内共享状态（壳多次实例化 Spider 时复用，避免重复拉起）
_STATE = {
    "lock": threading.Lock(),
    "ready_until": 0.0,
    "tried_at": 0.0,
    "pid": 0,
    "server_dir": "",
    "node_bin": "",
    "cache_dir": "",
    "log_path": "",
    "last_error": "",
    "launch_count": 0,
}

_OPENER = None
_SESSION = None


def _opener():
    global _OPENER
    if _OPENER is None:
        # 强制不走系统代理：壳里常被塞 HTTP_PROXY，127.0.0.1 会连不上
        _OPENER = build_opener(ProxyHandler({}))
    return _OPENER


def _session():
    global _SESSION
    if requests is None:
        return None
    if _SESSION is None:
        try:
            s = requests.Session()
            s.trust_env = False
            s.headers.update({"User-Agent": UA})
            _SESSION = s
        except Exception:
            return None
    return _SESSION


def _http_get(url, timeout=30):
    s = _session()
    if s is not None:
        r = s.get(url, timeout=timeout)
        txt = r.text
    else:
        req = Request(url, headers={"User-Agent": UA})
        with _opener().open(req, timeout=timeout) as f:
            txt = f.read().decode("utf-8", "ignore")
    return json.loads(txt)


def _tail(path, n=8):
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            f.seek(max(0, size - 6000))
            txt = f.read().decode("utf-8", "ignore")
        lines = [x for x in txt.splitlines() if x.strip()]
        return "\n".join(lines[-n:])
    except Exception:
        return ""


def _writable(path):
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".zaka_probe")
        with open(probe, "w") as f:
            f.write("1")
        os.remove(probe)
        return True
    except Exception:
        return False


class Spider(BaseSpider):
    def __init__(self):
        try:
            super(Spider, self).__init__()
        except Exception:
            pass
        self.host = DEFAULT_HOST
        self.port = DEFAULT_PORT
        self.api = "http://%s:%d/api" % (DEFAULT_HOST, DEFAULT_PORT)
        self.timeout = 30
        self.boot_timeout = 25
        self.auto_start = True
        self.server_dir = ""
        self.node_bin = ""
        self.last_error = ""

    # ---------------- 初始化 ----------------

    def init(self, extend=""):
        cfg = {}
        if isinstance(extend, dict):
            cfg = dict(extend)
        elif isinstance(extend, str) and extend.strip():
            txt = extend.strip()
            if txt.startswith("{"):
                try:
                    cfg = json.loads(txt)
                except Exception:
                    cfg = {}
            elif txt.startswith("http"):
                cfg = {"api": txt}

        api = str(cfg.get("api") or "").strip()
        if api:
            if "://" not in api:
                api = "http://" + api
            p = urlparse(api)
            if p.hostname:
                self.host = p.hostname
            if p.port:
                self.port = int(p.port)
            path = (p.path or "").rstrip("/")
            if not path:
                path = "/api"
            self.api = "%s://%s%s%s" % (
                p.scheme or "http",
                p.netloc,
                path,
                ("?" + p.query) if p.query else "",
            )
        else:
            self.api = "http://%s:%d/api" % (self.host, self.port)

        if cfg.get("port"):
            try:
                self.port = int(cfg["port"])
                if not api:
                    self.api = "http://%s:%d/api" % (self.host, self.port)
            except Exception:
                pass
        if cfg.get("host"):
            self.host = str(cfg["host"])
            if not api:
                self.api = "http://%s:%d/api" % (self.host, self.port)
        if cfg.get("dir"):
            self.server_dir = str(cfg["dir"])
        if cfg.get("node"):
            self.node_bin = str(cfg["node"])
        if cfg.get("timeout"):
            try:
                self.timeout = int(cfg["timeout"])
            except Exception:
                pass
        if cfg.get("boot_timeout"):
            try:
                self.boot_timeout = int(cfg["boot_timeout"])
            except Exception:
                pass
        if "auto" in cfg:
            v = cfg.get("auto")
            if isinstance(v, str):
                self.auto_start = v.strip().lower() not in ("0", "false", "no", "off", "")
            else:
                self.auto_start = bool(v)

        # 指向别的机器时不做本地启动
        if self.host not in ("127.0.0.1", "localhost", "0.0.0.0", "::1"):
            self.auto_start = False
        return None

    # ---------------- 环境探测 ----------------

    def _port_alive(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(0.6)
        try:
            return s.connect_ex((self.host, self.port)) == 0
        except Exception:
            return False
        finally:
            try:
                s.close()
            except Exception:
                pass

    def _health(self):
        try:
            d = _http_get("http://%s:%d/health" % (self.host, self.port), timeout=2.5)
            if isinstance(d, dict) and d.get("ok"):
                if d.get("cacheDir"):
                    _STATE["cache_dir"] = d.get("cacheDir")
                if d.get("version"):
                    _STATE["version"] = d.get("version")
                return True
        except Exception:
            return False
        return False

    def _candidates(self):
        out = []

        def add(p):
            if not p:
                return
            try:
                p = os.path.abspath(str(p))
            except Exception:
                return
            if p not in out:
                out.append(p)

        add(self.server_dir)
        here = ""
        try:
            here = os.path.dirname(os.path.abspath(__file__))
        except Exception:
            here = ""
        for base in (here, os.getcwd()):
            add(base)
            add(os.path.join(base, "hongguo"))
            add(os.path.join(base, "..", "hongguo"))
        for p in (
            "/storage/emulated/0/hongguo",
            "/sdcard/hongguo",
            "/storage/emulated/0/VodPlus/hongguo",
            "/storage/emulated/0/TVBox/hongguo",
            "/storage/emulated/0/Download/hongguo",
            "/storage/emulated/0/Packages/hongguo",
            "/data/local/tmp/hongguo",
            "/data/data/com.termux/files/home/hongguo",
            "/tmp/hongguo",
            os.path.join(tempfile.gettempdir(), "hongguo"),
        ):
            add(p)
        for p in list(sys_path_dirs()):
            add(os.path.join(p, "hongguo"))
        return out

    def _find_server_dir(self):
        for d in self._candidates():
            try:
                if os.path.isfile(os.path.join(d, "server.js")):
                    return d
            except Exception:
                continue
        # 兜底：在有限深度内找一次（限制目录数与耗时，避免卡死）
        roots = []
        try:
            roots.append(os.path.dirname(os.path.abspath(__file__)))
        except Exception:
            pass
        roots.extend([os.getcwd(), "/storage/emulated/0", "/sdcard"])
        deadline = time.time() + 4.0
        seen = 0
        for root in roots:
            if not root or not os.path.isdir(root):
                continue
            for dirpath, dirnames, filenames in os.walk(root):
                seen += 1
                if seen > 1200 or time.time() > deadline:
                    break
                depth = dirpath[len(root):].count(os.sep)
                if depth >= 3:
                    dirnames[:] = []
                else:
                    dirnames[:] = [x for x in dirnames if not x.startswith(".") and x not in ("node_modules", "Android", "DCIM")]
                if "server.js" in filenames and (
                    "cenc.js" in filenames
                    or "package.json" in filenames
                    or "node_modules" in dirnames
                    or os.path.basename(dirpath).lower() == "hongguo"
                ):
                    return dirpath
            if seen > 1200 or time.time() > deadline:
                break
        return ""

    def _find_node(self):
        if self.node_bin:
            if os.path.isfile(self.node_bin) or find_in_path(self.node_bin):
                return self.node_bin
        for env_key in ("HONGGUO_NODE", "NODE_BIN", "NODE"):
            v = os.environ.get(env_key)
            if v and os.path.exists(v):
                return v
        cands = ["node", "nodejs"]
        for p in (
            "/system/bin/node",
            "/system/xbin/node",
            "/data/data/com.termux/files/usr/bin/node",
            "/data/local/tmp/node",
            "/usr/local/bin/node",
            "/usr/bin/node",
            "/usr/bin/nodejs",
            "/opt/bin/node",
        ):
            cands.append(p)
        for c in cands:
            p = find_in_path(c)
            if p:
                return p
        return ""

    def _pick_cache(self, server_dir):
        cands = []
        if server_dir:
            cands.extend([os.path.join(server_dir, "cache"), os.path.join(server_dir, "stream-cache")])
        cands.extend([
            "/data/local/tmp/hongguo-stream",
            "/storage/emulated/0/Android/data/.hongguo-cache",
            "/sdcard/.hongguo-cache",
            os.path.join(tempfile.gettempdir(), "hongguo-stream"),
        ])
        for c in cands:
            if _writable(c):
                return c
        return tempfile.gettempdir()

    def _pick_log(self, server_dir):
        cands = []
        if server_dir:
            cands.append(os.path.join(server_dir, "service.log"))
        cands.extend([
            "/data/local/tmp/hongguo-service.log",
            os.path.join(tempfile.gettempdir(), "hongguo-service.log"),
        ])
        for c in cands:
            try:
                d = os.path.dirname(c) or "."
                if _writable(d):
                    return c
            except Exception:
                continue
        return os.path.join(tempfile.gettempdir(), "hongguo-service.log")

    # ---------------- 启动服务 ----------------

    def _spawn(self, node, server_dir, cache_dir):
        log_path = self._pick_log(server_dir)
        env = dict(os.environ)
        env["PORT"] = str(self.port)
        env["STREAM_CACHE_DIR"] = cache_dir
        env["NODE_ENV"] = env.get("NODE_ENV", "production")
        env.pop("HTTP_PROXY", None)
        env.pop("HTTPS_PROXY", None)
        env.pop("http_proxy", None)
        env.pop("https_proxy", None)

        err = ""
        # 方式一：subprocess 直起，独立会话（壳退出后尽量不死）
        try:
            import subprocess

            logf = open(log_path, "ab", buffering=0)
            kw = dict(cwd=server_dir, env=env, stdout=logf, stderr=logf, stdin=subprocess.DEVNULL)
            try:
                kw["start_new_session"] = True
            except Exception:
                pass
            try:
                kw["preexec_fn"] = os.setsid
            except Exception:
                pass
            p = subprocess.Popen([node, "server.js"], **kw)
            _STATE["pid"] = p.pid
            return True, "subprocess", log_path
        except Exception:
            err = traceback.format_exc(limit=2)

        # 方式二：os.system + nohup（部分壳禁用 subprocess 时还能走）
        try:
            quoted_dir = "'" + server_dir.replace("'", "'\\''") + "'"
            quoted_cache = "'" + cache_dir.replace("'", "'\\''") + "'"
            quoted_log = "'" + log_path.replace("'", "'\\''") + "'"
            line = "cd %s && PORT=%d STREAM_CACHE_DIR=%s nohup %s server.js >> %s 2>&1 &" % (
                quoted_dir, self.port, quoted_cache, node, quoted_log)
            rc = os.system(line)
            if rc == 0:
                return True, "nohup", log_path
            err += "\n[nohup] rc=%s" % rc
        except Exception:
            err += "\n" + traceback.format_exc(limit=2)

        return False, err.strip(), log_path

    def ensure_server(self, force=False):
        """确保 node 服务在跑。返回 (ok, msg)"""
        lock = _STATE["lock"]
        with lock:
            if self._health():
                _STATE["ready_until"] = time.time() + 30
                return True, "running"
            if _STATE["ready_until"] > time.time() and self._port_alive():
                return True, "running(cached)"
            if self._port_alive():
                # 端口被占：可能是旧版无 /health，直接当可用，交给请求去判断
                _STATE["ready_until"] = time.time() + 15
                return True, "port-busy"
            if not self.auto_start:
                return False, "auto_start=0，仅连接不启动"
            if not force and (time.time() - _STATE["tried_at"] < 15):
                return False, _STATE["last_error"] or "刚刚尝试过，稍后再试"

            _STATE["tried_at"] = time.time()

            node = self._find_node()
            if not node:
                _STATE["last_error"] = "没找到 node（装一个，或在 ext 里用 node 指定路径）"
                return False, _STATE["last_error"]

            server_dir = self._find_server_dir()
            if not server_dir:
                _STATE["last_error"] = "没找到 server.js，请在 ext 里用 dir 指定 hongguo 目录"
                return False, _STATE["last_error"]

            cache_dir = self._pick_cache(server_dir)
            ok, msg, log_path = self._spawn(node, server_dir, cache_dir)
            _STATE["server_dir"] = server_dir
            _STATE["node_bin"] = node
            _STATE["cache_dir"] = cache_dir
            _STATE["log_path"] = log_path
            if not ok:
                _STATE["last_error"] = "启动失败：%s" % msg
                return False, _STATE["last_error"]

            _STATE["launch_count"] += 1
            deadline = time.time() + max(6, int(self.boot_timeout))
            while time.time() < deadline:
                if self._health():
                    _STATE["ready_until"] = time.time() + 30
                    _STATE["last_error"] = ""
                    return True, "started(%s)" % msg
                time.sleep(0.4)

            tail = _tail(log_path, 8)
            _STATE["last_error"] = "启动后没就绪，日志尾部：" + (tail or "(空)")
            return False, _STATE["last_error"]

    # ---------------- 请求 ----------------

    def _fetch(self, params):
        url = self.api + ("&" if "?" in self.api else "?") + urlencode(params)
        return _http_get(url, timeout=self.timeout)

    def _get(self, params, retry=True):
        try:
            self.ensure_server()
        except Exception:
            pass
        try:
            return self._fetch(params)
        except Exception as e:
            self.last_error = str(e)
            if not retry:
                raise
            try:
                self.ensure_server(force=True)
            except Exception:
                pass
            time.sleep(0.6)
            return self._fetch(params)

    # ---------------- 蜘蛛接口 ----------------

    def getDependence(self):
        return []

    def homeContent(self, filter=None):
        try:
            d = self._get({"ac": "class"})
            return {"class": d.get("class", []), "filters": d.get("filters", {}) or {}}
        except Exception as e:
            self.last_error = str(e)
            return {"class": [], "filters": {}}

    def homeVideoContent(self):
        try:
            d = self._get({"ac": "vod_list", "pg": 1})
            return {"list": d.get("list", [])}
        except Exception as e:
            self.last_error = str(e)
            return {"list": []}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        try:
            pg = max(1, int(str(pg or 1)))
        except Exception:
            pg = 1
        params = {"ac": "vod_list", "t": tid, "pg": pg}
        if isinstance(filter, dict) and filter.get("genre"):
            params["t"] = filter["genre"]
        try:
            d = self._get(params)
            return {
                "list": d.get("list", []),
                "page": pg,
                "pagecount": d.get("pagecount", pg),
                "limit": 20,
                "total": d.get("total", 0),
            }
        except Exception as e:
            self.last_error = str(e)
            return {"list": [], "page": pg, "pagecount": pg, "limit": 20, "total": 0}

    def searchContent(self, key, quick=False, pg="1"):
        try:
            pg = max(1, int(str(pg or 1)))
        except Exception:
            pg = 1
        try:
            d = self._get({"ac": "vod_list", "wd": key, "pg": pg})
            return {"list": d.get("list", []), "page": pg, "pagecount": d.get("pagecount", pg)}
        except Exception as e:
            self.last_error = str(e)
            return {"list": [], "page": pg, "pagecount": pg}

    def detailContent(self, ids):
        if isinstance(ids, (list, tuple)):
            sid = str(ids[0]) if ids else ""
        else:
            sid = str(ids or "")
        try:
            d = self._get({"ac": "detail", "ids": sid})
            return {"list": d.get("list", [])}
        except Exception as e:
            self.last_error = str(e)
            return {"list": []}

    def playerContent(self, flag, ids, vipFlags=None):
        if isinstance(ids, (list, tuple)):
            eid = str(ids[0]) if ids else ""
        else:
            eid = str(ids or "")
        try:
            d = self._get({"ac": "play", "id": eid})
            url = d.get("url", "") or ""
            # 服务返回的是本地解密代理地址；把 host/port 对齐成当前配置（改端口也不会串）
            if url:
                try:
                    p = urlparse(url)
                    if p.hostname in ("127.0.0.1", "localhost", "0.0.0.0", "::1") or not p.hostname:
                        url = "%s://%s:%d%s%s" % (
                            p.scheme or "http", self.host, self.port,
                            p.path or "/", ("?" + p.query) if p.query else "")
                except Exception:
                    pass
            return {
                "parse": 0,
                "jx": 0,
                "playUrl": "",
                "url": url,
                "header": d.get("header", {}) or {},
                "format": d.get("format", "video/mp4"),
            }
        except Exception as e:
            self.last_error = str(e)
            return {"parse": 1, "jx": 0, "playUrl": "", "url": "", "header": {}}

    def localProxy(self, param):
        if isinstance(param, str):
            try:
                param = json.loads(param)
            except Exception:
                param = {}
        return [404, "text/plain", b"Not Found", {}]

    def manualVideoCheck(self):
        return False

    def isVideoFormat(self, url):
        return False

    def action(self, action):
        # 影视+ 的"源信息/调试"里能看到这些，排查用
        if action in ("diag", "info", "debug", ""):
            try:
                alive = self._port_alive()
            except Exception:
                alive = False
            return {
                "api": self.api,
                "port": self.port,
                "auto": self.auto_start,
                "port_alive": alive,
                "server_dir": _STATE.get("server_dir", ""),
                "node": _STATE.get("node_bin", ""),
                "cache_dir": _STATE.get("cache_dir", ""),
                "log": _STATE.get("log_path", ""),
                "launches": _STATE.get("launch_count", 0),
                "last_error": self.last_error or _STATE.get("last_error", ""),
            }
        return {}

    def destroy(self):
        # 不杀 node：它要常驻给播放器取流
        return None


# ---------------- 小工具 ----------------

def sys_path_dirs():
    import sys
    return [p for p in list(sys.path) if p]


def find_in_path(name):
    if not name:
        return ""
    if os.path.isabs(name) and os.path.exists(name):
        return name
    try:
        import shutil
        p = shutil.which(name)
        if p:
            return p
    except Exception:
        pass
    for d in (os.environ.get("PATH") or "").split(os.pathsep):
        if not d:
            continue
        cand = os.path.join(d, name)
        if os.path.exists(cand):
            return cand
    return ""


# ---------------- 命令行自检 ----------------

def _cli():
    import sys
    cfg = {}
    args = sys.argv[1:]
    for a in args:
        if a.startswith("--ext="):
            cfg = a[len("--ext="):]
    sp = Spider()
    sp.init(cfg)
    print("== 红果 py 源自检 ==")
    print("api        :", sp.api)
    print("auto_start :", sp.auto_start)
    node = sp._find_node()
    print("node       :", node or "(未找到)")
    if node:
        os.system("%s -v" % node)
    print("server_dir :", sp._find_server_dir() or "(未找到)")
    print("port_alive :", sp._port_alive())
    t0 = time.time()
    ok, msg = sp.ensure_server(force=True)
    print("ensure     :", ok, msg, "(%.1fs)" % (time.time() - t0))
    print("state      :", json.dumps(_STATE.get("cache_dir", ""), ensure_ascii=False))
    try:
        print("class      :", json.dumps(sp.homeContent(), ensure_ascii=False)[:300])
        print("list       :", len(sp.homeVideoContent().get("list", [])), "条")
    except Exception as e:
        print("查询失败   :", e)
    print("diag       :", json.dumps(sp.action("diag"), ensure_ascii=False))
    tail = _tail(_STATE.get("log_path", ""), 10)
    if tail:
        print("--- 日志尾部 ---")
        print(tail)


if __name__ == "__main__":
    _cli()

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
