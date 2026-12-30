# -*- coding: utf-8 -*-
"""
XXCosplay 图集 - 影视壳 py 规则
兼容：蜂蜜 / 鱼壳 / 默影视 / OK / PeekPro / 海阔视界 (FongMi / TVBox py 规则)

站点：https://xxcosplay.com/

  封面直链（站点媒体域无防盗链）；播放走 pics，提供 直连 / 带头 / 代理 三线路；
  带视频的相册额外给一条 HLS 线路（playlist.m3u8 直链，无需 token / Referer）。
分隔符：pics 内用 &&（兼容 && 与 $$$ 两种壳）
"""
import re
import json
import time
import html as _html
import requests
from urllib.parse import quote, unquote

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        pass

try:
    from urllib3 import disable_warnings
    disable_warnings()
except Exception:
    pass


class Spider(_BaseSpider):
    host = "https://xxcosplay.com"
    ref = "https://xxcosplay.com/"
    lang = "/zh-CN"          # 中文页；要英文就改成 ""

    headers = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
        "Referer": "https://xxcosplay.com/",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Connection": "close",
    }

    img_headers = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
        "Referer": "https://xxcosplay.com/",
        "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
    }

    _cache = {}
    _CACHE_TTL = 900
    _meta_cache = {}
    _META_TTL = 900
    _tag_cache = (0, [])
    _PAGE_SIZE = 24
    _pic_mode = None

    # 标签中文名（按 slug），其余用站点原名
    TAG_CN = {
        "gravure": "写真",
        "cosplay": "Cosplay",
        "stockings": "丝袜",
        "lingerie": "内衣",
        "lace": "蕾丝",
        "high-heels": "高跟鞋",
        "school-uniform": "制服",
        "swimsuit": "泳装",
        "bunny-girl": "兔女郎",
        "latex": "乳胶",
        "catgirl": "猫娘",
        "maid": "女仆",
        "azur-lane": "碧蓝航线",
        "feet": "足控",
        "cheongsam": "旗袍",
        "nurse": "护士",
        "kimono": "和服",
        "yukata": "浴衣",
        "wedding-dress": "婚纱",
        "ol": "OL",
        "jk": "JK",
        "nude": "全裸",
        "topless": "露上",
        "bikini": "比基尼",
        "see-through": "透视",
        "bondage": "束缚",
        "wet": "湿身",
    }

    FALLBACK_TAGS = [
        ("gravure", "写真"), ("cosplay", "Cosplay"), ("stockings", "丝袜"),
        ("lingerie", "内衣"), ("lace", "蕾丝"), ("high-heels", "高跟鞋"),
        ("school-uniform", "制服"), ("swimsuit", "泳装"), ("bunny-girl", "兔女郎"),
        ("latex", "乳胶"), ("catgirl", "猫娘"), ("maid", "女仆"),
    ]

    def getName(self):
        return "XXCosplay"

    def init(self, extend=""):
        self._pic_mode = None
        try:
            if isinstance(extend, str) and extend.strip().startswith("{"):
                e = json.loads(extend)
                h = str(e.get("host", "")).strip()
                if h.startswith("http"):
                    self.host = h.rstrip("/")
                    self.ref = self.host + "/"
                l = e.get("lang", None)
                if isinstance(l, str):
                    l = l.strip()
                    self.lang = ("/" + l) if l and not l.startswith("/") else l
                m = str(e.get("pic", "")).lower().strip()
                if m in ("proxy", "ref", "referer", "direct"):
                    self._pic_mode = "proxy" if m == "proxy" else "direct"
        except Exception:
            pass

    def destroy(self):
        pass

    # ──────────────────── 基础工具 ────────────────────

    def _u(self, path):
        if not path:
            return ""
        return path if path.startswith("http") else self.host.rstrip("/") + path

    def _abs(self, url):
        if not url:
            return ""
        u = _html.unescape(str(url)).strip()
        if u.startswith("//"):
            return "https:" + u
        if u.startswith("/"):
            return self.host.rstrip("/") + u
        return u

    def _get(self, url, timeout=15):
        last = None
        for i in range(2):
            try:
                r = requests.get(url, headers=self.headers, verify=False, timeout=timeout)
                if r.status_code == 200:
                    r.encoding = "utf-8"
                    return r.text
                last = r.status_code
                print("[http]", r.status_code, url[:90])
                if r.status_code in (403, 429):
                    time.sleep(1.2)
                    continue
                if r.status_code >= 500:
                    time.sleep(0.8)
                    continue
                return ""
            except Exception as e:
                last = e
                print("[fetch]", url[:90], e)
                time.sleep(0.5)
        print("[fetch-fail]", last, url[:90])
        return ""

    def _txt(self, s):
        if not s:
            return ""
        s = re.sub(r"<[^>]+>", "", s)
        s = _html.unescape(s)
        return re.sub(r"\s+", " ", s).strip()

    def _detect_pic_mode(self):
        if self._pic_mode in ("proxy", "direct"):
            return self._pic_mode
        mode = "direct"
        try:
            fn = getattr(self, "getProxyUrl", None)
            if callable(fn):
                for args in ((True,), ()):
                    try:
                        u = fn(*args)
                        if u and ("proxy" in str(u).lower() or "9978" in str(u) or str(u).startswith("http")):
                            mode = "proxy"
                            break
                    except Exception:
                        continue
        except Exception:
            pass
        self._pic_mode = mode
        print("[pic_mode]", mode)
        return mode

    def _pic_for_list(self, pic):
        pic = self._abs(pic)
        if not pic:
            return ""
        if self._detect_pic_mode() == "proxy":
            return "proxy://do=py&url=" + quote(pic, safe="")
        return pic

    def _is_valid_img(self, url):
        if not url or not str(url).startswith("http"):
            return False
        low = url.lower().split("?")[0]
        if not re.search(r"\.(webp|jpe?g|png|avif)$", low):
            # 图片域没扩展名时也放行
            if "media." not in low:
                return False
        skip = (
            "/assets/", "favicon", "logo", "icon", "avatar", "placeholder",
            "sprite", "poster.", ".svg", "1x1", "pixel", "loading", "spinner",
        )
        return not any(x in low for x in skip)

    def _slug(self, raw):
        s = unquote(str(raw or "")).strip()
        s = s.split("?")[0].split("#")[0].rstrip("/")
        m = re.search(r"/albums/([^/]+)$", s)
        if m:
            return m.group(1)
        if "$" in s:
            s = s.split("$")[-1]
        return s.split("/")[-1].strip()

    # ──────────────────── 首页分类 ────────────────────

    def _hot_tags(self):
        ts, tags = self._tag_cache
        if tags and time.time() - ts < 3600:
            return tags
        html = self._get(self.host + self.lang + "/tags", timeout=15)
        tags = []
        if html:
            for m in re.finditer(
                r'href="[^"]*/tags/([^"/?]+)"[^>]*>\s*'
                r'<p[^>]*class="[^"]*font-medium[^"]*"[^>]*>([^<]+)</p>\s*'
                r'<p[^>]*class="[^"]*text-sm[^"]*"[^>]*>([^<]+)</p>',
                html,
            ):
                slug, name, cnt = m.group(1), self._txt(m.group(2)), self._txt(m.group(3))
                if slug and name:
                    tags.append((slug, name, cnt))
        if not tags:
            tags = [(s, n, "") for s, n in self.FALLBACK_TAGS]
        self._tag_cache = (time.time(), tags)
        return tags

    def homeContent(self, filter=None):
        cats = [{"type_name": "最新图集", "type_id": "home"}]
        try:
            for slug, name, cnt in self._hot_tags()[:20]:
                cn = self.TAG_CN.get(slug.lower(), name)
                cats.append({"type_name": cn, "type_id": "tag:" + slug})
        except Exception as e:
            print("[home] tags error", e)
            for slug, name in self.FALLBACK_TAGS:
                cats.append({"type_name": name, "type_id": "tag:" + slug})
        return {"class": cats, "filters": {}, "list": []}

    def homeVideoContent(self):
        return {"list": self._parse_list(self._get(self.host + self.lang, timeout=15))}

    # ──────────────────── 列表解析 ────────────────────

    def _list_region(self, html):
        if not html:
            return ""
        i = html.find("columns-1")
        if i < 0:
            return html
        i = html.rfind("<div", 0, i)
        if i < 0:
            i = 0
        j = html.find('<div class="mt-8 flex justify-center">', i)
        if j < 0:
            j = html.find("</main>", i)
        if j < 0:
            j = html.find("<footer", i)
        return html[i:j if j > i else len(html)]

    def _parse_list(self, html):
        seg = self._list_region(html)
        if not seg:
            return []
        out = []
        seen = set()
        cards = re.split(r'(?=<a class="break-inside-avoid)', seg)[1:]
        for c in cards:
            href = re.search(r'href="([^"]+)"', c)
            if not href or "/albums/" not in href.group(1):
                continue
            slug = self._slug(href.group(1))
            if not slug or slug in seen:
                continue

            pic = ""
            for tag in re.findall(r"<img\b[^>]*>", c, re.S):
                sm = re.search(r'\bsrc="([^"]+)"', tag, re.I)
                if not sm:
                    sm = re.search(r'\bdata-src="([^"]+)"', tag, re.I)
                if sm:
                    cand = self._abs(sm.group(1))
                    if self._is_valid_img(cand):
                        pic = cand
                        break

            tail = c
            gi = c.rfind("background: linear-gradient(to top")
            if gi > 0:
                tail = c[gi:]
            au = re.search(r"<p\b[^>]*>(.*?)</p>", tail, re.S)
            ti = re.search(r"<h3\b[^>]*>(.*?)</h3>", tail, re.S)
            title = self._txt(ti.group(1)) if ti else ""
            author = self._txt(au.group(1)) if au else ""
            if not title:
                tm = re.search(r'\balt="([^"]+)"', c)
                title = self._txt(tm.group(1)) if tm else slug
            if len(title) > 120:
                title = title[:120]

            ni = re.search(r'title="(\d+)\s*images?"', c)
            nv = re.search(r'title="(\d+)\s*videos?"', c)
            n_img = ni.group(1) if ni else ""
            n_vid = nv.group(1) if nv else ""

            remarks = (n_img + "P") if n_img else "点击查看"
            if n_vid:
                remarks += "·" + n_vid + "V"

            seen.add(slug)
            out.append({
                "vod_id": slug,
                "vod_name": title,
                "vod_pic": self._pic_for_list(pic),
                "vod_remarks": remarks,
                "vod_content": author,
                "style": {"type": "rect", "ratio": 0.75},
            })
        print("[list]", len(out))
        return out

    def _pagecount(self, html, pg):
        total = pg
        nav = re.search(r'<nav class="pagy[^"]*".*?</nav>', html or "", re.S)
        if nav:
            nums = []
            for m in re.finditer(r'[?&]page=(\d+)', nav.group(0)):
                try:
                    nums.append(int(m.group(1)))
                except Exception:
                    pass
            for m in re.finditer(r">(\d+)<", nav.group(0)):
                try:
                    nums.append(int(m.group(1)))
                except Exception:
                    pass
            if nums:
                total = max(nums)
        return total if total > pg else pg + 1

    # ──────────────────── 分类 ────────────────────

    def categoryContent(self, tid, pg, filter=None, extend=None):
        try:
            pg = int(pg) if pg else 1
        except Exception:
            pg = 1
        tid = str(tid or "home")
        try:
            if tid.startswith("tag:"):
                slug = tid[4:]
                url = f"{self.host}{self.lang}/tags/{slug}"
            elif tid.startswith("artist:"):
                slug = tid[7:]
                url = f"{self.host}{self.lang}/artists/{slug}"
            else:
                url = f"{self.host}{self.lang}"
            if pg > 1:
                url += ("&" if "?" in url else "?") + f"page={pg}"

            html = self._get(url)
            if not html:
                return {"list": [], "page": pg, "pagecount": pg, "limit": self._PAGE_SIZE, "total": 0}
            lst = self._parse_list(html)
            return {
                "list": lst,
                "page": pg,
                "pagecount": self._pagecount(html, pg),
                "limit": self._PAGE_SIZE,
                "total": 99999,
            }
        except Exception as e:
            print("[category] error", e)
            return {"list": [], "page": pg, "pagecount": pg, "limit": self._PAGE_SIZE, "total": 0}

    # ──────────────────── 搜索 ────────────────────

    def searchContent(self, key, quick=False, pg="1"):
        try:
            pg = int(pg) if pg else 1
        except Exception:
            pg = 1
        wd = quote(str(key or "").strip())
        url = f"{self.host}{self.lang}/search?q={wd}"
        if pg > 1:
            url += f"&page={pg}"
        try:
            html = self._get(url)
            if not html:
                return {"list": [], "page": pg, "pagecount": pg, "limit": self._PAGE_SIZE, "total": 0}
            lst = self._parse_list(html)
            for v in lst:
                if not v.get("vod_content"):
                    v["vod_content"] = "搜索结果"
            return {
                "list": lst,
                "page": pg,
                "pagecount": self._pagecount(html, pg),
                "limit": self._PAGE_SIZE,
                "total": 99999,
            }
        except Exception as e:
            print("[search] error", e)
            return {"list": [], "page": pg, "pagecount": pg, "limit": self._PAGE_SIZE, "total": 0}

    # ──────────────────── 详情 / 图集解析 ────────────────────

    def _meta(self, slug):
        item = self._meta_cache.get(slug)
        if item and time.time() - item[0] < self._META_TTL:
            return item[1]

        url = f"{self.host}{self.lang}/albums/{slug}"
        h = self._get(url, timeout=20)
        data = {"title": slug, "desc": "", "images": [], "videos": [], "tags": [], "artist": ""}
        if not h:
            return data

        m = re.search(r"<h1[^>]*>(.*?)</h1>", h, re.S)
        if m:
            data["title"] = self._txt(m.group(1)) or slug

        m = re.search(r'<meta\s+property="og:description"\s+content="([^"]*)"', h)
        if m:
            data["desc"] = self._txt(m.group(1))

        m = re.search(r'href="/[^"]*artists/([^"/?]+)"[^>]*>([^<]{1,40})</a>', h)
        if m:
            data["artist"] = self._txt(m.group(2))

        for tm in re.finditer(r'href="[^"]*/tags/([^"/?]+)"[^>]*>\s*([^<]{1,30})</a>', h):
            nm = self._txt(tm.group(2))
            if nm and nm not in data["tags"]:
                data["tags"].append(nm)

        # 图片：只取灯箱主体，排除视频封面 poster 与推荐位
        start = h.find('data-controller="lightbox"')
        if start > 0:
            end = h.find("<footer", start)
            if end < 0:
                end = h.find("</main>", start)
            seg = h[start:end if end > start else len(h)]
        else:
            seg = h

        imgs = []
        seen = set()
        for tag in re.findall(r"<img\b[^>]*>", seg, re.S):
            sm = re.search(r'\bsrc="([^"]+)"', tag, re.I)
            if not sm:
                sm = re.search(r'\bdata-src="([^"]+)"', tag, re.I)
            if not sm:
                continue
            u = self._abs(sm.group(1))
            if not self._is_valid_img(u):
                continue
            if u not in seen:
                seen.add(u)
                imgs.append(u)
        data["images"] = imgs

        vids = []
        for vm in re.finditer(r'data-video-player-src-value="([^"]+)"', h):
            u = self._abs(_html.unescape(vm.group(1)))
            if u and u not in vids:
                vids.append(u)
        if not vids:
            for vm in re.finditer(r'https?://[^"\'\s]+?playlist\.m3u8', h):
                u = self._abs(_html.unescape(vm.group(0)))
                if u not in vids:
                    vids.append(u)
        data["videos"] = vids

        self._meta_cache[slug] = (time.time(), data)
        print("[album]", slug, "imgs", len(imgs), "vids", len(vids))
        return data

    def detailContent(self, ids):
        out = []
        try:
            raw = ""
            if isinstance(ids, (list, tuple)) and ids:
                raw = str(ids[0]).strip()
            elif isinstance(ids, str):
                raw = ids.strip()
            slug = self._slug(raw)
            if not slug:
                return {"list": []}

            d = self._meta(slug)
            images = d["images"]
            videos = d["videos"]

            flags = []
            plays = []
            if images:
                flags += ["直连", "带头", "代理"]
                plays += [f"direct${slug}", f"ref${slug}", f"proxy${slug}"]
            if videos:
                flags.append("视频")
                eps = []
                for i in range(len(videos)):
                    eps.append(f"第{i + 1}段$video:{i}:{slug}")
                plays.append("#".join(eps))

            if not flags:
                flags = ["直连"]
                plays = [f"direct${slug}"]

            remarks = (str(len(images)) + "P") if images else ""
            if videos:
                remarks += ("·" if remarks else "") + str(len(videos)) + "V"

            content = d["desc"] or d["title"]
            if d["artist"]:
                content = d["artist"] + "\n" + content
            if d["tags"]:
                content += "\n标签：" + " ".join(d["tags"][:12])

            out.append({
                "vod_id": slug,
                "vod_name": d["title"],
                "vod_pic": self._pic_for_list(images[0]) if images else "",
                "vod_content": content,
                "vod_remarks": remarks,
                "vod_play_from": "$$$".join(flags),
                "vod_play_url": "$$$".join(plays),
                "vod_player": "pics",
            })
        except Exception as e:
            print("[detail] error", e)
        return {"list": out}

    # ──────────────────── 播放 ────────────────────

    def playerContent(self, flag, id, vipFlags=None):
        try:
            raw = str(id or "").strip()
            fl = str(flag or "").strip()
            ua = self.img_headers["User-Agent"]

            # 视频线路（HLS 直链）
            if raw.startswith("video:"):
                parts = raw.split(":")
                idx = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
                slug = self._slug(parts[2] if len(parts) > 2 else "")
                d = self._meta(slug) if slug else {"videos": []}
                vids = d.get("videos") or []
                if not vids:
                    return {"parse": 0, "playUrl": "", "url": ""}
                u = vids[idx] if idx < len(vids) else vids[0]
                return {
                    "parse": 0,
                    "playUrl": "",
                    "url": u,
                    "header": json.dumps(self.img_headers, ensure_ascii=False),
                }

            mode = "direct"
            if "$" in raw:
                parts = raw.split("$")
                mode = (parts[0] or "direct").lower()
                slug = self._slug(parts[-1])
            else:
                slug = self._slug(raw)

            if fl in ("带头", "ref", "referer"):
                mode = "ref"
            elif fl in ("代理", "proxy"):
                mode = "proxy"
            elif fl in ("直连", "direct"):
                mode = "direct"

            if not slug:
                return {"parse": 0, "playUrl": "", "url": ""}

            d = self._meta(slug)
            images = [u.split("@")[0].strip() for u in (d.get("images") or []) if u]
            if not images:
                return {"parse": 0, "playUrl": "", "url": ""}

            if mode == "ref":
                tagged = [f"{u}@Referer={self.ref}&User-Agent={ua}" for u in images]
                url = "pics://" + "&&".join(tagged)
            elif mode == "proxy":
                proxied = ["proxy://do=py&url=" + quote(u, safe="") for u in images]
                url = "pics://" + "&&".join(proxied)
            else:
                url = "pics://" + "&&".join(images)

            return {
                "parse": 0,
                "playUrl": "",
                "url": url,
                "header": json.dumps(self.img_headers, ensure_ascii=False),
            }
        except Exception as e:
            print("[player] error", e)
            return {"parse": 0, "playUrl": "", "url": ""}

    # ──────────────────── 本地代理 ────────────────────

    def localProxy(self, params):
        try:
            url = params.get("url") or params.get("u") or ""
            if not url:
                return [404, "text/plain", b""]
            url = unquote(str(url))
            if not url.startswith("http"):
                m = re.search(r"(https?://[^\s&]+)", url)
                if m:
                    url = m.group(1)
            url = self._abs(url.split("@")[0].strip())
            r = requests.get(url, headers=self.img_headers, verify=False, timeout=20)
            if r.status_code != 200:
                print("[proxy] status", r.status_code, url[-60:])
            ct = r.headers.get("Content-Type", "image/jpeg")
            if "image" not in (ct or ""):
                ct = "image/jpeg"
            return [200 if r.status_code == 200 else r.status_code, ct, r.content]
        except Exception as e:
            print("[proxy] error", e)
            return [404, "text/plain", b""]
