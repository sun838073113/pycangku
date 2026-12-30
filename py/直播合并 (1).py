# -*- coding: utf-8 -*-
# @Author  : 陆小凤
# @Time    : 2026/7/28
"""
全能直播聚合插件 V1（分层过滤版）

功能特性：
- 极速启动：代理测试与频道加载完全并行，不阻塞
- 智能代理：三种模式（关闭/视频/全局），自动缓存可用代理
- 自动解密：支持 PNG/BMP/JPEG/AES-CBC/Base64/外部API 解密
- 多源聚合：支持 .py 子模块 + .txt/.m3u/.json 直连源
- 跨源去重：相同分类自动加 [1] [2] 序号
- 全中文配置：所有参数支持中文，兼容英文（如 分类包含 ↔ group_include）
- 简化输入：纯URL列表自动识别类型
- 后台刷新：定时自动更新频道列表
- 播放重试：网络抖动自动重试一次
- 性能监控：启动和刷新各阶段耗时一目了然
- 分层过滤：分类级 + 节目级分离，支持白/黑名单快速通道

================================================================================
一、全局参数（在 ext 顶层设置）
================================================================================
| 参数名            | 类型     | 默认值                     | 说明 |
|-------------------|----------|----------------------------|------|
| 启用日志          | bool     | 否                         | 是否写入日志文件，可选 是/否/true/false |
| 日志级别          | str      | info                       | 可选 debug / info / error，控制日志详细度 |
| 代理              | list/str | []                         | 代理地址列表，如 ["http://127.0.0.1:2080"]，支持单个字符串 |
| 代理超时          | int      | 10                         | 总测试等待秒数，所有代理并发测试，超时后未找到可用则降级直连 |
| 代理测试超时      | int      | max(3, 代理超时//2)        | 单个代理连接超时，用于测试代理可用性 |
| 分类包含          | list/str | []                         | 分类名（group）必须包含的关键词（子串或正则），未命中则丢弃整个分类 |
| 分类排除          | list/str | []                         | 分类名包含则丢弃整个分类（优先级高于分类包含） |
| 节目包含          | list/str | []                         | 节目名（name）或 URL 必须包含的关键词（子串或正则），未命中则丢弃该频道 |
| 节目排除          | list/str | []                         | 节目名或 URL 包含则丢弃该频道（优先级高于节目包含） |
| 分类白名单        | list/str | []                         | 分类名精确匹配（忽略大小写），匹配则整个分类直接保留，跳过所有过滤（最高优先级，仅次于黑名单） |
| 分类黑名单        | list/str | []                         | 分类名精确匹配，匹配则整个分类直接丢弃（最高优先级） |
| 重复阈值          | int      | 3                          | 分组内相同 URL 数量 ≥ 此值时，丢弃整个分组 |
| 刷新间隔          | int      | 0                          | 秒，>0 则后台定时刷新，0 表示不刷新 |
| 占位名称          | str      | ↓↓↓↓↓↓                     | 源分组之间的占位频道显示名称 |
| 外部解密API       | str      | 内置                       | 自定义解密接口地址，用于外部服务解密 |
| 播放列表          | bool     | 不下载                     | 是否将生成的播放列表异步保存到下载目录 |
| 下载目录          | str      | /storage/emulated/0/download/logs/ | 日志和播放列表存储路径 |

注意：
- 分类包含/排除 仅作用于分类名（group），节目包含/排除 同时作用于节目名（name）和 URL（url）。
- 白名单/黑名单采用**全量精确匹配**（去除首尾空格，不区分大小写），适合“军事频道”这类固定分类名。
- 包含/排除支持**正则表达式**（若包含正则元字符，则按正则匹配），否则按子串匹配（不区分大小写）。

================================================================================
二、数据源配置（在 ext 中配置）
================================================================================
1. 直播（详细源列表）  —— 兼容英文名 "lives"
   数组，每个元素为对象，可包含以下字段：
   - name: 源名称（必填）
   - api: .py 子模块路径（本地或远程 URL）
   - url: 直连源地址（.txt / .m3u / .json 等）
   - 代理: 该源独立的代理模式（覆盖全局），取值参见第三节
   - header: 自定义请求头对象（如 {"User-Agent": "xxx"}）
   - ua: 用户代理字符串（快捷设置，会合并到 header）
   - Referer: 引用页（快捷设置）
   - ext: 传递给子模块的额外参数（子模块内部使用）

2. 接口_单仓（远程仓库列表） —— 兼容 "lives_urls"
   数组，每个元素为远程 JSON 地址，返回完整的 lives 数组或包含 lives 字段的对象。

3. 接口_直播（简化源列表） —— 兼容 "lives_url"
   数组，每个元素为纯 URL 字符串，自动识别 .py 或其它格式，生成源名称。

示例：
"直播": [
    { "name": "中央台", "api": "./live_ysp.py", "代理": "视频代理" }
],
"接口_单仓": ["https://example.com/config.json"],
"接口_直播": ["https://example.com/live.txt"]

================================================================================
三、代理模式详解（重要）
================================================================================
代理有三种模式，作用于：
- 全局：在 ext 顶层设置 "代理": [地址列表]
- 源级：在 "直播" 的每个源对象中设置 "代理": 模式值（覆盖全局）

模式值（中英文均可）：
| 中文        | 英文等价                     | 行为说明 |
|-------------|------------------------------|----------|
| 关闭代理    | noproxy / no / off / false   | 完全不使用代理，所有请求直连（默认） |
| 视频代理    | proxy / video / true         | 获取频道列表（初始加载）时**不用代理**；播放（M3U8/TS）时**使用代理**（若代理可用） |
| 全局代理    | allproxy / all / global      | 获取频道列表和播放**都使用代理**（若代理不可用则跳过该源） |

注意：
- 代理列表会先测试缓存（24小时有效），失效后并发测试，第一个可用即采用。
- 视频代理模式下，如果代理未就绪，播放请求会等待最多5秒，超时则降级直连。
- 全局代理模式会等待代理就绪（最多15秒），若仍不可用则跳过该源（不加载）。

示例：
{
  "代理": ["http://127.0.0.1:2080"],
  "直播": [
    { "name": "中央台", "url": "http://a.com/live.m3u", "代理": "视频代理" },
    { "name": "海外台", "api": "http://b.com/oversea.py", "代理": "全局代理" }
  ]
}

================================================================================
四、请求头（Headers）设置
================================================================================
请求头可以设置：
1. 全局统一请求头：在 ext 顶层没有直接入口，但可在每个源中单独设置。
2. 源级请求头：在 "直播" 的每个源对象中通过 "header" 对象自定义，也可用快捷字段 "ua" 和 "Referer"。

优先级（从高到低）：
1. 源内 "header" 对象直接指定的键（完全覆盖）。
2. 源内 "ua" 字段（设置 User-Agent）。
3. 源内 "Referer" 字段。
4. 插件默认 User-Agent: "okhttp/4.12.0"。

示例：
{
  "直播": [
    {
      "name": "自定义头源",
      "url": "http://example.com/tv.m3u",
      "header": {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": "https://example.com",
        "X-Custom": "myvalue"
      }
    },
    {
      "name": "快捷UA",
      "url": "http://example2.com/live.txt",
      "ua": "Mozilla/5.0 (iPhone; CPU iPhone OS 14_0 like Mac OS X)",
      "Referer": "https://example2.com"
    }
  ]
}

注意：
- 对于 .py 子模块，请求头通常在子模块内部处理，但父级可通过 "ext" 传递参数（如 header）供子模块使用。
- 直连源（url）获取频道列表时，会使用上述 headers。
- 播放（M3U8/TS）时，同样会携带这些 headers（通过 quick 或 external 代理）。

================================================================================
五、完整配置示例（jsm.json 中 lives[] 内容）
================================================================================
{
  "name": "直播合并",
  "api": "./直播合并_v1.py",   // 请确保文件名与代码文件一致，路径根据自己部署调整
  "ext": {
    "启用日志": "是",
    "日志级别": "info",
    "代理": ["http://127.0.0.1:2080", "http://127.0.0.1:10172"],
    "代理超时": 10,
    "代理测试超时": 4,

    // ---------- 分层过滤参数 ----------
    "分类包含": ["央视", "卫视", "新闻-"],          // 分类名必须包含这些（任意一个）
    "分类排除": ["测试", "轮播-"],                // 分类名包含则丢弃
    "节目包含": ["CCTV", "卫视", "-bjtv"],        // 节目名或URL包含则保留
    "节目排除": ["失效地址", "expired.com"],      // 节目名或URL包含则丢弃
    "分类白名单": ["军事频道", "纪录频道"],        // 精确匹配，直接保留整个分类
    "分类黑名单": ["广告源", "无效分类"],          // 精确匹配，直接丢弃

    "重复阈值": 3,
    "刷新间隔": 600,
    "占位名称": "↓↓↓↓↓↓",
    "外部解密API": "https://xn--v4q818bf34b.cc/helper/api.php",  // 可选，内置默认

    // ---------- 数据源 ----------
    "直播": [   // 也可用 "lives"
      {
        "代理": "视频代理",
        "name": "电视直播",
        "api": "https://your-domain.com/lz/py/live_ysp.py",  // 请替换为实际地址
        "header": {"User-Agent": "Mozilla/5.0"}
      },
      {
        "name": "体育直播",
        "api": "https://your-domain.com/lz/py/ytbzb.py",
        "代理": "全局代理",
        "ext": {"channels": "https://your-domain.com/lz/json/油管直播.txt"}
      },
      {
        "name": "本地列表",
        "url": "https://your-domain.com/live.m3u",
        "ua": "CustomUA/1.0",
        "Referer": "https://your-domain.com"
      }
    ],

    "接口_单仓": [   // 也可用 "lives_urls"
      "https://gh-proxy.org/https://raw.githubusercontent.com/xxx/xxx.json"
    ],

    "接口_直播": [   // 也可用 "lives_url"
      "https://your-domain.com/lz/py/live_ysp.py",
      "https://your-domain.com/live.txt"
    ]
  }
}

过滤执行顺序（由高到低）：
1. 分类黑名单 → 整个分类丢弃
2. 分类白名单 → 整个分类保留，跳过后续所有过滤
3. 分类排除 → 匹配则丢弃
4. 分类包含 → 不匹配则丢弃
5. 节目排除 → 匹配则丢弃该频道
6. 节目包含 → 不匹配则丢弃该频道

================================================================================
六、更新日志
================================================================================
v1 (2026-07-28)
- 重构过滤体系：采用分类/节目分层，新增白名单/黑名单
- 节目包含/排除同时检测 name 和 url，方便过滤失效地址
- 移除旧的 包含关键词/排除关键词/匹配字段/白名单源
- 新增日志级别控制、代理超时独立配置、占位名称可定制
- 增加启动各阶段耗时监控
- 支持 ETag/Last-Modified 条件请求缓存 .py 模块
- 播放请求增加单次自动重试
- 视频代理模式下向子模块传递代理作为备选
- 线程池安全关闭、解密函数去重、细粒度代理超时、主动缓存清理
"""
import re, sys, os, time, json, base64, struct, hashlib, threading, importlib.util
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin, urlparse, urlencode, parse_qs, urlunparse
from collections import OrderedDict
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from urllib3.exceptions import InsecureRequestWarning

