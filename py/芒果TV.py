#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
小凯电视专用：芒果 TV 网页直播解析脚本

TXT 写法：
  芒果直播,#genre#
  金鹰卡通,xk://小凯_芒果TV.py?id=287
  某频道,xk://小凯_芒果TV.py?id=activityId:cameraId
  某频道,xk://小凯_芒果TV.py?id=https://www.mgtv.com/l/287/287

运行规则：
  1. 不带 id：输出本脚本内置频道列表。
  2. 带 id：实时请求芒果直播接口，签名并换取当前 m3u8。
  3. 不把旧鉴权地址作为长期兜底；失败时输出 ERROR，便于在小凯日志中定位。

说明：
  - 直播地址的鉴权 URL 可能绑定请求来源 IP，且 es 有时效，因此必须在播放设备上实时换链。
  - 若频道需要登录或会员，可在 TOKEN 中填写网页 token，或在 id 后追加 &token=xxx。
  - 匿名接口不能自动拉取全部频道；新增频道时，把浏览器抓到的 activityId/cameraId 加入 CHANNELS。
"""

import hashlib
import json
import os
import sys
import time
import urllib.parse
import urllib.request

SCRIPT = os.path.basename(__file__)
TIMEOUT = 15
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
REFERER = "https://www.mgtv.com/"
ORIGIN = "https://www.mgtv.com"

LIVE_INFO = "https://pwlp.bz.mgtv.com/v1/live/info"
LIVE_SOURCE = "https://pwlp.bz.mgtv.com/v1/live/source"
VIDEO_INFO = "https://pcweb.api.mgtv.com/video/info"
VIDEO_SINGLE = "https://pcweb.api.mgtv.com/video/single"

# 网页端固定盐；若芒果改版导致签名失败，优先检查这里。
SALT = "LMFwh1k1m@pvt#Pt"
APP_VERSION = "imgotv-pch5-1.2.3"
DEFAULT_DID = "8bc10898-1a3a-4b09-b97a-78236c0e9f95"

# 可选：需要登录/会员的频道，把网页 token 填在这里。
TOKEN = os.environ.get("MGTV_TOKEN", "").strip()

# 已确认的频道。拿到新的 activityId/cameraId 后，按下面格式追加。
# 名称, activityId, cameraId
CHANNELS = [
    ("湖南经视", "280", "280"),
    ("湖南娱乐", "344", "344"),
    ("湖南电影", "221", "221"),
    ("湖南都市", "346", "346"),
    ("湖南公共", "261", "261"),
    ("湖南国际", "229", "229"),
    ("金鹰卡通", "287", "287"),
    ("金鹰纪实", "316", "316"),
    ("快乐垂钓", "218", "218"),
    ("长沙政法频道", "254", "254"),
    ("长沙女性频道", "230", "230"),
    ("长沙新闻综合", "269", "269"),
    ("快乐购", "267", "267"),
]

# 可选：临时直链。只建议用于排查，不建议长期使用，因为可能过期或绑定 IP。
# 例如：
# MANUAL = {
#     "287": "https://...m3u8?...",
# }
MANUAL = {}


def emit(text):
    try:
        sys.stdout.write(text)
        sys.stdout.flush()
    except Exception:
        os.write(1, text.encode("utf-8"))


def get_query():
    qs = os.environ.get("QUERY_STRING", "")
    if not qs and len(sys.argv) > 1:
        qs = " ".join(sys.argv[1:])
    if qs.startswith("?"):
        qs = qs[1:]
    return urllib.parse.parse_qs(qs, keep_blank_values=True)


def first_param(params, key, default=""):
    values = params.get(key) or []
    return str(values[0]).strip() if values else default


def http_get(url):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Referer": REFERER,
            "Origin": ORIGIN,
            "Accept": "*/*",
            "Accept-Language": "zh-CN,zh;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read().decode("utf-8", "ignore")


def parse_json(text):
    try:
        return json.loads(text)
    except Exception:
        return None


def md5_upper(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest().upper()


def sign_params(params):
    """非空参数按 key 字典序拼接 k+v，前后加盐，MD5 大写。"""
    keys = sorted(
        key for key, value in params.items()
        if value is not None and str(value) != ""
    )
    raw = "".join("%s%s" % (key, params[key]) for key in keys)
    return md5_upper(SALT + raw + SALT)


def build_query(params):
    parts = []
    for key in sorted(params):
        value = params[key]
        if value is None or str(value) == "":
            continue
        parts.append(
            urllib.parse.quote(str(key), safe="") + "=" +
            urllib.parse.quote(str(value), safe="")
        )
    return "&".join(parts)


def abs_url(url):
    if not url:
        return ""
    if url.startswith(("http://", "https://")):
        return url
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("/"):
        return "https://pwlp.bz.mgtv.com" + url
    return url


def collect_m3u8(node, out):
    if node is None:
        return
    if isinstance(node, str):
        if node.startswith(("http://", "https://")) and "m3u8" in node.lower():
            out.append(abs_url(node))
        return
    if isinstance(node, dict):
        for value in node.values():
            collect_m3u8(value, out)
    elif isinstance(node, list):
        for value in node:
            collect_m3u8(value, out)


def pick_best(urls):
    seen = set()
    uniq = []
    for url in urls:
        if url and url not in seen:
            seen.add(url)
            uniq.append(url)

    for keyword in ("1080", "蓝光", "超清", "blue", "fhd"):
        for url in uniq:
            if keyword.lower() in url.lower():
                return url
    for keyword in ("720", "高清", "hd"):
        for url in uniq:
            if keyword.lower() in url.lower():
                return url
    return uniq[0] if uniq else ""


def pick_source(sources):
    best_url = ""
    best_score = -1.0
    for index, source in enumerate(sources or []):
        if not isinstance(source, dict):
            continue
        url = abs_url(str(source.get("url") or ""))
        if not url or not (".m3u8" in url.lower() or url.startswith("http")):
            continue

        score = float(index) * 0.01
        try:
            score += int(source.get("definition", 0)) * 10
        except Exception:
            pass

        text = "%s %s" % (source.get("name", ""), url)
        if any(x in text.lower() for x in ("1080", "蓝光", "超清", "fhd", "blue")):
            score += 100
        elif any(x in text.lower() for x in ("720", "高清", "hd")):
            score += 50

        if score > best_score:
            best_score = score
            best_url = url
    return best_url


def parse_ident(raw, params):
    ident = {
        "raw": raw,
        "url": "",
        "vid": "",
        "activity_id": "",
        "camera_id": "",
        "channel_key": "",
        "token": first_param(params, "token"),
        "did": first_param(params, "did"),
    }

    if raw.startswith(("http://", "https://")):
        ident["url"] = raw
        parsed = urllib.parse.urlparse(raw)
        path = parsed.path

        # /l/<activityId>/<cameraId>
        parts = [x for x in path.split("/") if x]
        if len(parts) >= 3 and parts[0] == "l" and parts[1].isdigit():
            ident["activity_id"] = parts[1]
            if parts[2].isdigit():
                ident["camera_id"] = parts[2]

        # /z/<activityId>/<cameraId>
        if len(parts) >= 2 and parts[0] == "z" and parts[1].isdigit():
            ident["activity_id"] = parts[1]
            if len(parts) >= 3 and parts[2].isdigit():
                ident["camera_id"] = parts[2]

        # /s/<vid>.html
        if len(parts) >= 2 and parts[0] == "s":
            vid = parts[1].split(".")[0]
            if vid.isdigit():
                ident["vid"] = vid

        # /live/<channelKey>
        if len(parts) >= 2 and parts[0] == "live":
            ident["channel_key"] = urllib.parse.unquote(parts[1])
    else:
        pair = raw.replace("：", ":").replace("，", ",")
        if ":" in pair:
            left, right = pair.split(":", 1)
            if left.strip().isdigit() and right.strip().isdigit():
                ident["activity_id"] = left.strip()
                ident["camera_id"] = right.strip()
        elif "," in pair:
            left, right = pair.split(",", 1)
            if left.strip().isdigit() and right.strip().isdigit():
                ident["activity_id"] = left.strip()
                ident["camera_id"] = right.strip()
        elif raw.isdigit():
            ident["activity_id"] = raw
            ident["camera_id"] = raw
        elif raw:
            ident["channel_key"] = raw

    # 内置频道表补全。
    for name, activity_id, camera_id in CHANNELS:
        if raw in (name, activity_id, camera_id) or ident["channel_key"] == name:
            ident["activity_id"] = ident["activity_id"] or activity_id
            ident["camera_id"] = ident["camera_id"] or camera_id
            if not ident["channel_key"]:
                ident["channel_key"] = name
            break

    return ident


def match_manual(ident):
    keys = [
        ident["raw"],
        ident["camera_id"],
        ident["activity_id"],
        ident["vid"],
        ident["channel_key"],
    ]
    for key in keys:
        if key and key in MANUAL:
            value = MANUAL[key]
            if isinstance(value, str):
                return value
            if isinstance(value, dict) and value.get("url"):
                return str(value["url"])
    return ""


def live_source(ident):
    did = ident["did"] or DEFAULT_DID
    params = {
        "platform": "4",
        "appVersion": APP_VERSION,
        "clientKey": "pcweb",
        "auth_mode": "1",
        "init_definition": "2",
        "definition": "2",
        "vf": "",
        "did": did,
        "deviceId": did,
        "uid": "0",
        "token": ident["token"] or TOKEN,
        "_t": str(int(time.time())),
    }
    if ident["camera_id"]:
        params["cameraId"] = ident["camera_id"]
    if ident["activity_id"]:
        params["activityId"] = ident["activity_id"]
    if ident["channel_key"]:
        params["channel_id"] = ident["channel_key"]

    sign = sign_params(params)
    query = build_query(params) + "&_support=10000000&sign=" + sign
    text = http_get(LIVE_SOURCE + "?" + query)
    data = parse_json(text)
    if not isinstance(data, dict):
        raise RuntimeError("芒果直播接口返回非 JSON，可能是风控或接口变更")

    payload = data.get("data") or {}
    url = pick_source(payload.get("sources") or [])
    if url:
        return url

    found = []
    collect_m3u8(data, found)
    url = pick_best(found)
    if url:
        return url

    code = data.get("code", "")
    message = data.get("msg") or data.get("message") or "未返回播放地址"
    raise RuntimeError("芒果直播取流失败：code=%s %s" % (code, message))


def video_info(vid, cid):
    query = urllib.parse.urlencode({"vid": vid, "cid": cid or ""})
    data = parse_json(http_get(VIDEO_INFO + "?" + query))
    if not isinstance(data, dict):
        return ""
    found = []
    collect_m3u8(data, found)
    return pick_best(found)


def video_single(vid, cid):
    query = urllib.parse.urlencode({"video_id": vid, "cid": cid or ""})
    data = parse_json(http_get(VIDEO_SINGLE + "?" + query))
    if not isinstance(data, dict):
        return ""
    found = []
    collect_m3u8(data, found)
    return pick_best(found)


def resolve(ident):
    manual = match_manual(ident)
    if manual:
        return manual

    if ident["url"] and ".m3u8" in ident["url"].lower():
        return ident["url"]

    if ident["camera_id"] or ident["activity_id"] or ident["channel_key"]:
        return live_source(ident)

    if ident["vid"]:
        url = video_info(ident["vid"], ident["activity_id"])
        if url:
            return url
        url = video_single(ident["vid"], ident["activity_id"])
        if url:
            return url

    raise RuntimeError("无法识别芒果频道 ID：%s" % ident["raw"])


def build_txt():
    lines = ["芒果TV直播,#genre#"]
    for name, activity_id, camera_id in CHANNELS:
        channel_id = activity_id if activity_id == camera_id else "%s:%s" % (
            activity_id, camera_id
        )
        lines.append("%s,xk://%s?id=%s" % (name, SCRIPT, channel_id))
    return "\n".join(lines) + "\n"


def entry():
    params = get_query()
    raw = first_param(params, "id")

    if not raw:
        emit(build_txt())
        return

    try:
        ident = parse_ident(raw, params)
        url = resolve(ident)
        if not url:
            emit("ERROR: 未获取到播放地址\n")
        else:
            emit(url + "\n")
    except Exception as exc:
        emit("ERROR: %s\n" % exc)


if __name__ == "__main__":
    entry()