requests.packages.urllib3.disable_warnings(InsecureRequestWarning)

try:
    from base.spider import Spider as BaseSpider
except ImportError:
    class BaseSpider:
        def getProxyUrl(self): return "http://127.0.0.1:9978/proxy?do=py&"
        def init(self, extend): pass
        def getName(self): return "Live"
        def liveContent(self, url): return ""
        def localProxy(self, params): return []
        def destroy(self): return ""

# ========================= 常量 =========================
DEFAULT_EXTERNAL_API_URL = "https://xn--v4q818bf34b.cc/helper/api.php"
CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cache')
os.makedirs(CACHE_DIR, exist_ok=True)

PROXY_OFF = '关闭代理'
PROXY_VIDEO = '视频代理'
PROXY_ALL = '全局代理'

PROXY_ALIASES = {
    '关闭代理': PROXY_OFF, 'noproxy': PROXY_OFF, 'no': PROXY_OFF, 'off': PROXY_OFF,
    'false': PROXY_OFF, '0': PROXY_OFF, '': PROXY_OFF, False: PROXY_OFF, None: PROXY_OFF,
    '视频代理': PROXY_VIDEO, 'proxy': PROXY_VIDEO, 'video': PROXY_VIDEO,
    'true': PROXY_VIDEO, '1': PROXY_VIDEO, True: PROXY_VIDEO,
    '全局代理': PROXY_ALL, 'allproxy': PROXY_ALL, 'all': PROXY_ALL, 'global': PROXY_ALL,
}

BOOL_MAP = {'是': True, '否': False, '下载': True, '不下载': False, 'true': True, 'false': False,
            '1': True, '0': False, True: True, False: False}

DEFAULT_LOG_DIR = '/storage/emulated/0/download/logs/'
LOG_LEVELS = {'debug': 0, 'info': 1, '警告': 1, 'warn': 1, '错误': 2, 'error': 2}

class Logger:
    def __init__(self):
        self.enabled = False
        self.log_dir = DEFAULT_LOG_DIR
        self.level = 1
        self._buf = []
        self._lock = threading.Lock()

    def set_log_dir(self, path):
        if path and isinstance(path, str):
            self.log_dir = path.rstrip('/') + '/'

    def set_enabled(self, v):
        self.enabled = BOOL_MAP.get(v, bool(v))
        if self.enabled:
            self._buf.clear()

    def set_level(self, v):
        if isinstance(v, str):
            self.level = LOG_LEVELS.get(v.lower(), 1)
        elif isinstance(v, int):
            self.level = max(0, min(2, v))

    def log(self, msg, data=None):
        if not self.enabled or self.level > 1:
            return
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        if data is not None:
            line += ' ' + json.dumps(data, ensure_ascii=False, default=str)[:500]
        with self._lock:
            self._buf.append(line)
            if len(self._buf) >= 50:
                self._flush()

    def debug(self, msg, data=None):
        if not self.enabled or self.level > 0:
            return
        self.log(f"[D] {msg}", data)

    def _flush(self):
        if not self._buf:
            return
        try:
            os.makedirs(self.log_dir, exist_ok=True)
            log_file = os.path.join(self.log_dir, 'live_plugin.log')
            with open(log_file, 'a', encoding='utf-8') as f:
                f.write('\n'.join(self._buf) + '\n')
            self._buf.clear()
        except Exception:
            pass

    def flush(self):
        with self._lock:
            self._flush()

# ========================= 解密模块（不变） =========================
_HAS_AES = False
_AES_MODE = None
try:
    from Crypto.Cipher import AES as _AES_IMPL
    _AES_MODE = 'pycryptodome'
    _HAS_AES = True
except ImportError:
    try:
        import pyaes as _AES_IMPL
        _AES_MODE = 'pyaes'
        _HAS_AES = True
    except ImportError:
        pass

def _pad_key(k): return k + "0000000000000000"[:16 - len(k)]

def _aes_decrypt(cipher_bytes, key, iv):
    kb = _pad_key(key).encode('latin-1')
    ib = _pad_key(iv).encode('latin-1')
    if _AES_MODE == 'pycryptodome':
        return _AES_IMPL.new(kb, _AES_IMPL.MODE_CBC, ib).decrypt(cipher_bytes)
    elif _AES_MODE == 'pyaes':
        aes = _AES_IMPL.AESModeOfOperationCBC(kb, iv=ib)
        d = _AES_IMPL.Decrypter(aes)
        r = d.feed(cipher_bytes); r += d.feed(); return r
    return b''

def _strip_pkcs7(d):
    if d:
        p = d[-1]
        if 0 < p <= 16 and d[-p:] == bytes([p]) * p:
            return d[:-p]
    return d

def _parse_aes_container(raw_hex_or_b64):
    try:
        if not re.match(r'^[A-Fa-f0-9]+$', raw_hex_or_b64):
            raw = base64.b64decode(raw_hex_or_b64).decode('ascii', errors='ignore')
            if not raw.startswith('24'):
                return None
            hex_data = raw
        else:
            hex_data = raw_hex_or_b64
        hex_data = re.sub(r'\s+', '', hex_data)
        if len(hex_data) % 2:
            hex_data = hex_data[:-1]
        raw_str = bytes.fromhex(hex_data).decode('latin-1').lower()
        ks = raw_str.find('$#')
        if ks < 0: return None
        ke = raw_str.find('#$', ks + 2)
        if ke < 0: return None
        key = raw_str[ks+2:ke]
        iv = raw_str[-13:]
        hdr = hex_data.find('2324')
        if hdr < 0: return None
        cipher_hex = hex_data[hdr+4:-26]
        if len(cipher_hex) < 32: return None
        cipher = bytes.fromhex(cipher_hex)
        return key, iv, cipher
    except:
        return None

def decrypt_cbc(hex_data):
    params = _parse_aes_container(hex_data)
    if not params: return None
    key, iv, cipher = params
    decrypted = _strip_pkcs7(_aes_decrypt(cipher, key, iv))
    result = decrypted.decode('utf-8', errors='replace').strip()
    if result.startswith('{') or result.startswith('['):
        return result
    return None

def decode_png_encrypted(content):
    if not content or len(content) < 50: return None
    try:
        c = content.strip()
        r = len(c) % 4
        if r: c += '=' * (4 - r)
        raw = base64.b64decode(c).decode('ascii', errors='ignore')
        if not raw.startswith('24'): return None
        params = _parse_aes_container(raw)
        if not params: return None
        key, iv, cipher = params
        decrypted = _strip_pkcs7(_aes_decrypt(cipher, key, iv))
        result = decrypted.decode('utf-8', errors='replace')
        json.loads(result)
        return result
    except: return None

def decode_bmp(content):
    if len(content) < 100 or content[:2] != b'BM': return None
    try:
        off = struct.unpack('<I', content[10:14])[0]
        px = content[off:]
        for k in [0x9B, 0xAF, 0x5A, 0x66, 0x88, 0x77]:
            txt = bytes([b ^ k for b in px]).decode('utf-8', errors='replace')
            if '#genre' in txt: return txt
            s = txt.find('{')
            if s < 0: s = txt.find('[')
            if s >= 0:
                d, end = 0, 0
                for i, ch in enumerate(txt[s:]):
                    if ch in '{': d += 1
                    elif ch in '}':
                        d -= 1
                        if d == 0: end = i + 1; break
                if end > 0:
                    try: json.loads(txt[s:s+end]); return txt[s:s+end]
                    except: pass
    except: pass
    return None

def decode_image(content):
    if not content: return None
    if content[:4] == b'RIFF' and b'WEBP' in content[:12]:
        for b64 in re.findall(r'[A-Za-z0-9+/=]{200,}', content.decode('latin-1')):
            try:
                p = 4 - len(b64) % 4
                if p != 4: b64 += '=' * p
                d = base64.b64decode(b64)
                try: return json.dumps(json.loads(d))
                except: pass
            except: continue
    if content[:4] == b'\x89PNG':
        iend = content.rfind(b'IEND')
        if iend > 0:
            after = content[iend+8:]
            if len(after) > 50:
                for b64 in re.findall(rb'[A-Za-z0-9+/]{100,}=*', after):
                    try:
                        p = 4 - len(b64) % 4
                        if p != 4: b64 += b'=' * p
                        d = base64.b64decode(b64)
                        try: return json.dumps(json.loads(d))
                        except: pass
                    except: continue
            try:
                bs = after.find(b'MjQ')
                if bs >= 0:
                    bc = bytes([b for b in after[bs:] if b in b'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/='])
                    if bc:
                        r = decode_png_encrypted(bc.decode('ascii'))
                        if r: return r
            except: pass
    pos = content.rfind(b'\xff\xd9')
    if pos >= 0 and pos + 2 < len(content):
        ex = content[pos+2:]
        if ex.strip():
            try: return json.dumps(json.loads(ex))
            except: pass
            try:
                d = base64.b64decode(ex).decode('utf-8', errors='ignore')
                s = d.find('{')
                if s < 0: s = d.find('[')
                if s >= 0: return d[s:]
            except: pass
    try:
        txt = content.decode('utf-8', errors='ignore').strip()
        if txt:
            try: return json.dumps(json.loads(txt))
            except: pass
            for b64 in re.findall(r'[A-Za-z0-9+/=]{100,}', txt):
                try:
                    p = 4 - len(b64) % 4
                    if p != 4: b64 += '=' * p
                    d = base64.b64decode(b64).decode('utf-8', errors='ignore')
                    s = d.find('{')
                    if s < 0: s = d.find('[')
                    if s >= 0: json.loads(d[s:]); return d[s:]
                except: continue
    except: pass
    return None

def try_decrypt_content(content, url='', external_api_url=DEFAULT_EXTERNAL_API_URL, session=None):
    if not content: return None
    try: json.loads(content); return content
    except: pass
    if isinstance(content, str) and len(content) > 100:
        c = re.sub(r'\s+', '', content)
        if re.match(r'^[A-Fa-f0-9]+$', c) and len(c) > 100:
            r = decrypt_cbc(c)
            if r: return r
    if isinstance(content, str) and '**' in content:
        try:
            m = re.search(r'[A-Za-z0-9]{8}\*\*(.+)', content, re.DOTALL)
            if m:
                d = base64.b64decode(m.group(1).strip()).decode('utf-8', errors='replace')
                json.loads(d.lstrip('\ufeff').strip(), strict=False)
                return d
        except: pass
    if isinstance(content, str) and content[:2] == 'BM':
        r = decode_bmp(content.encode('latin-1'))
        if r: return r
    if isinstance(content, str):
        try:
            r = decode_image(content.encode('latin-1'))
            if r and (r.startswith('{') or r.startswith('[')): return r
        except: pass
    m = re.search(r'\{[\s\S]*\}', content)
    if m:
        try: return m.group()
        except: pass
    if external_api_url and session:
        try:
            if '?url=' in external_api_url:
                resp = session.get(external_api_url + url, timeout=(5, 10))
            else:
                resp = session.post(external_api_url,
                    json={"action": "fetch_content", "params": {"url": url}, "ts": int(time.time())},
                    timeout=(5, 10))
            if resp.status_code == 200:
                data = resp.json()
                if data.get('status') == 'success':
                    r = data.get('formattedContent') or data.get('data', '')
                    if r: return r
        except: pass
    return None

# ========================= LRU缓存 =========================
class LRUCache:
    def __init__(self, maxsize=2048, ttl=300):
        self._d = OrderedDict()
        self._ttl = ttl
        self._max = maxsize
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            e = self._d.get(key)
            if e and time.time() - e[1] < self._ttl:
                self._d.move_to_end(key)
                return e[0]
            if e: del self._d[key]
        return None

    def put(self, key, val):
        with self._lock:
            if key in self._d: del self._d[key]
            elif len(self._d) >= self._max: self._d.popitem(last=False)
            self._d[key] = (val, time.time())

    def clear(self):
        with self._lock: self._d.clear()

    def evict_expired(self):
        now = time.time()
        with self._lock:
            for k in [k for k, v in self._d.items() if now - v[1] >= self._ttl]:
                del self._d[k]

# ========================= 智能匹配器 =========================
class SmartMatcher:
    _REGEX_META = re.compile(r'[\\^$.|?*+(){}\[\]]')
    _cache = {}

    @classmethod
    def compile(cls, items):
        if isinstance(items, str):
            items = [v.strip() for v in items.split(',') if v.strip()]
        elif not isinstance(items, list):
            items = []
        result = []
        for item in items:
            s = str(item).strip()
            if not s: continue
            if s in cls._cache:
                result.append(cls._cache[s])
                continue
            if cls._REGEX_META.search(s):
                try: m = ('re', re.compile(s, re.IGNORECASE))
                except re.error: m = ('sub', s.lower())
            else:
                m = ('sub', s.lower())
            cls._cache[s] = m
            result.append(m)
        return result

    @staticmethod
    def match_any(ch, patterns, fields):
        for mode, pat in patterns:
            for f in fields:
                val = ch.get(f, '') if f != 'id' else ch.get('id', '')
                if mode == 'sub':
                    if pat in val.lower(): return True
                else:
                    if pat.search(val): return True
        return False

# ========================= 主类 =========================
class Spider(BaseSpider):
    MODULE_CACHE_TTL = 600
    QUICK_CACHE_TTL = 1800
    EXT_CACHE_TTL = 300

    def __init__(self):
        super().__init__()
        self.logger = Logger()

        self.session = None
        self._proxy_session = None
        self._proxy_ready = threading.Event()
        self._proxy_url = None

        self._quick_cache = LRUCache(maxsize=4096, ttl=self.QUICK_CACHE_TTL)
        self._quick_lock = threading.Lock()

        self._channels = []
        self._channels_lock = threading.Lock()

        self._module_m3u = {}
        self._module_spiders = {}
        self._module_lock = threading.Lock()

        self._ext_cache = LRUCache(maxsize=512, ttl=self.EXT_CACHE_TTL)
        self._module_file_cache = LRUCache(maxsize=128, ttl=self.MODULE_CACHE_TTL)

        # ---------- 新过滤参数 ----------
        self.group_include = []      # 分类包含（子串/正则）
        self.group_exclude = []      # 分类排除
        self.name_include = []       # 节目包含（检测 name 和 url）
        self.name_exclude = []       # 节目排除（检测 name 和 url）
        self.group_whitelist = []    # 分类白名单（精确匹配）
        self.group_blacklist = []    # 分类黑名单（精确匹配）

        # 其他配置
        self.dedup_count = 3
        self.refresh_interval = 0
        self.external_api_url = DEFAULT_EXTERNAL_API_URL
        self.download_playlist = False
        self.log_dir = DEFAULT_LOG_DIR
        self.proxy_timeout = 10
        self.proxy_test_timeout = 5
        self.placeholder_name = '↓↓↓↓↓↓'
        self._last_extend = None

        self._refresh_thread = None
        self._stop_refresh = False
        self._executors = []
        self._shutdown_flag = threading.Event()

    # ========================= 参数读取 =========================
    def _p(self, d, *keys, default=None):
        for key in keys:
            if key in d:
                return d[key]
        return default

    def _p_bool(self, d, *keys, default=False):
        v = self._p(d, *keys, default=default)
        return BOOL_MAP.get(v, bool(v)) if not isinstance(v, bool) else v

    def _resolve_proxy_mode(self, raw):
        if raw is None: return PROXY_OFF
        if isinstance(raw, bool):
            return PROXY_VIDEO if raw else PROXY_OFF
        if isinstance(raw, str):
            return PROXY_ALIASES.get(raw.lower().strip(), PROXY_OFF)
        if isinstance(raw, list):
            return PROXY_ALL if raw else PROXY_OFF
        return PROXY_OFF

    # ========================= 初始化 =========================
    def init(self, extend):
        try:
            ext = json.loads(extend) if extend else {}
        except:
            ext = {}
        self._last_extend = ext

        self.logger.set_enabled(self._p_bool(ext, '启用日志'))
        self.logger.log("=" * 40 + " 启动 v4（分层过滤） " + "=" * 40)

        t0 = time.time()
        self._parse_config(ext)
        self.logger.set_log_dir(self.log_dir)
        self._init_session()

        proxy_list = self._p(ext, '代理', default=[])
        if isinstance(proxy_list, str):
            proxy_list = [proxy_list] if proxy_list else []
        if proxy_list:
            threading.Thread(target=self._init_proxy_bg, args=(proxy_list,), daemon=True).start()
            self.logger.log(f"代理测试已启动后台任务({len(proxy_list)}个)")

        t1 = time.time()
        merged = self._fetch_and_merge_lives(ext)
        t2 = time.time()
        self.logger.log(f"合并完成: {len(merged)} 个源 ({t2-t1:.1f}s)")
        self._load_all_sources(merged)
        t3 = time.time()
        self.logger.log(f"加载完成: {len(self._channels)} 个直连频道, {len(self._module_m3u)} 个子模块 ({t3-t2:.1f}s)")
        self.logger.log(f"总启动耗时: {t3-t0:.1f}s")

        if self.refresh_interval > 0:
            self._start_refresh()
        self.logger.flush()

    def _parse_config(self, ext):
        self.group_include = SmartMatcher.compile(self._p(ext, '分类包含', 'group_include', default=[]))
        self.group_exclude = SmartMatcher.compile(self._p(ext, '分类排除', 'group_exclude', default=[]))
        self.name_include = SmartMatcher.compile(self._p(ext, '节目包含', 'name_include', default=[]))
        self.name_exclude = SmartMatcher.compile(self._p(ext, '节目排除', 'name_exclude', default=[]))
        def _normalize_list(lst):
            if isinstance(lst, str):
                lst = [lst]
            elif not isinstance(lst, list):
                return []
            return [str(v).strip().lower() for v in lst if v and str(v).strip()]
        self.group_whitelist = _normalize_list(self._p(ext, '分类白名单', 'group_whitelist', default=[]))
        self.group_blacklist = _normalize_list(self._p(ext, '分类黑名单', 'group_blacklist', default=[]))

        self.dedup_count = max(1, int(self._p(ext, '重复阈值', 'dedup_count', default=3)))
        self.refresh_interval = max(0, int(self._p(ext, '刷新间隔', 'refresh_interval', default=0)))
        self.external_api_url = self._p(ext, '外部解密API', 'external_api_url', default=DEFAULT_EXTERNAL_API_URL)
        self.download_playlist = self._p_bool(ext, '播放列表')
        self.log_dir = self._p(ext, '下载目录', 'log_dir', default=DEFAULT_LOG_DIR)
        if isinstance(self.log_dir, str) and self.log_dir:
            self.log_dir = self.log_dir.rstrip('/') + '/'
        else:
            self.log_dir = DEFAULT_LOG_DIR
        self.proxy_timeout = int(self._p(ext, '代理超时', 'proxy_timeout', default=10))
        self.proxy_test_timeout = int(self._p(ext, '代理测试超时', 'proxy_test_timeout', 
                                             default=max(3, self.proxy_timeout // 2)))
        self.placeholder_name = self._p(ext, '占位名称', 'placeholder', default='↓↓↓↓↓↓')
        log_level = self._p(ext, '日志级别', 'log_level', default='info')
        self.logger.set_level(log_level)

        self.logger.log("配置", {
            "分类包含": [p[1] if p[0]=='sub' else p[1].pattern for p in self.group_include],
            "分类排除": [p[1] if p[0]=='sub' else p[1].pattern for p in self.group_exclude],
            "节目包含": [p[1] if p[0]=='sub' else p[1].pattern for p in self.name_include],
            "节目排除": [p[1] if p[0]=='sub' else p[1].pattern for p in self.name_exclude],
            "分类白名单": self.group_whitelist,
            "分类黑名单": self.group_blacklist,
            "重复阈值": self.dedup_count,
            "刷新间隔": self.refresh_interval,
            "播放列表": self.download_playlist,
            "下载目录": self.log_dir,
            "代理超时": self.proxy_timeout,
            "代理测试超时": self.proxy_test_timeout,
            "占位名称": self.placeholder_name,
            "日志级别": log_level,
        })

    # ========================= 网络会话、代理等（不变） =========================
    def _init_session(self):
        self.session = requests.Session()
        retry = Retry(total=2, backoff_factor=0.3, status_forcelist=[429, 500, 502, 503, 504])
        adapter = HTTPAdapter(max_retries=retry, pool_connections=10, pool_maxsize=20)
        self.session.mount('http://', adapter)
        self.session.mount('https://', adapter)
        self.session.headers.update({'User-Agent': 'okhttp/4.12.0', 'Accept-Language': 'zh-CN,zh;q=0.9'})

    def _init_proxy_bg(self, proxy_list):
        cached = self._load_proxy_cache()
        if cached:
            self.logger.log(f"测试缓存代理: {cached}")
            if self._test_single_proxy(cached):
                self._apply_proxy(cached)
                self.logger.log(f"缓存代理可用: {cached}")
                self._proxy_ready.set()
                return
            self.logger.log("缓存代理已失效")
        if not proxy_list:
            self.logger.log("无代理列表且缓存失效，降级为直连")
            self._proxy_ready.set()
            return
        self.logger.log(f"测试代理列表({len(proxy_list)}个)...")
        found = threading.Event()
        chosen = [None]
        def test_one(p):
            if found.is_set(): return
            if self._test_single_proxy(p):
                if not found.is_set():
                    chosen[0] = p
                    found.set()
        with ThreadPoolExecutor(max_workers=len(proxy_list)) as ex:
            futures = [ex.submit(test_one, p) for p in proxy_list]
            found.wait(timeout=self.proxy_timeout)
            for f in futures:
                f.cancel()
        if chosen[0]:
            self._apply_proxy(chosen[0])
            self._save_proxy_cache(chosen[0])
            self.logger.log(f"代理就绪: {chosen[0]}")
        else:
            self.logger.log("所有代理不可用，需要代理的源将降级为直连")
        self._proxy_ready.set()

    def _test_single_proxy(self, proxy_url):
        try:
            timeout = self.proxy_test_timeout
            r = requests.get('https://www.google.com',
                proxies={'http': proxy_url, 'https': proxy_url}, 
                timeout=(timeout, timeout))
            return r.status_code < 400
        except:
            return False

    def _apply_proxy(self, proxy_url):
        self._proxy_url = proxy_url
        self._proxy_session = requests.Session()
        retry = Retry(total=2, backoff_factor=0.3)
        adapter = HTTPAdapter(max_retries=retry, pool_connections=10, pool_maxsize=20)
        self._proxy_session.mount('http://', adapter)
        self._proxy_session.mount('https://', adapter)
        self._proxy_session.headers.update({'User-Agent': 'okhttp/4.12.0'})
        self._proxy_session.proxies = {'http': proxy_url, 'https': proxy_url}

    def _save_proxy_cache(self, proxy_url):
        try:
            path = os.path.join(CACHE_DIR, 'proxy_cache.json')
            with open(path, 'w') as f:
                json.dump({'proxy': proxy_url, 'time': time.time()}, f)
        except: pass

    def _load_proxy_cache(self):
        try:
            path = os.path.join(CACHE_DIR, 'proxy_cache.json')
            if os.path.exists(path):
                with open(path) as f:
                    data = json.load(f)
                if time.time() - data.get('time', 0) < 86400:
                    return data.get('proxy')
        except: pass
        return None

    def _get_playback_session(self, proxy_mode):
        if proxy_mode in (PROXY_VIDEO, PROXY_ALL):
            if self._proxy_ready.is_set() and self._proxy_session:
                return self._proxy_session
            if self._proxy_ready.wait(timeout=5) and self._proxy_session:
                return self._proxy_session
            return self.session
        return self.session

    # ========================= 获取远程源（不变） =========================
    def _fetch_and_merge_lives(self, ext):
        all_lives = []
        raw_lives = self._p(ext, '直播', 'lives', default=[])
        if isinstance(raw_lives, list):
            all_lives.extend(raw_lives)
        urls = self._p(ext, '接口_单仓', 'lives_urls', default=[])
        if isinstance(urls, str):
            urls = [urls] if urls else []
        elif not isinstance(urls, list):
            urls = []
        simple_urls = self._p(ext, '接口_直播', 'lives_url', default=[])
        if isinstance(simple_urls, str):
            simple_urls = [simple_urls] if simple_urls else []
        elif not isinstance(simple_urls, list):
            simple_urls = []
        for u in simple_urls:
            if isinstance(u, str) and u.strip():
                u = u.strip()
                if u.endswith('.py'):
                    all_lives.append({'name': f'接口_{len(all_lives)+1}', 'api': u})
                else:
                    all_lives.append({'name': f'接口_{len(all_lives)+1}', 'url': u})
        if urls:
            self.logger.log(f"获取远程配置: {len(urls)} 个URL")
            with ThreadPoolExecutor(max_workers=min(8, len(urls))) as ex:
                self._executors.append(ex)
                try:
                    futs = {ex.submit(self._fetch_one_remote, u): u for u in urls}
                    for fut in as_completed(futs, timeout=30):
                        if self._shutdown_flag.is_set():
                            for f in futs: f.cancel()
                            break
                        try:
                            data = fut.result()
                            if data:
                                data = self._resolve_paths(data, futs[fut])
                                if isinstance(data, list):
                                    all_lives.extend(data)
                                elif isinstance(data, dict):
                                    lv = self._p(data, '直播', 'lives')
                                    if isinstance(lv, list):
                                        all_lives.extend(lv)
                        except Exception as e:
                            self.logger.log(f"远程源异常: {e}")
                finally:
                    if ex in self._executors:
                        self._executors.remove(ex)
        return self._dedup_lives(all_lives)

    def _fetch_one_remote(self, url):
        try:
            resp = self.session.get(url, timeout=(5, 10), verify=False)
            if resp.status_code != 200: return None
            text = resp.text
            try: return json.loads(text)
            except: pass
            dec = try_decrypt_content(text, url, self.external_api_url, self.session)
            if dec:
                try: return json.loads(dec)
                except:
                    m = re.search(r'\{[\s\S]*\}', dec)
                    if m:
                        try: return json.loads(m.group())
                        except: pass
                    m2 = re.search(r'"(?:直播|lives)"\s*:\s*(\[[\s\S]*?\])', dec)
                    if m2:
                        try: return {"直播": json.loads(m2.group(1))}
                        except: pass
        except: pass
        return None

    def _dedup_lives(self, lives):
        seen = set()
        out = []
        for item in lives:
            if isinstance(item, str):
                u = item.strip()
                if u.endswith('.py'):
                    item = {'name': f'接口_{len(out)+1}', 'api': u}
                else:
                    item = {'name': f'接口_{len(out)+1}', 'url': u}
            key = item.get('url') or item.get('api') or json.dumps(item, sort_keys=True)
            if key not in seen:
                seen.add(key)
                out.append(item)
        return out

    def _resolve_paths(self, obj, base):
        if isinstance(obj, dict):
            return {k: self._resolve_paths(v, base) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self._resolve_paths(v, base) for v in obj]
        if isinstance(obj, str) and not obj.startswith(('http://', 'https://', 'data:', '#')):
            if '/' in obj or '.' in obj or obj.startswith(('?', '&')):
                return urljoin(base, obj)
        return obj

    # ========================= 加载源（不变） =========================
    def _load_all_sources(self, lives):
        with self._channels_lock:
            self._channels.clear()
        with self._module_lock:
            self._module_m3u.clear()
            self._module_spiders.clear()
        normal = []
        proxy_all = []
        for i, item in enumerate(lives):
            raw = self._p(item, '代理', 'proxy')
            ext = item.get('ext', {})
            if raw is None and ext:
                raw = self._p(ext, '代理', 'proxy')
            mode = self._resolve_proxy_mode(raw)
            if mode == PROXY_ALL:
                proxy_all.append((item, i))
            else:
                normal.append((item, i))
        ordered = normal + proxy_all
        if proxy_all:
            self.logger.log(f"源排序: {len(normal)} 个优先加载, {len(proxy_all)} 个全局代理排后")
        with ThreadPoolExecutor(max_workers=min(8, max(1, len(ordered)))) as ex:
            self._executors.append(ex)
            try:
                futs = {ex.submit(self._load_one_source, item, i): (item, i) for item, i in ordered}
                for fut in as_completed(futs, timeout=60):
                    if self._shutdown_flag.is_set():
                        for f in futs: f.cancel()
                        break
                    try: fut.result()
                    except Exception as e: self.logger.log(f"源加载异常: {e}")
            finally:
                if ex in self._executors:
                    self._executors.remove(ex)

    def _load_one_source(self, item, idx):
        base = item.get('api') or item.get('url') or ''
        if base:
            item = self._resolve_paths(item, base)
        name = item.get('name', f'源{idx+1}')
        api = item.get('api')
        url = item.get('url')
        raw_proxy = self._p(item, '代理', 'proxy')
        ext = item.get('ext', {})
        if raw_proxy is None and ext:
            raw_proxy = self._p(ext, '代理', 'proxy')
        proxy_mode = self._resolve_proxy_mode(raw_proxy)
        if proxy_mode in (PROXY_VIDEO, PROXY_ALL):
            self._proxy_ready.wait(timeout=15)
            if not self._proxy_session:
                self.logger.log(f"【{name}】跳过：代理不可用({proxy_mode})")
                return
        if api:
            self._load_py_source(api, name, item, proxy_mode)
        elif url:
            self._load_direct_source(url, name, item, proxy_mode)
        else:
            self.logger.log(f"【{name}】跳过：无api/url")

    def _load_py_source(self, api, name, item, proxy_mode):
        try:
            source_ext = dict(item.get('ext', {}))
            if proxy_mode == PROXY_ALL:
                source_ext['proxy'] = [self._proxy_url] if self._proxy_url else []
            elif proxy_mode == PROXY_VIDEO:
                source_ext['proxy'] = [self._proxy_url] if self._proxy_url else []
                source_ext['_proxy_hint'] = True
            else:
                source_ext['proxy'] = []
            skip = {'直播', 'lives', '接口_单仓', 'lives_urls', '接口_直播', 'lives_url',
                    '外部解密API', 'external_api_url', '启用日志', '分类包含', 'group_include',
                    '分类排除', 'group_exclude', '节目包含', 'name_include', '节目排除', 'name_exclude',
                    '分类白名单', 'group_whitelist', '分类黑名单', 'group_blacklist',
                    '重复阈值', '刷新间隔', '代理', '播放列表', '下载目录',
                    '代理超时', '代理测试超时', '占位名称', '日志级别'}
            merged_ext = {k: v for k, v in self._last_extend.items() if k not in skip}
            merged_ext.update(source_ext)
            module = self._import_py_module(api)
            if not module or not hasattr(module, 'Spider'):
                self.logger.log(f"【{name}】模块加载失败")
                return
            spider = module.Spider()
            spider.init(json.dumps(merged_ext, ensure_ascii=False))
            content = spider.liveContent('')
            if not content:
                self.logger.log(f"【{name}】liveContent为空")
                return
            with self._module_lock:
                self._module_m3u[name] = content
                self._module_spiders[name] = spider
            self.logger.log(f"【{name}】加载成功({len(content)}字符)")
        except Exception as e:
            self.logger.log(f"【{name}】异常: {e}")

    def _import_py_module(self, api):
        if api.startswith(('http://', 'https://')):
            ck = hashlib.md5(api.encode()).hexdigest() + '.py'
            cf = os.path.join(CACHE_DIR, ck)
            cached = self._module_file_cache.get(ck)
            if cached and os.path.exists(cached):
                fp = cached
            elif os.path.exists(cf) and time.time() - os.path.getmtime(cf) < self.MODULE_CACHE_TTL:
                fp = cf
                self._module_file_cache.put(ck, cf)
            else:
                fp = self._download_file(api, cf)
                if fp: self._module_file_cache.put(ck, cf)
            if not fp: return None
        else:
            if not os.path.isfile(api): return None
            fp = api
        mn = f"py_mod_{hash(fp)}"
        if mn in sys.modules: del sys.modules[mn]
        spec = importlib.util.spec_from_file_location(mn, fp)
        if not spec: return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        sys.modules[mn] = mod
        return mod

    def _download_file(self, url, dest, retries=3):
        meta_file = dest + '.meta'
        headers = {}
        try:
            if os.path.exists(meta_file):
                with open(meta_file) as f:
                    meta = json.load(f)
                if meta.get('etag'):
                    headers['If-None-Match'] = meta['etag']
                if meta.get('last_modified'):
                    headers['If-Modified-Since'] = meta['last_modified']
        except: pass
        for i in range(retries):
            try:
                resp = self.session.get(url, timeout=(5, 15), headers=headers)
                if resp.status_code == 304 and os.path.exists(dest):
                    self._update_meta(meta_file, resp)
                    return dest
                if resp.status_code == 200 and 'class Spider' in resp.text:
                    with open(dest, 'w', encoding='utf-8') as f:
                        f.write(resp.text)
                    self._update_meta(meta_file, resp)
                    return dest
            except: pass
            if i < retries - 1: time.sleep(0.5)
        return None

    def _update_meta(self, meta_file, resp):
        try:
            meta = {}
            if resp.headers.get('ETag'):
                meta['etag'] = resp.headers['ETag']
            if resp.headers.get('Last-Modified'):
                meta['last_modified'] = resp.headers['Last-Modified']
            meta['time'] = time.time()
            with open(meta_file, 'w') as f:
                json.dump(meta, f)
        except: pass

    def _load_direct_source(self, url, name, item, proxy_mode):
        headers = {}
        if isinstance(item.get('header'), dict):
            headers.update(item['header'])
        if 'ua' in item: headers['User-Agent'] = item['ua']
        if 'Referer' in item: headers['Referer'] = item['Referer']
        use_proxy = (proxy_mode == PROXY_ALL)
        cache_key = hashlib.md5(f"{url}{json.dumps(headers, sort_keys=True)}".encode()).hexdigest()
        content = self._ext_cache.get(cache_key)
        if content is None:
            try:
                sess = self._proxy_session if use_proxy and self._proxy_ready.is_set() and self._proxy_session else self.session
                resp = sess.get(url, headers=headers, timeout=(5, 15), verify=False)
                if resp and resp.status_code == 200:
                    resp.encoding = 'utf-8'
                    content = resp.text
                    self._ext_cache.put(cache_key, content)
                else:
                    return
            except:
                return
        channels = self._parse_content(content, name, headers, proxy_mode)
        with self._channels_lock:
            for ch in channels:
                self._channels.append({
                    'name': ch['name'],
                    'group': ch['group'],
                    'url': ch['url'],
                    'headers': ch.get('headers', headers),
                    'proxy_mode': proxy_mode,
                    'source': name,
                    'id': 'ch_' + hashlib.md5((name + ch['name'] + ch['url']).encode()).hexdigest()[:12]
                })
        self.logger.log(f"【{name}】{len(channels)} 个频道")

    def _parse_content(self, content, src, headers, proxy_mode):
        if '#EXTM3U' in content:
            return self._parse_m3u(content, headers, proxy_mode)
        return self._parse_txt(content, headers, proxy_mode)

    def _parse_m3u(self, content, headers, proxy_mode):
        lines = content.splitlines()
        channels = []
        group = '默认分类'
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            if line.startswith('#EXTINF:'):
                gm = re.search(r'group-title="([^"]+)"', line)
                if gm: group = gm.group(1)
                nm = re.search(r',([^,]+)$', line)
                name = nm.group(1).strip() if nm else f"频道_{len(channels)}"
                i += 1
                while i < len(lines) and not lines[i].strip(): i += 1
                if i < len(lines):
                    url = lines[i].strip()
                    if url and not url.startswith('#'):
                        channels.append({'name': name, 'group': group, 'url': url, 'headers': headers})
                i += 1
            else:
                if ',' in line and not line.startswith('#'):
                    parts = line.split(',', 1)
                    if parts[0].strip() and parts[1].strip() and not parts[1].strip().startswith('#'):
                        channels.append({'name': parts[0].strip(), 'group': group, 'url': parts[1].strip(), 'headers': headers})
                i += 1
        return channels

    def _parse_txt(self, content, headers, proxy_mode):
        channels = []
        group = '默认分类'
        for line in content.splitlines():
            line = line.strip()
            if not line or line.startswith('#'): continue
            if '#genre#' in line:
                grp = line.split(',')[0].strip().lstrip('#').strip()
                if grp: group = grp
                continue
            if ',' in line:
                parts = line.split(',', 1)
                if parts[0].strip() and parts[1].strip() and not parts[1].strip().startswith('#'):
                    channels.append({'name': parts[0].strip(), 'group': group, 'url': parts[1].strip(), 'headers': headers})
        return channels

    # ========================= 核心过滤方法（已增强） =========================
    def _filter_items(self, items):
        """
        仅对频道列表进行节目级过滤（节目包含/排除）
        同时检测 name 和 url 字段，任一匹配排除则丢弃，包含则必须至少一个字段匹配
        """
        result = []
        for ch in items:
            # 构建用于匹配的临时字典，包含 name 和 url
            ch_match = {'name': ch.get('name', ''), 'url': ch.get('url', '')}
            # 节目排除（or 关系）：name 或 url 任一匹配排除则跳过
            if self.name_exclude and SmartMatcher.match_any(ch_match, self.name_exclude, ['name', 'url']):
                continue
            # 节目包含（or 关系）：name 或 url 任一匹配包含则保留
            if self.name_include and not SmartMatcher.match_any(ch_match, self.name_include, ['name', 'url']):
                continue
            result.append(ch)
        return result

    # ========================= 生成播放列表（分组过滤） =========================
    def liveContent(self, url):
        self._quick_cache.evict_expired()
        self._ext_cache.evict_expired()
        self._module_file_cache.evict_expired()

        placeholder_url = "http://127.0.0.1:9978/proxy?do=py&fun=placeholder"

        source_groups = {}
        with self._channels_lock:
            for ch in self._channels:
                source_groups.setdefault(ch['source'], []).append(ch)

        all_source_data = []
        global_group_count = {}

        for src, ch_list in source_groups.items():
            groups = {}
            for ch in ch_list:
                groups.setdefault(ch['group'], []).append(ch)

            filtered_groups = {}
            for gname, items in groups.items():
                gname_lower = gname.strip().lower()

                # ---------- 1. 分类黑名单（精确匹配） ----------
                if any(bl == gname_lower for bl in self.group_blacklist):
                    self.logger.debug(f"分类黑名单命中，丢弃分组: {gname}")
                    continue

                # ---------- 2. 分类白名单（精确匹配） ----------
                if any(wl == gname_lower for wl in self.group_whitelist):
                    self.logger.debug(f"分类白名单命中，保留整个分组: {gname}")
                    filtered_groups[gname] = items
                    continue

                # ---------- 3. 分类排除（子串/正则） ----------
                if self.group_exclude and SmartMatcher.match_any({'group': gname}, self.group_exclude, ['group']):
                    self.logger.debug(f"分类排除命中，丢弃分组: {gname}")
                    continue

                # ---------- 4. 分类包含（子串/正则） ----------
                if self.group_include and not SmartMatcher.match_any({'group': gname}, self.group_include, ['group']):
                    self.logger.debug(f"分类包含未命中，丢弃分组: {gname}")
                    continue

                # ---------- 5. 节目级过滤 ----------
                filtered_items = self._filter_items(items)
                if filtered_items:
                    filtered_groups[gname] = filtered_items

            groups = filtered_groups
            # 去重（重复URL阈值）
            groups, _ = self._dedup_groups(groups)
            if not groups:
                continue
            all_source_data.append((src, groups))
            for gname in groups:
                global_group_count[gname] = global_group_count.get(gname, 0) + 1

        duplicate_names = {g for g, c in global_group_count.items() if c > 1}

        lines = ['#EXTM3U']
        group_seq = {}

        for src, groups in all_source_data:
            lines.append(f'\n=={src}==,#genre#')
            lines.append(f'#EXTINF:-1 group-title="=={src}==",{self.placeholder_name}')
            lines.append(placeholder_url)

            for gname, items in groups.items():
                if gname in duplicate_names:
                    group_seq[gname] = group_seq.get(gname, 0) + 1
                    display_name = f"{gname}[{group_seq[gname]}]"
                else:
                    display_name = gname

                lines.append(f'{display_name},#genre#')
                for ch in items:
                    name = ch['name'].replace('"', '\\"').replace(',', '\\,')
                    pm = ch.get('proxy_mode', PROXY_OFF)
                    if pm == PROXY_OFF:
                        proxy_url = ch['url']
                    else:
                        qid = self._get_quick_id(ch)
                        proxy_url = f"http://127.0.0.1:9978/proxy?do=py&fun=quick&id={qid}"
                    lines.append(f'#EXTINF:-1 tvg-id="{ch["id"]}" tvg-name="{name}" group-title="{display_name}",{name}')
                    lines.append(proxy_url)

        with self._module_lock:
            for src, m3u in self._module_m3u.items():
                lines.append(f'\n=={src}==,#genre#')
                lines.append(f'#EXTINF:-1 group-title="=={src}==",{self.placeholder_name}')
                lines.append(placeholder_url)
                for line in m3u.splitlines():
                    s = line.strip()
                    if not s: continue
                    if s.startswith('#'):
                        if not s.startswith('#EXTM3U'): lines.append(s)
                    else:
                        lines.append(self._add_src(s, src))

        self.logger.flush()
        result = '\n'.join(lines)

        if self.download_playlist:
            threading.Thread(target=self._dump_playlist, args=(result,), daemon=True).start()

        return result

    def _dump_playlist(self, content):
        try:
            os.makedirs(self.log_dir, exist_ok=True)
            path = os.path.join(self.log_dir, f'playlist_{time.strftime("%Y%m%d_%H%M%S")}.m3u')
            with open(path, 'w', encoding='utf-8') as f:
                f.write(content)
            self.logger.log(f"播放列表已保存: {path}")
        except Exception as e:
            self.logger.log(f"保存播放列表失败: {e}")

    def _get_quick_id(self, ch):
        sig = hashlib.md5((ch['url'] + json.dumps(ch['headers'], sort_keys=True) + ch.get('proxy_mode', '')).encode()).hexdigest()[:16]
        if not self._quick_cache.get(sig):
            self._quick_cache.put(sig, {
                'url': ch['url'],
                'headers': ch['headers'],
                'proxy_mode': ch.get('proxy_mode', PROXY_OFF)
            })
        return sig

    def _dedup_groups(self, groups):
        seen = set()
        result = {}
        for gname, items in groups.items():
            dup = sum(1 for ch in items if ch['url'] in seen)
            if dup >= self.dedup_count: continue
            result[gname] = items
            for ch in items: seen.add(ch['url'])
        return result, 0

    def _add_src(self, url, src):
        p = urlparse(url)
        q = parse_qs(p.query)
        q['__src'] = [src]
        return urlunparse((p.scheme, p.netloc, p.path, p.params, urlencode(q, doseq=True), p.fragment))

    # ========================= 刷新 =========================
    def _start_refresh(self):
        self._stop_refresh = False
        self._refresh_thread = threading.Thread(target=self._refresh_loop, daemon=True)
        self._refresh_thread.start()

    def _refresh_loop(self):
        while not self._stop_refresh:
            time.sleep(self.refresh_interval)
            if self._stop_refresh: break
            try:
                t0 = time.time()
                merged = self._fetch_and_merge_lives(self._last_extend)
                self._load_all_sources(merged)
                self.logger.log(f"刷新完成: {len(self._channels)} 频道 ({time.time()-t0:.1f}s)")
                self._quick_cache.evict_expired()
                self._ext_cache.evict_expired()
                self._module_file_cache.evict_expired()
            except Exception as e:
                self.logger.log(f"刷新异常: {e}")

    # ========================= 本地代理（不变） =========================
    def localProxy(self, params):
        src = params.get('__src')
        if src and src in self._module_spiders:
            try:
                clean = {k: v for k, v in params.items() if k != '__src'}
                result = self._module_spiders[src].localProxy(clean)
                if result and isinstance(result, list) and len(result) >= 2 and result[0] != 500:
                    return result
            except: pass
        fun = params.get('fun')
        if fun == 'quick': return self._handle_quick(params)
        elif fun == 'external': return self._handle_external(params)
        elif fun == 'placeholder': return self._err("占位频道")
        for sp in self._module_spiders.values():
            try:
                result = sp.localProxy(params)
                if result and isinstance(result, list) and len(result) >= 2 and result[0] != 500:
                    return result
            except: continue
        return self._err("无法处理")

    def _handle_quick(self, params):
        qid = params.get('id')
        if not qid: return self._err("缺少id")
        ch = self._quick_cache.get(qid)
        if not ch: return self._err("缓存过期")
        proxy_mode = ch.get('proxy_mode', PROXY_OFF)
        sess = self._get_playback_session(proxy_mode)
        if 'ts' in params:
            return self._proxy_ts(self._b64d(params['ts']), ch['headers'], sess)
        return self._request_with_retry(sess, ch['url'], ch['headers'], qid, is_quick=True)

    def _request_with_retry(self, sess, url, headers, ch_id, is_quick=False):
        for attempt in range(2):
            try:
                resp = sess.get(url, headers=headers, timeout=(5, 15), verify=False)
                if resp and resp.status_code == 200:
                    ct = resp.headers.get('Content-Type', '')
                    if 'mpegurl' in ct or '#EXTM3U' in resp.text[:1000]:
                        return [200, "application/vnd.apple.mpegurl", self._rewrite_m3u8(resp.text, ch_id, url, is_quick, sess)]
                    return [200, ct or 'application/octet-stream', resp.content,
                            {'Content-Type': ct, 'Content-Length': str(len(resp.content)), 'Cache-Control': 'no-cache'}]
                if attempt == 0:
                    continue
                return self._err(f"请求失败")
            except:
                if attempt == 0:
                    continue
                return self._err("请求异常")
        return self._err("请求失败")

    def _handle_external(self, params):
        ch_id = params.get('id')
        if not ch_id: return self._err("缺少ID")
        ch = None
        with self._channels_lock:
            for c in self._channels:
                if c['id'] == ch_id: ch = c; break
        if not ch: return self._err("无效ID")
        proxy_mode = ch.get('proxy_mode', PROXY_OFF)
        sess = self._get_playback_session(proxy_mode)
        if 'ts' in params:
            return self._proxy_ts(self._b64d(params['ts']), ch['headers'], sess)
        return self._request_with_retry(sess, ch['url'], ch['headers'], ch_id, is_quick=False)

    def _proxy_ts(self, url, headers, sess):
        for attempt in range(2):
            try:
                resp = sess.get(url, headers=headers, timeout=(5, 15), verify=False)
                if resp and resp.status_code == 200:
                    return [200, "video/MP2T", resp.content,
                            {'Content-Type': 'video/MP2T', 'Content-Length': str(len(resp.content)), 'Cache-Control': 'no-cache'}]
                if attempt == 0: continue
                return self._err("TS失败")
            except:
                if attempt == 0: continue
                return self._err("TS异常")
        return self._err("TS失败")

    def _rewrite_m3u8(self, text, ch_id, base_url, is_quick, sess):
        fun = 'quick' if is_quick else 'external'
        lines = []
        for line in text.splitlines():
            if line.startswith('#'):
                lines.append(line)
            else:
                ts = urljoin(base_url, line.strip())
                lines.append(f"http://127.0.0.1:9978/proxy?do=py&fun={fun}&ts={self._b64e(ts)}&id={ch_id}")
        return '\n'.join(lines) + '\n'

    def _b64e(self, s):
        return base64.urlsafe_b64encode(s.encode()).decode().rstrip('=')

    def _b64d(self, s):
        p = 4 - len(s) % 4
        if p != 4: s += '=' * p
        return base64.urlsafe_b64decode(s).decode()

    def _err(self, msg):
        return [500, "application/vnd.apple.mpegurl", f"#EXTM3U\n#EXT-X-ENDLIST\n# {msg}"]

    def getName(self):
        return "全能聚合v4（分层过滤）"

    def destroy(self):
        self._stop_refresh = True
        self._shutdown_flag.set()
        for ex in self._executors:
            try:
                ex.shutdown(wait=False, cancel_futures=True)
            except AttributeError:
                ex.shutdown(wait=False)
        self._executors.clear()
        if self._refresh_thread:
            self._refresh_thread.join(timeout=2)
        for sp in self._module_spiders.values():
            try: sp.destroy()
            except: pass
        if self.session: self.session.close()
        if self._proxy_session: self._proxy_session.close()
        self._quick_cache.clear()
        self._ext_cache.clear()
        self._module_file_cache.clear()
        self.logger.flush()