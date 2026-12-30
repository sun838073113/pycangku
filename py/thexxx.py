# -*- coding: utf-8 -*-
"""
sf63 主體（組裝器產出成品，勿手工拼 AdFilter）

1. 站點形態：WordPress + RetroTube 主題成人管站，單作者 7.5 萬帖。
   本機出口被 CF WAF 按路徑擋（首頁/分類/標籤/單篇/搜索 403 短回應），
   但 /author/<作者>/ 歸檔（帶 cat/tag/s/orderby 查詢參數）、
   /wp-json/wp/v2/* 子路由、sitemap、embed 頁放行。列表走作者歸檔
   HTML 卡片（封面/觀看/評分齊全），總數走 REST X-WP-Total。
2. 播放鏈路：
   a. detail 只打包 slug/id/標題/封面，零播放頁請求（冷實例不重拉）。
   b. player 現拉單篇頁；fetch 403/擋頁時走原生 WebView 靜默抽 DOM
      （avple 路線，不等 cf_clearance），備援 WebActivity cookie。
   c. 候選池九層：直鏈正則→video/source/data-*→JSON 遞歸→轉義還原
      →全文正則→iframe 遞歸（≤3）→packer 解包→候選打分→驗活。
   d. 驗活防預覽：m3u8 逐候選拉清單算 EXTINF 總時長，選時長最長的
      已驗候選；trailer/preview/sample 標記候選降權；header 逐組
      A/B（UA / +Referer / +Origin），勝出 header 隨 parse:0 回傳，
      不帶 Accept-Encoding 壓縮頭。
   e. 清單有 DISCONTINUITY/異源目錄廣告證據才走 localProxy +
      AdFilter 清洗；無證據直鏈 parse:0（法則30）。
   f. 候選全滅才 parse:1 單篇頁 + UA/Referer/Cookie，並打 stage log。
3. 列表解析：.videos-list 段（至 pagination/sidebar 前）切 article
   卡片，data-post-id/data-main-thumb/title/views/rating 錨點取字段；
   側欄卡片在段外天然排除。REST 兜底（無封面）只在 HTML 空時用。
4. 分類手法：REST categories 實拉硬編碼，count=0 的 7 個不入列，
   入列 11 個；type_id=WP category id。篩選：排序（最新/最舊）+
   熱門標籤（REST tags 按 count 前 24，值=tag slug，cat+tag 組合
   已實測）。分類變了重拉 categories/tags 再生成。
5. 典型故障與定位：
   - 列表空：先看 stage=list status；作者 slug 變了或 WAF 規則擴到
     /author/，改走 REST posts?categories= 兜底並更新 AUTHOR。
   - 播放 parse:1：看 stage=play layers 計數；全 0 是單篇頁沒拿到
     （WAF/WebView 失敗），有候選但驗活全滅是 CDN 防盜鏈 header。
   - 播預覽：看 stage=play dur 計數，選中時長明顯短於其他候選時
     查 trailer 標記降權是否被新字段名繞過。
   - 海報不顯示：圖片 CDN 多域輪換，抽樣實拉狀態/魔數，UA 攔截才
     改 localProxy pic 分流。
6. 約束：成人源代號 sf63，檔名/日誌/註釋不寫站名分類名標題；
   cookie 只存本地 session 文件不進 log；搜索詞原樣傳站點；
   home/init 零網路零 Java，WebView 只在播放/列表被擋時懶啟動。
"""

import base64
import gzip
import html as _html
import json
import os
import re
import threading
import time
import posixpath
from urllib.parse import quote, unquote, urljoin, urlparse, parse_qsl
from base.spider import Spider as BaseSpider

class Spider(BaseSpider):
    HOST = "https://xxxsp.sbs"
    AUTHOR = "lux8pw"
    UA = ("Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/120.0.6099.43 Mobile Safari/537.36")
    CLASSES = [{"type_id": "3", "type_name": "反差母狗"}, {"type_id": "9760", "type_name": "日韓視頻"}, {"type_id": "6", "type_name": "主播"}, {"type_id": "7", "type_name": "精品中字"}, {"type_id": "8", "type_name": "無碼"}, {"type_id": "82978", "type_name": "黑料吃瓜"}, {"type_id": "9", "type_name": "福利姬"}, {"type_id": "37052", "type_name": "嫩妹"}, {"type_id": "91162", "type_name": "歐美中字"}, {"type_id": "90728", "type_name": "國產自拍"}, {"type_id": "97112", "type_name": "歐美精品"}]
    CAT_NAMES = {"6": "主播", "3": "反差母狗", "90728": "國產自拍", "37052": "嫩妹", "10": "戶外車震", "4": "探花約炮", "9760": "日韓視頻", "1": "未分类", "91162": "歐美中字", "97112": "歐美精品", "8": "無碼", "9": "福利姬", "7": "精品中字", "97113": "綠奴淫妻", "5": "背德亂倫", "82979": "自拍", "9759": "重口SM", "82978": "黑料吃瓜"}
    TAG_FILTERS = {"6": [{"n": "玩法", "v": "%e7%8e%a9%e6%b3%95", "id": "8503"}, {"n": "中出", "v": "%e4%b8%ad%e5%87%ba", "id": "37355"}, {"n": "诱惑", "v": "%e8%af%b1%e6%83%91", "id": "37126"}, {"n": "交合", "v": "%e4%ba%a4%e5%90%88", "id": "122873"}, {"n": "美腿", "v": "%e7%be%8e%e8%85%bf", "id": "115680"}, {"n": "美尻", "v": "%e7%be%8e%e5%b0%bb", "id": "124191"}, {"n": "露出", "v": "%e9%9c%b2%e5%87%ba", "id": "38280"}, {"n": "主播", "v": "%e4%b8%bb%e6%92%ad", "id": "37677"}, {"n": "痴女", "v": "%e7%97%b4%e5%a5%b3", "id": "40069"}, {"n": "口交", "v": "%e5%8f%a3%e4%ba%a4", "id": "40324"}, {"n": "瞬间插入", "v": "%e7%9e%ac%e9%97%b4%e6%8f%92%e5%85%a5", "id": "124202"}, {"n": "调教", "v": "%e8%b0%83%e6%95%99", "id": "39226"}, {"n": "少女", "v": "%e5%b0%91%e5%a5%b3", "id": "37084"}, {"n": "巨乳", "v": "%e5%b7%a8%e4%b9%b3", "id": "37082"}, {"n": "软体", "v": "%e8%bd%af%e4%bd%93", "id": "98317"}, {"n": "口爆", "v": "%e5%8f%a3%e7%88%86", "id": "37626"}], "3": [{"n": "反差", "v": "%e5%8f%8d%e5%b7%ae", "id": "279"}, {"n": "水印", "v": "%e6%b0%b4%e5%8d%b0", "id": "5335"}, {"n": "骚货", "v": "%e9%aa%9a%e8%b4%a7", "id": "1732"}, {"n": "身材", "v": "%e8%ba%ab%e6%9d%90", "id": "1833"}, {"n": "妹子", "v": "%e5%a6%b9%e5%ad%90", "id": "1128"}, {"n": "福利", "v": "%e7%a6%8f%e5%88%a9", "id": "2213"}, {"n": "合集", "v": "%e5%90%88%e9%9b%86", "id": "2256"}, {"n": "老公", "v": "%e8%80%81%e5%85%ac", "id": "716"}, {"n": "床上", "v": "%e5%ba%8a%e4%b8%8a", "id": "1220"}, {"n": "鸡巴", "v": "%e9%b8%a1%e5%b7%b4", "id": "301"}, {"n": "户外", "v": "%e6%88%b7%e5%a4%96", "id": "2218"}, {"n": "新作", "v": "%e6%96%b0%e4%bd%9c", "id": "4595"}, {"n": "杭州", "v": "%e6%9d%ad%e5%b7%9e", "id": "3933"}, {"n": "作品", "v": "%e4%bd%9c%e5%93%81", "id": "2114"}, {"n": "高颜值", "v": "%e9%ab%98%e9%a2%9c%e5%80%bc", "id": "1834"}, {"n": "大鸡巴", "v": "%e5%a4%a7%e9%b8%a1%e5%b7%b4", "id": "262"}], "90728": [{"n": "骚货", "v": "%e9%aa%9a%e8%b4%a7", "id": "1732"}, {"n": "重生", "v": "%e9%87%8d%e7%94%9f", "id": "123201"}, {"n": "女神", "v": "%e5%a5%b3%e7%a5%9e", "id": "37099"}, {"n": "母狗", "v": "%e6%af%8d%e7%8b%97", "id": "39575"}, {"n": "金主", "v": "%e9%87%91%e4%b8%bb", "id": "40302"}, {"n": "淫荡", "v": "%e6%b7%ab%e8%8d%a1", "id": "37564"}, {"n": "做爱", "v": "%e5%81%9a%e7%88%b1", "id": "37229"}, {"n": "自慰", "v": "%e8%87%aa%e6%85%b0", "id": "39256"}, {"n": "少妇", "v": "%e5%b0%91%e5%a6%87", "id": "38984"}, {"n": "巨乳", "v": "%e5%b7%a8%e4%b9%b3", "id": "37082"}, {"n": "清纯", "v": "%e6%b8%85%e7%ba%af", "id": "37167"}, {"n": "征服", "v": "%e5%be%81%e6%9c%8d", "id": "107299"}, {"n": "白洁", "v": "%e7%99%bd%e6%b4%81", "id": "97878"}, {"n": "喷水", "v": "%e5%96%b7%e6%b0%b4", "id": "39718"}, {"n": "性爱", "v": "%e6%80%a7%e7%88%b1", "id": "37258"}, {"n": "骚浪", "v": "%e9%aa%9a%e6%b5%aa", "id": "106311"}], "37052": [{"n": "巨乳", "v": "%e5%b7%a8%e4%b9%b3", "id": "37082"}, {"n": "黑丝", "v": "%e9%bb%91%e4%b8%9d", "id": "37121"}, {"n": "身材", "v": "%e8%ba%ab%e6%9d%90", "id": "1833"}, {"n": "交合", "v": "%e4%ba%a4%e5%90%88", "id": "122873"}, {"n": "少女", "v": "%e5%b0%91%e5%a5%b3", "id": "37084"}, {"n": "美腿", "v": "%e7%be%8e%e8%85%bf", "id": "115680"}, {"n": "中出", "v": "%e4%b8%ad%e5%87%ba", "id": "37355"}, {"n": "白虎", "v": "%e7%99%bd%e8%99%8e", "id": "37236"}, {"n": "玩法", "v": "%e7%8e%a9%e6%b3%95", "id": "8503"}, {"n": "调教", "v": "%e8%b0%83%e6%95%99", "id": "39226"}, {"n": "口交", "v": "%e5%8f%a3%e4%ba%a4", "id": "40324"}, {"n": "软体", "v": "%e8%bd%af%e4%bd%93", "id": "98317"}, {"n": "脚交", "v": "%e8%84%9a%e4%ba%a4", "id": "93778"}, {"n": "诱惑", "v": "%e8%af%b1%e6%83%91", "id": "37126"}, {"n": "痉挛", "v": "%e7%97%89%e6%8c%9b", "id": "40238"}, {"n": "●伦", "v": "%e2%97%8f%e4%bc%a6", "id": "124201"}], "9760": [{"n": "中出", "v": "%e4%b8%ad%e5%87%ba", "id": "37355"}, {"n": "巨乳", "v": "%e5%b7%a8%e4%b9%b3", "id": "37082"}, {"n": "高潮", "v": "%e9%ab%98%e6%bd%ae", "id": "37194"}, {"n": "上司", "v": "%e4%b8%8a%e5%8f%b8", "id": "39166"}, {"n": "愛中出", "v": "%e6%84%9b%e4%b8%ad%e5%87%ba", "id": "69646"}, {"n": "美女", "v": "%e7%be%8e%e5%a5%b3", "id": "245"}, {"n": "女友", "v": "%e5%a5%b3%e5%8f%8b", "id": "37133"}, {"n": "按摩", "v": "%e6%8c%89%e6%91%a9", "id": "37078"}, {"n": "少女", "v": "%e5%b0%91%e5%a5%b3", "id": "37084"}, {"n": "內射", "v": "%e5%85%a7%e5%b0%84", "id": "15243"}, {"n": "誘惑", "v": "%e8%aa%98%e6%83%91", "id": "886"}, {"n": "引誘", "v": "%e5%bc%95%e8%aa%98", "id": "71881"}, {"n": "老婆", "v": "%e8%80%81%e5%a9%86", "id": "39313"}, {"n": "調教", "v": "%e8%aa%bf%e6%95%99", "id": "1192"}, {"n": "大叔", "v": "%e5%a4%a7%e5%8f%94", "id": "40357"}, {"n": "人妻", "v": "%e4%ba%ba%e5%a6%bb", "id": "39696"}], "91162": [{"n": "美女", "v": "%e7%be%8e%e5%a5%b3", "id": "245"}, {"n": "鸡巴", "v": "%e9%b8%a1%e5%b7%b4", "id": "301"}, {"n": "黑人", "v": "%e9%bb%91%e4%ba%ba", "id": "37160"}, {"n": "大黑", "v": "%e5%a4%a7%e9%bb%91", "id": "1215"}, {"n": "做爱", "v": "%e5%81%9a%e7%88%b1", "id": "37229"}, {"n": "妹妹", "v": "%e5%a6%b9%e5%a6%b9", "id": "39735"}, {"n": "性爱", "v": "%e6%80%a7%e7%88%b1", "id": "37258"}, {"n": "大学生", "v": "%e5%a4%a7%e5%ad%a6%e7%94%9f", "id": "2040"}, {"n": "勾引", "v": "%e5%8b%be%e5%bc%95", "id": "37109"}, {"n": "男朋友", "v": "%e7%94%b7%e6%9c%8b%e5%8f%8b", "id": "237"}, {"n": "金发", "v": "%e9%87%91%e5%8f%91", "id": "39827"}, {"n": "闺蜜", "v": "%e9%97%ba%e8%9c%9c", "id": "39820"}, {"n": "男友", "v": "%e7%94%b7%e5%8f%8b", "id": "37404"}, {"n": "模特", "v": "%e6%a8%a1%e7%89%b9", "id": "37172"}, {"n": "体验", "v": "%e4%bd%93%e9%aa%8c", "id": "38168"}, {"n": "老板", "v": "%e8%80%81%e6%9d%bf", "id": "37270"}], "97112": [{"n": "安德烈", "v": "%e5%ae%89%e5%be%b7%e7%83%88", "id": "124240"}, {"n": "两人", "v": "%e4%b8%a4%e4%ba%ba", "id": "953"}, {"n": "在他", "v": "%e5%9c%a8%e4%bb%96", "id": "97671"}, {"n": "拉皮", "v": "%e6%8b%89%e7%9a%ae", "id": "124407"}, {"n": "让她", "v": "%e8%ae%a9%e5%a5%b9", "id": "2074"}, {"n": "把她", "v": "%e6%8a%8a%e5%a5%b9", "id": "1224"}, {"n": "甜心", "v": "%e7%94%9c%e5%bf%83", "id": "5213"}, {"n": "带着", "v": "%e5%b8%a6%e7%9d%80", "id": "2398"}, {"n": "自己的", "v": "%e8%87%aa%e5%b7%b1%e7%9a%84", "id": "1958"}, {"n": "莉莉", "v": "%e8%8e%89%e8%8e%89", "id": "95298"}, {"n": "看着", "v": "%e7%9c%8b%e7%9d%80", "id": "1649"}, {"n": "琼斯", "v": "%e7%90%bc%e6%96%af", "id": "124339"}, {"n": "躺在", "v": "%e8%ba%ba%e5%9c%a8", "id": "4625"}, {"n": "梅斯", "v": "%e6%a2%85%e6%96%af", "id": "124489"}, {"n": "身体", "v": "%e8%ba%ab%e4%bd%93", "id": "898"}, {"n": "阴蒂", "v": "%e9%98%b4%e8%92%82", "id": "786"}], "8": [{"n": "让人", "v": "%e8%ae%a9%e4%ba%ba", "id": "1980"}, {"n": "让她", "v": "%e8%ae%a9%e5%a5%b9", "id": "2074"}, {"n": "来了", "v": "%e6%9d%a5%e4%ba%86", "id": "796"}, {"n": "的是", "v": "%e7%9a%84%e6%98%af", "id": "430"}, {"n": "看着", "v": "%e7%9c%8b%e7%9d%80", "id": "1649"}, {"n": "两人", "v": "%e4%b8%a4%e4%ba%ba", "id": "953"}, {"n": "阴蒂", "v": "%e9%98%b4%e8%92%82", "id": "786"}, {"n": "男人", "v": "%e7%94%b7%e4%ba%ba", "id": "205"}, {"n": "鸡巴", "v": "%e9%b8%a1%e5%b7%b4", "id": "301"}, {"n": "一脸", "v": "%e4%b8%80%e8%84%b8", "id": "2045"}, {"n": "vol", "v": "vol", "id": "918"}, {"n": "带着", "v": "%e5%b8%a6%e7%9d%80", "id": "2398"}, {"n": "体位", "v": "%e4%bd%93%e4%bd%8d", "id": "2389"}, {"n": "都是", "v": "%e9%83%bd%e6%98%af", "id": "2289"}, {"n": "丈夫", "v": "%e4%b8%88%e5%a4%ab", "id": "165"}, {"n": "身材", "v": "%e8%ba%ab%e6%9d%90", "id": "1833"}], "9": [{"n": "调教", "v": "%e8%b0%83%e6%95%99", "id": "39226"}, {"n": "美尻", "v": "%e7%be%8e%e5%b0%bb", "id": "124191"}, {"n": "美腿", "v": "%e7%be%8e%e8%85%bf", "id": "115680"}, {"n": "瞬间插入", "v": "%e7%9e%ac%e9%97%b4%e6%8f%92%e5%85%a5", "id": "124202"}, {"n": "深喉", "v": "%e6%b7%b1%e5%96%89", "id": "37447"}, {"n": "痴女", "v": "%e7%97%b4%e5%a5%b3", "id": "40069"}, {"n": "身材", "v": "%e8%ba%ab%e6%9d%90", "id": "1833"}, {"n": "口交", "v": "%e5%8f%a3%e4%ba%a4", "id": "40324"}, {"n": "巨乳", "v": "%e5%b7%a8%e4%b9%b3", "id": "37082"}, {"n": "玩法", "v": "%e7%8e%a9%e6%b3%95", "id": "8503"}, {"n": "主播", "v": "%e4%b8%bb%e6%92%ad", "id": "37677"}, {"n": "口爆", "v": "%e5%8f%a3%e7%88%86", "id": "37626"}, {"n": "诱惑", "v": "%e8%af%b1%e6%83%91", "id": "37126"}, {"n": "露出", "v": "%e9%9c%b2%e5%87%ba", "id": "38280"}, {"n": "中出", "v": "%e4%b8%ad%e5%87%ba", "id": "37355"}, {"n": "綑绑", "v": "%e7%b6%91%e7%bb%91", "id": "124206"}], "7": [{"n": "单体作品", "v": "%e5%8d%95%e4%bd%93%e4%bd%9c%e5%93%81", "id": "115930"}, {"n": "中出", "v": "%e4%b8%ad%e5%87%ba", "id": "37355"}, {"n": "内射", "v": "%e5%86%85%e5%b0%84", "id": "37444"}, {"n": "人妻", "v": "%e4%ba%ba%e5%a6%bb", "id": "39696"}, {"n": "爆乳", "v": "%e7%88%86%e4%b9%b3", "id": "38197"}, {"n": "巨乳", "v": "%e5%b7%a8%e4%b9%b3", "id": "37082"}, {"n": "偷情", "v": "%e5%81%b7%e6%83%85", "id": "39412"}, {"n": "已婚妇女", "v": "%e5%b7%b2%e5%a9%9a%e5%a6%87%e5%a5%b3", "id": "115942"}, {"n": "白天出轨", "v": "%e7%99%bd%e5%a4%a9%e5%87%ba%e8%bd%a8", "id": "115943"}, {"n": "口交", "v": "%e5%8f%a3%e4%ba%a4", "id": "40324"}, {"n": "戏剧", "v": "%e6%88%8f%e5%89%a7", "id": "115931"}, {"n": "淫乱真实", "v": "%e6%b7%ab%e4%b9%b1%e7%9c%9f%e5%ae%9e", "id": "116166"}, {"n": "多P", "v": "%e5%a4%9ap", "id": "86811"}, {"n": "苗条", "v": "%e8%8b%97%e6%9d%a1", "id": "39448"}, {"n": "骑乘", "v": "%e9%aa%91%e4%b9%98", "id": "40407"}, {"n": "美少女电影", "v": "%e7%be%8e%e5%b0%91%e5%a5%b3%e7%94%b5%e5%bd%b1", "id": "116318"}], "82978": [{"n": "瞬间插入", "v": "%e7%9e%ac%e9%97%b4%e6%8f%92%e5%85%a5", "id": "124202"}, {"n": "调教", "v": "%e8%b0%83%e6%95%99", "id": "39226"}, {"n": "玩法", "v": "%e7%8e%a9%e6%b3%95", "id": "8503"}, {"n": "中出", "v": "%e4%b8%ad%e5%87%ba", "id": "37355"}, {"n": "深喉", "v": "%e6%b7%b1%e5%96%89", "id": "37447"}, {"n": "痴女", "v": "%e7%97%b4%e5%a5%b3", "id": "40069"}, {"n": "口交", "v": "%e5%8f%a3%e4%ba%a4", "id": "40324"}, {"n": "交合", "v": "%e4%ba%a4%e5%90%88", "id": "122873"}, {"n": "口爆", "v": "%e5%8f%a3%e7%88%86", "id": "37626"}, {"n": "綑绑", "v": "%e7%b6%91%e7%bb%91", "id": "124206"}, {"n": "露出", "v": "%e9%9c%b2%e5%87%ba", "id": "38280"}, {"n": "潮吹", "v": "%e6%bd%ae%e5%90%b9", "id": "1512"}, {"n": "美尻", "v": "%e7%be%8e%e5%b0%bb", "id": "124191"}, {"n": "美腿", "v": "%e7%be%8e%e8%85%bf", "id": "115680"}, {"n": "巨乳", "v": "%e5%b7%a8%e4%b9%b3", "id": "37082"}, {"n": "白虎", "v": "%e7%99%bd%e8%99%8e", "id": "37236"}]}
    _total_cache = {}
    _cookie = ""
    _cookie_loaded = False

    def __init__(self):
        self.extend = ""
        self.host = self.HOST
        self.classes = self.CLASSES
        self.headers = {"User-Agent": self.UA, "Referer": self.HOST + "/",
                        "Accept-Encoding": "gzip, deflate",
                        "Accept-Language": "zh-TW,zh;q=0.9"}
        self._cf_lock = threading.Lock()
        self._cf_refs = {}
        self._cf_last_reason = ""
        self._session_file = ""

    def getName(self):
        return "sf63"

    def getDependence(self):
        return []

    def init(self, extend=""):
        try:
            self.extend = extend or ""
        except Exception:
            pass

    # ---------- 基礎工具 ----------
    def _log(self, msg):
        try:
            self.log(str(msg))
        except Exception:
            pass

    @staticmethod
    def _parse_extend(extend):
        if not extend:
            return {}
        if isinstance(extend, dict):
            return extend
        s = str(extend).strip()
        try:
            d = json.loads(s)
            if isinstance(d, dict):
                return d
        except Exception:
            pass
        out = {}
        for part in re.split(r"[,;]", s.strip("{}")):
            if "=" in part:
                k, v = part.split("=", 1)
                out[k.strip().strip("\"'")] = v.strip().strip("\"'")
        return out

    @staticmethod
    def _norm_ids(ids):
        if ids is None:
            return ""
        if isinstance(ids, (list, tuple)):
            if not ids:
                return ""
            ids = ids[0]
        if isinstance(ids, bytes):
            ids = ids.decode("utf-8", errors="ignore")
        return str(ids).strip()

    @staticmethod
    def _pack(obj):
        raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return "sf63:" + base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

    @staticmethod
    def _unpack(s):
        s = str(s or "").strip()
        if "$" in s and not s.startswith("sf63:"):
            s = s.split("$", 1)[1]
        if s.startswith("sf63:"):
            try:
                b = s[5:]
                b += "=" * (-len(b) % 4)
                return json.loads(base64.urlsafe_b64decode(b).decode("utf-8"))
            except Exception:
                return {}
        return {}

    @staticmethod
    def _clean_text(s):
        s = _html.unescape(str(s or ""))
        s = re.sub(r"<[^>]+>", " ", s)
        return re.sub(r"\s+", " ", s).strip()

    def _resp_text(self, resp):
        if resp is None:
            return "", 0, {}
        status = getattr(resp, "status_code", None)
        if status is None:
            status = getattr(resp, "status", 0) or 0
        headers = {}
        try:
            headers = dict(getattr(resp, "headers", {}) or {})
        except Exception:
            headers = {}
        text = getattr(resp, "text", "") or ""
        if not text:
            raw = getattr(resp, "content", b"") or b""
            if isinstance(raw, bytes) and raw[:2] == b"\x1f\x8b":
                try:
                    raw = gzip.decompress(raw)
                except Exception:
                    pass
            if isinstance(raw, bytes):
                text = raw.decode("utf-8", errors="ignore")
        return text, int(status or 0), headers

    def _fetch(self, url, referer=None, extra_headers=None):
        headers = dict(self.headers)
        if referer:
            headers["Referer"] = referer
        if extra_headers:
            headers.update(extra_headers)
        self._ensure_session()
        if Spider._cookie:
            headers.setdefault("Cookie", Spider._cookie)
        try:
            resp = self.fetch(url, headers=headers)
        except TypeError:
            resp = self.fetch(url)
        return self._resp_text(resp)

    def _fetch_bytes(self, url, headers):
        try:
            resp = self.fetch(url, headers=headers)
        except TypeError:
            resp = self.fetch(url)
        status = getattr(resp, "status_code", None)
        if status is None:
            status = getattr(resp, "status", 0) or 0
        raw = getattr(resp, "content", b"") or b""
        if not raw:
            text = getattr(resp, "text", "") or ""
            raw = text.encode("utf-8", errors="ignore")
        if isinstance(raw, bytes) and raw[:2] == b"\x1f\x8b":
            try:
                raw = gzip.decompress(raw)
            except Exception:
                pass
        ctype = ""
        try:
            ctype = str(dict(getattr(resp, "headers", {}) or {}).get("Content-Type", ""))
        except Exception:
            pass
        return int(status or 0), raw if isinstance(raw, bytes) else b"", ctype

    # ---------- session / 過盾 ----------
    def _session_path(self):
        if self._session_file:
            return self._session_file
        try:
            base = os.path.dirname(os.path.abspath(__file__))
        except Exception:
            base = "/storage/emulated/0/VodPlus/LocalFiles/py_18"
        self._session_file = os.path.join(base, ".sf63_webview_session.json")
        return self._session_file

    def _ensure_session(self):
        if Spider._cookie_loaded:
            return
        Spider._cookie_loaded = True
        try:
            path = self._session_path()
            if os.path.isfile(path):
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    Spider._cookie = str(data.get("cookie") or "")
                    ua = str(data.get("ua") or "")
                    if ua:
                        self.headers["User-Agent"] = ua
        except Exception:
            pass

    def _save_session(self):
        try:
            if not Spider._cookie:
                return
            tmp = self._session_path() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"cookie": Spider._cookie,
                           "ua": self.headers.get("User-Agent", "")}, f)
            os.replace(tmp, self._session_path())
        except Exception:
            pass

    @staticmethod
    def _is_blocked(text, status):
        body = str(text or "")
        if status in (403, 429, 503) and len(body) < 2000:
            return True
        low = body.lower()
        if len(body) < 30000 and ("just a moment" in low or "cf_chl_opt" in low
                                  or "your request was blocked" in low):
            return True
        return False

    @staticmethod
    def _looks_real(text):
        body = str(text or "")
        if len(body) < 500:
            return False
        low = body.lower()
        return ("loop-video" in body or "single-post" in body
                or "<video" in low or "<iframe" in low
                or ".m3u8" in low or ".mp4" in low
                or "__next_data__" in low)

    def _get_page(self, url, referer=None, allow_webview=True, silent=False):
        text, status, _ = "", 0, {}
        try:
            text, status, _ = self._fetch(url, referer=referer)
        except Exception as e:
            self._log("sf63 stage=fetch err=" + type(e).__name__)
        if status == 200 and text and not self._is_blocked(text, status):
            return text
        self._log("sf63 stage=blocked status=%d len=%d" % (status, len(text or "")))
        if allow_webview:
            try:
                with self._cf_lock:
                    web_html = self._webview_get(url, silent_only=silent)
            except Exception as e:
                self._log("sf63 stage=webview err=" + type(e).__name__)
                web_html = ""
            if web_html and self._looks_real(web_html):
                return web_html
        return text if (status == 200 and text) else ""

    # ---------- 列表 ----------
    def _author_url(self, pg=1, params=None):
        base = "%s/author/%s/" % (self.HOST, self.AUTHOR)
        if int(pg or 1) > 1:
            base += "page/%d/" % int(pg)
        if params:
            qs = "&".join("%s=%s" % (k, quote(str(v), safe=""))
                          for k, v in params.items() if v not in ("", None))
            if qs:
                base += "?" + qs
        return base

    def _parse_cards(self, page_html):
        text = str(page_html or "")
        i = text.find("videos-list")
        if i != -1:
            j = len(text)
            for mark in ('class="pagination', "id=\"sidebar", 'class="sidebar'):
                k = text.find(mark, i)
                if k != -1:
                    j = min(j, k)
            text = text[i:j]
        out, seen = [], set()
        for m in re.finditer(r"<article\b[^>]*data-post-id=\"(\d+)\"[^>]*>(.*?)</article>",
                             text, re.S):
            pid, block = m.group(1), m.group(2)
            if pid in seen:
                continue
            seen.add(pid)
            head = m.group(0)[:1200]
            pic = ""
            pm = re.search(r'data-main-thumb="([^"]+)"', head)
            if pm:
                pic = _html.unescape(pm.group(1))
            if not pic:
                im = re.search(r'<img[^>]+src="([^"]+)"', block)
                pic = _html.unescape(im.group(1)) if im else ""
            href, title = "", ""
            am = re.search(r'<a[^>]+href="([^"]+)"[^>]*title="([^"]*)"', block)
            if am:
                href, title = _html.unescape(am.group(1)), self._clean_text(am.group(2))
            if not title:
                tm = re.search(r'<header[^>]*>.*?<span>(.*?)</span>', block, re.S)
                title = self._clean_text(tm.group(1)) if tm else ""
            slug = ""
            if href:
                slug = urlparse(href).path.strip("/")
            views, rating = "", ""
            vm = re.search(r'class="views"[^>]*>(.*?)</span>', block, re.S)
            if vm:
                views = self._clean_text(vm.group(1))
            rm = re.search(r'class="rating-bar"[^>]*>.*?<span>(.*?)</span>', block, re.S)
            if rm:
                rating = self._clean_text(rm.group(1))
            remarks = " · ".join(x for x in (views, rating) if x)
            if not title:
                continue
            out.append({
                "vod_id": self._pack({"id": int(pid), "slug": slug,
                                      "title": title, "pic": pic,
                                      "remarks": remarks}),
                "vod_name": title,
                "vod_pic": pic,
                "vod_remarks": remarks,
            })
        return out

    def _rest_total(self, path):
        if path in Spider._total_cache:
            return Spider._total_cache[path]
        total = 0
        try:
            text, status, headers = self._fetch(self.HOST + path)
            if status == 200:
                for k, v in headers.items():
                    if k.lower() == "x-wp-total":
                        total = int(v)
        except Exception as e:
            self._log("sf63 stage=rest_total err=" + type(e).__name__)
        Spider._total_cache[path] = total
        return total

    def _rest_posts(self, params):
        qs = "&".join("%s=%s" % (k, quote(str(v), safe="")) for k, v in params.items())
        text, status, headers = self._fetch(
            self.HOST + "/wp-json/wp/v2/posts?" + qs)
        total = 0
        for k, v in headers.items():
            if k.lower() == "x-wp-total":
                try:
                    total = int(v)
                except Exception:
                    total = 0
        items = []
        if status == 200 and text:
            try:
                data = json.loads(text)
            except Exception:
                data = []
            if isinstance(data, list):
                for p in data:
                    title = self._clean_text((p.get("title") or {}).get("rendered", ""))
                    if not title:
                        continue
                    items.append({
                        "vod_id": self._pack({"id": p.get("id"),
                                              "slug": p.get("slug", ""),
                                              "title": title, "pic": "",
                                              "remarks": ""}),
                        "vod_name": title, "vod_pic": "", "vod_remarks": "",
                    })
        return items, total

    def homeContent(self, filter):
        filters = {}
        if filter:
            for c in self.CLASSES:
                filters[c["type_id"]] = [
                    {"key": "sort", "name": "排序", "value": [
                        {"n": "最新", "v": ""}, {"n": "最舊", "v": "asc"}]},
                    {"key": "tag", "name": "標籤", "value":
                        [{"n": "全部", "v": ""}]
                        + self.TAG_FILTERS.get(c["type_id"], [])},
                ]
        return {"class": self.CLASSES, "filters": filters}

    def getHomeContent(self, filter):
        return self.homeContent(filter)

    def homeVideoContent(self):
        try:
            page = self._get_page(self._author_url(1), silent=True)
            items = self._parse_cards(page)
            if not items:
                items, _ = self._rest_posts({"per_page": 20, "_fields": "id,slug,title"})
            return {"list": items[:20]}
        except Exception as e:
            self._log("sf63 stage=home err=" + type(e).__name__)
            return {"list": []}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            page_no = max(1, int(pg or 1))
        except Exception:
            page_no = 1
        ext = self._parse_extend(extend)
        params = {"cat": str(tid)}
        if ext.get("tag"):
            params["tag"] = ext["tag"]
        if ext.get("sort") == "asc":
            params["orderby"] = "date"
            params["order"] = "asc"
        items, pagecount, total = [], 1, 0
        try:
            page = self._get_page(self._author_url(page_no, params))
            items = self._parse_cards(page)
            pages = [int(x) for x in re.findall(r"/page/(\d+)/", page or "")]
            pagecount = max(pages) if pages else page_no
        except Exception as e:
            self._log("sf63 stage=cat err=" + type(e).__name__)
        rest_params = {"per_page": 1, "categories": str(tid), "_fields": "id"}
        if ext.get("tag"):
            tag_id = self._tag_id(ext["tag"])
            if tag_id:
                rest_params["tags"] = tag_id
        total = self._rest_total("/wp-json/wp/v2/posts?" + "&".join(
            "%s=%s" % (k, quote(str(v), safe="")) for k, v in rest_params.items()))
        if ext.get("tag") and total == 0:
            items = []
        if not items and not (ext.get("tag") and total == 0):
            rp = {"per_page": 20, "page": page_no, "categories": str(tid),
                  "_fields": "id,slug,title",
                  "order": "asc" if ext.get("sort") == "asc" else "desc"}
            if rest_params.get("tags"):
                rp["tags"] = rest_params["tags"]
            items, total2 = self._rest_posts(rp)
            total = total or total2
        if total:
            pagecount = max(1, -(-total // 20))
        elif pagecount:
            total = pagecount * 20
        self._log("sf63 stage=cat pg=%d n=%d pc=%d total=%d"
                  % (page_no, len(items), pagecount, total))
        return {"list": items, "page": page_no, "pagecount": pagecount,
                "limit": 20, "total": total}

    def _tag_id(self, slug):
        for values in self.TAG_FILTERS.values():
            for t in values:
                if t.get("v") == slug:
                    return t.get("id", "")
        return ""

    def searchContent(self, key, quick, pg="1"):
        try:
            page_no = max(1, int(pg or 1))
        except Exception:
            page_no = 1
        kw = str(key or "")
        # 作者歸檔 ?s= 不是真搜索（實測回無關卡片），搜索走 REST
        # posts?search=（原樣傳詞），HTML 只作 REST 空時的兜底並按詞過濾
        items, total = self._rest_posts(
            {"per_page": 20, "page": page_no, "search": kw,
             "_fields": "id,slug,title"})
        if not items:
            try:
                page = self._get_page(self._author_url(page_no, {"s": kw}))
                cards = self._parse_cards(page)
                items = [c for c in cards if kw and kw[:2] in c["vod_name"]]
                total = len(items)
            except Exception as e:
                self._log("sf63 stage=search err=" + type(e).__name__)
        pagecount = max(1, -(-total // 20)) if total else page_no
        self._log("sf63 stage=search pg=%d n=%d total=%d" % (page_no, len(items), total))
        return {"list": items, "page": page_no, "pagecount": pagecount,
                "limit": 20, "total": total}

    # ---------- 詳情 ----------
    def _skeleton(self, raw, title="", pic="", remarks=""):
        return {"list": [{
            "vod_id": raw, "vod_name": title or "未知標題", "vod_pic": pic or "",
            "vod_remarks": remarks or "", "vod_content": "",
            "vod_play_from": "默認", "vod_play_url": "正片$" + raw,
        }]}

    def detailContent(self, ids):
        raw = self._norm_ids(ids)
        if not raw:
            return {"list": []}
        info = self._unpack(raw)
        pid = info.get("id")
        if not info and raw.isdigit():
            pid = int(raw)
            info = {"id": pid}
        title = info.get("title", "")
        pic = info.get("pic", "")
        remarks = info.get("remarks", "")
        slug = info.get("slug", "")
        content, vod_class, year = "", "", ""
        if pid:
            try:
                text, status, _ = self._fetch(
                    "%s/wp-json/wp/v2/posts/%s" % (self.HOST, pid))
                if status == 200 and text:
                    p = json.loads(text)
                    title = title or self._clean_text(
                        (p.get("title") or {}).get("rendered", ""))
                    slug = slug or p.get("slug", "")
                    content = self._clean_text(
                        (p.get("excerpt") or {}).get("rendered", ""))
                    year = str(p.get("date", ""))[:4]
                    cats = [self.CAT_NAMES.get(str(c), "") for c in p.get("categories", [])]
                    vod_class = " ".join(c for c in cats if c)
                    tag_ids = [str(t) for t in (p.get("tags") or [])][:12]
                    if tag_ids:
                        ttext, tstatus, _ = self._fetch(
                            "%s/wp-json/wp/v2/tags?include=%s&per_page=20&_fields=name"
                            % (self.HOST, ",".join(tag_ids)))
                        if tstatus == 200 and ttext:
                            names = [self._clean_text(t.get("name", ""))
                                     for t in json.loads(ttext)]
                            vod_class = (vod_class + " " + " ".join(
                                n for n in names if n)).strip()
            except Exception as e:
                self._log("sf63 stage=detail err=" + type(e).__name__)
        if not title and not slug and not pid:
            return self._skeleton(raw)
        play_id = self._pack({"id": pid, "slug": slug, "title": title})
        vod = {
            "vod_id": raw,
            "vod_name": title or "未知標題",
            "vod_pic": pic or "",
            "vod_remarks": remarks or "",
            "vod_year": year,
            "vod_class": vod_class,
            "vod_content": content,
            "vod_play_from": "默認",
            "vod_play_url": "正片$" + play_id,
        }
        return {"list": [vod]}

    # ---------- 播放提取 ----------
    _MEDIA_RE = re.compile(
        r"https?://[^\s\"'<>\\]+?\.(?:m3u8|mp4|flv|webm)(?:\?[^\s\"'<>\\]*)?",
        re.I)

    def _candidates_from_html(self, page_html, base_url):
        text = str(page_html or "")
        pool = []

        def add(url, score=0, src=""):
            u = _html.unescape(str(url or "")).strip().strip("\"'")
            u = u.replace("\\/", "/")
            if u.startswith("//"):
                u = "https:" + u
            if u.startswith("/") and base_url:
                u = urljoin(base_url, u)
            if not u.startswith("http"):
                return
            if not re.search(r"\.(m3u8|mp4|flv|webm)(\?|$)", u, re.I):
                return
            low = u.lower()
            s = score
            if ".m3u8" in low:
                s += 30
            for bad in ("trailer", "preview", "sample", "thumb", "/ads/", "vast"):
                if bad in low:
                    s -= 60
            qm = re.search(r"(2160|1440|1080|720|576|480|360|240)p?", low)
            if qm:
                s += int(qm.group(1)) // 100
            pool.append((s, u, src))

        # L2: video/source/data-* 屬性
        for m in re.finditer(
                r"<(?:video|source)\b[^>]*(?:src|data-src|data-file)=\"([^\"]+)\"",
                text, re.I):
            add(m.group(1), 50, "tag")
        for m in re.finditer(
                r"data-(?:src|file|url|video|stream|hls)=\"([^\"]+)\"", text, re.I):
            add(m.group(1), 40, "data")
        # L2b: 播放器變量 file:/source:/setVideoUrl(...)
        for m in re.finditer(
                r"(?:file|source|src|url|hls|video_url|videoUrl)\s*[:=]\s*[\"']([^\"']+)[\"']",
                text):
            add(m.group(1), 35, "var")
        # L3/L4/L5: 轉義還原後全文正則
        unescaped = text.replace("\\/", "/").replace("\\u002f", "/").replace("\\u002F", "/")
        try:
            unescaped = unescaped.encode("utf-8").decode("unicode_escape")
        except Exception:
            pass
        for m in self._MEDIA_RE.finditer(unescaped):
            add(m.group(0), 10, "regex")
        # L7: packer 解包後再掃
        for m in re.finditer(
                r"eval\(function\(p,a,c,k,e,[dr]\)\{.*?\}\('(.*?)',(\d+),(\d+),'(.*?)'\.split\('\|'\)",
                text, re.S):
            try:
                unpacked = self._unpack_packer(m.group(1), int(m.group(2)),
                                               int(m.group(3)), m.group(4).split("|"))
                for mm in self._MEDIA_RE.finditer(unpacked.replace("\\/", "/")):
                    add(mm.group(0), 25, "packer")
            except Exception:
                pass
        # 去重保最高分，依分排序
        best = {}
        for s, u, src in pool:
            if u not in best or s > best[u][0]:
                best[u] = (s, src)
        ranked = sorted(best.items(), key=lambda kv: -kv[1][0])
        return [(u, s, src) for u, (s, src) in ranked]

    @staticmethod
    def _unpack_packer(p, a, c, k):
        def radix(n, base):
            chars = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
            if n == 0:
                return "0"
            out = ""
            while n:
                out = chars[n % base] + out
                n //= base
            return out
        for i in range(c - 1, -1, -1):
            if i < len(k) and k[i]:
                p = re.sub(r"\b%s\b" % re.escape(radix(i, a)), k[i], p)
        return p

    def _iframe_urls(self, page_html, base_url):
        out = []
        for m in re.finditer(r"<iframe\b[^>]*src=\"([^\"]+)\"", str(page_html or ""), re.I):
            u = _html.unescape(m.group(1)).strip()
            if u.startswith("//"):
                u = "https:" + u
            elif u.startswith("/"):
                u = urljoin(base_url, u)
            if not u.startswith("http"):
                continue
            low = u.lower()
            if any(x in low for x in ("ads", "banner", "pop", "exoclick",
                                      "trafficjunky", "magsrv", "doubleclick")):
                continue
            if u not in out:
                out.append(u)
        return out[:3]

    def _verify_candidate(self, url, referer):
        """回 (ok, duration, header, ad_evidence)。m3u8 算時長，mp4 驗狀態/魔數。"""
        header_sets = [
            {"User-Agent": self.UA},
            {"User-Agent": self.UA, "Referer": referer or (self.HOST + "/")},
            {"User-Agent": self.UA, "Referer": referer or (self.HOST + "/"),
             "Origin": self.HOST},
        ]
        is_m3u8 = ".m3u8" in url.lower()
        for headers in header_sets:
            try:
                status, raw, ctype = self._fetch_bytes(url, headers)
            except Exception:
                continue
            if status not in (200, 206) or not raw:
                continue
            if is_m3u8:
                text = raw.decode("utf-8", errors="ignore")
                if "#EXTM3U" not in text:
                    continue
                durations = [float(x) for x in
                             re.findall(r"#EXTINF:([\d.]+)", text)]
                ad = text.count("#EXT-X-DISCONTINUITY") > 0
                return True, sum(durations), headers, ad
            else:
                if "video" in ctype or raw[4:8] == b"ftyp" or len(raw) > 100000:
                    return True, 0.0, headers, False
        return False, 0.0, header_sets[0], False

    def _proxy_join(self, params):
        try:
            base = str(self.getProxyUrl() or "").strip()
        except Exception:
            base = ""
        if not base:
            return ""
        base = base.rstrip("?&")
        keys = [kv.split("=", 1)[0] for kv in urlparse(base).query.split("&") if kv]
        if "do" not in keys:
            params = "do=py&" + params
        return base + ("&" if "?" in base else "?") + params

    def playerContent(self, flag, id, vipFlags):
        raw = self._norm_ids(id)
        info = self._unpack(raw)
        direct = ""
        if raw.startswith("http") and re.search(r"\.(m3u8|mp4|flv|webm)(\?|$)", raw, re.I):
            direct = raw
        slug = info.get("slug", "")
        pid = info.get("id")
        page_url = ""
        if slug:
            page_url = "%s/%s/" % (self.HOST, slug.strip("/"))
        elif raw.startswith("http"):
            page_url = raw
        elif pid:
            page_url = "%s/?p=%s" % (self.HOST, pid)
        else:
            page_url = self.HOST + "/"

        candidates = []
        if direct:
            candidates.append((direct, 100, "direct"))
        page_html = ""
        if not direct:
            try:
                page_html = self._get_page(page_url, referer=self.HOST + "/")
            except Exception as e:
                self._log("sf63 stage=play_page err=" + type(e).__name__)
            if page_html:
                candidates += self._candidates_from_html(page_html, page_url)
                if not candidates:
                    for iframe in self._iframe_urls(page_html, page_url):
                        try:
                            sub, status, _ = self._fetch(iframe, referer=page_url)
                        except Exception:
                            continue
                        if status == 200 and sub:
                            candidates += self._candidates_from_html(sub, iframe)
        # 去重
        seen, uniq = set(), []
        for u, s, src in candidates:
            if u not in seen:
                seen.add(u)
                uniq.append((u, s, src))
        self._log("sf63 stage=play candidates=%d page_len=%d"
                  % (len(uniq), len(page_html or "")))
        # 驗活：取前 6 候選，m3u8 以時長最長為正片判據
        verified = []
        for u, s, src in uniq[:6]:
            ok, dur, headers, ad = self._verify_candidate(u, page_url)
            self._log("sf63 stage=verify ok=%s dur=%d score=%d src=%s ad=%s"
                      % (ok, int(dur), s, src, ad))
            if ok:
                verified.append((dur, s, u, headers, ad))
        if verified:
            # 有時長者優先且時長最長；全無時長（mp4）取分最高
            with_dur = [v for v in verified if v[0] > 0]
            if with_dur:
                dur, s, u, headers, ad = max(with_dur, key=lambda v: (v[0], v[1]))
            else:
                dur, s, u, headers, ad = max(verified, key=lambda v: v[1])
            if ad and ".m3u8" in u.lower():
                proxy = self._proxy_join("url=" + quote(u, safe=""))
                if proxy:
                    return {"parse": 0, "url": proxy,
                            "header": {"User-Agent": self.UA}}
            return {"parse": 0, "url": u, "header": headers}
        if uniq:
            # 候選存在但本機驗活全滅（防盜鏈/CDN 地域）：交首選直鏈，
            # 不退備用假鏈、不降嗅探（速查17）
            u = uniq[0][0]
            return {"parse": 0, "url": u,
                    "header": {"User-Agent": self.UA, "Referer": page_url}}
        self._ensure_session()
        return {"parse": 1, "url": page_url,
                "header": {"User-Agent": self.UA, "Referer": self.HOST + "/",
                           "Cookie": Spider._cookie or ""}}

    # ---------- localProxy（僅廣告證據清單） ----------
    @staticmethod
    def _parse_param(param):
        if isinstance(param, dict):
            v = param.get("url", "")
            if isinstance(v, list):
                v = v[0] if v else ""
            return str(v or "")
        if isinstance(param, (list, tuple)):
            for item in param:
                if isinstance(item, dict) and item.get("url"):
                    return Spider._parse_param(item)
            return str(param[0]) if param else ""
        s = str(param or "")
        m = re.search(r"(?:^|[?&])url=([^&]+)", s)
        if m:
            return unquote(m.group(1))
        return s

    def localProxy(self, param):
        try:
            target = self._parse_param(param)
            if not re.match(r"^https?://", target, re.I):
                return [502, "text/plain", b"invalid url"]
            status, raw, ctype = self._fetch_bytes(
                target, {"User-Agent": self.UA, "Referer": self.HOST + "/"})
            if status != 200 or not raw:
                return [502, "text/plain", b"fetch failed"]
            text = raw.decode("utf-8", errors="ignore")
            if "#EXTM3U" not in text:
                # KEY/分片等非清單原樣回
                return [200, ctype or "application/octet-stream", raw]
            cleaned = ""
            try:
                cleaned = M3U8AdFilter(self).clean(text, target)
            except Exception as e:
                self._log("sf63 stage=proxy_clean err=" + type(e).__name__)
            if not cleaned:
                cleaned = self._abs_playlist(text, target)
            return [200, "application/vnd.apple.mpegurl",
                    cleaned.encode("utf-8")]
        except Exception as e:
            self._log("sf63 stage=proxy err=" + type(e).__name__)
            return [502, "text/plain", b"proxy error"]

    def _abs_playlist(self, text, source_url):
        out = []
        for line in str(text or "").replace("\r", "").split("\n"):
            s = line.strip()
            if not s:
                continue
            if 'URI="' in s:
                def repl(m):
                    return 'URI="' + urljoin(source_url, m.group(1)) + '"'
                out.append(re.sub(r'URI="([^"]+)"', repl, s))
            elif s.startswith("#"):
                out.append(s)
            else:
                out.append(urljoin(source_url, s))
        return "\n".join(out) + "\n"

    def liveContent(self, url):
        return []

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4|flv|webm)(\?|$)", str(url or ""), re.I))

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    # ---------- 原生 WebView 靜默抽 DOM（avple 路線） ----------
    def _cookie_forms(self, target_url):
        host = urlparse(self.HOST).netloc
        forms = [target_url, self.HOST + "/", self.HOST,
                 "https://www." + host + "/", "https://www." + host]
        seen, out = set(), []
        for u in forms:
            if u and u not in seen:
                seen.add(u)
                out.append(u)
        return out

    @staticmethod
    def _cookie_names(cookie):
        names = []
        for part in str(cookie or "").split(";"):
            name = part.strip().partition("=")[0].strip()
            if name and name not in names:
                names.append(name)
        return names

    def _read_cookies(self, manager, target_url):
        try:
            manager.flush()
        except Exception:
            pass
        merged = {}
        for u in self._cookie_forms(target_url):
            try:
                chunk = str(manager.getCookie(u) or "")
            except Exception:
                chunk = ""
            for part in chunk.split(";"):
                part = part.strip()
                name = part.partition("=")[0].strip()
                if name and "=" in part:
                    merged[name] = part
        return "; ".join(merged.values())

    def _cf_activity(self):
        try:
            from java import jclass
        except Exception:
            def jclass(name):
                import importlib
                mod_name, _, cls_name = name.rpartition(".")
                mod = importlib.import_module(mod_name)
                return getattr(mod, cls_name)

        def is_activity(obj):
            if obj is None:
                return False
            try:
                from android.app import Activity
                return isinstance(obj, Activity)
            except Exception:
                pass
            try:
                return bool(jclass("android.app.Activity").isInstance(obj))
            except Exception:
                return False

        try:
            from java.lang import Class
            cls = Class.forName("android.app.ActivityThread")
            thread = cls.getMethod("currentActivityThread", None).invoke(None, None)
            field = cls.getDeclaredField("mActivities")
            field.setAccessible(True)
            for record in field.get(thread).values().toArray():
                try:
                    rc = record.getClass()
                    paused = rc.getDeclaredField("paused")
                    paused.setAccessible(True)
                    if paused.getBoolean(record):
                        continue
                    af = rc.getDeclaredField("activity")
                    af.setAccessible(True)
                    act = af.get(record)
                    if is_activity(act):
                        return act, "activity"
                except Exception:
                    continue
        except Exception:
            pass
        try:
            from com.fongmi.android.tv import App
            act = App.get().getActivity()
            if is_activity(act):
                return act, "activity"
        except Exception:
            pass
        try:
            from android.app import ActivityThread
            thread = ActivityThread.currentActivityThread()
            acts = getattr(thread, "mActivities", None)
            values = acts.values() if hasattr(acts, "values") else []
            for record in values:
                act = getattr(record, "activity", None)
                if is_activity(act) and not getattr(record, "paused", False):
                    return act, "activity"
        except Exception:
            pass
        try:
            from android.app import ActivityThread
            app = ActivityThread.currentActivityThread().getApplication()
            if app is not None:
                return app, "application"
        except Exception:
            pass
        return None, "none"

    def _webview_get(self, target_url, silent_only=False):
        self._cf_last_reason = ""
        try:
            from java import dynamic_proxy
            try:
                from java import jclass
            except Exception:
                def jclass(name):
                    import importlib
                    mod_name, _, cls_name = name.rpartition(".")
                    if "$" in cls_name:
                        outer, _, inner = cls_name.partition("$")
                        mod = importlib.import_module(mod_name)
                        return getattr(getattr(mod, outer), inner)
                    mod = importlib.import_module(mod_name)
                    return getattr(mod, cls_name)
            from java.lang import Runnable
            from android.webkit import ValueCallback
            from android.os import Handler, Looper
        except Exception as e:
            self._log("sf63 stage=wv_import err=" + type(e).__name__)
            self._cf_last_reason = "import"
            return ""
        wait = threading.Event()
        state = {"html": "", "dialog": None, "done": False, "ticks": 0,
                 "extracting": False, "shown": False, "can_show": False,
                 "reason": ""}
        refs = {}
        self._cf_refs = refs
        try:
            handler = Handler(Looper.getMainLooper())
        except Exception as e:
            self._log("sf63 stage=wv_handler err=" + type(e).__name__)
            self._cf_last_reason = "handler"
            return ""
        outer = self

        def build():
            try:
                act, kind = outer._cf_activity()
                outer._log("sf63 stage=wv_context kind=%s" % kind)
                if act is None or (kind == "activity" and act.isFinishing()):
                    state["reason"] = "no_activity"
                    wait.set()
                    return
                WebView = jclass("android.webkit.WebView")
                WebViewClient = jclass("android.webkit.WebViewClient")
                CookieManager = jclass("android.webkit.CookieManager")
                AlertDialog = jclass("android.app.AlertDialog")
                OnClick = jclass("android.content.DialogInterface$OnClickListener")
                manager = CookieManager.getInstance()
                try:
                    manager.setAcceptCookie(True)
                except Exception:
                    pass
                if Spider._cookie:
                    try:
                        for part in Spider._cookie.split(";"):
                            part = part.strip()
                            if "=" in part:
                                manager.setCookie(outer.HOST, part)
                                manager.setCookie(target_url, part)
                        manager.flush()
                    except Exception:
                        pass
                web = WebView(act)
                refs["web"] = web
                try:
                    manager.setAcceptThirdPartyCookies(web, True)
                except Exception:
                    pass
                settings = web.getSettings()
                for _setter in ("setJavaScriptEnabled", "setDomStorageEnabled",
                                "setDatabaseEnabled", "setLoadWithOverviewMode",
                                "setUseWideViewPort"):
                    try:
                        getattr(settings, _setter)(True)
                    except Exception:
                        pass
                try:
                    ua = str(settings.getUserAgentString() or "")
                    if ua:
                        outer.headers["User-Agent"] = ua
                except Exception:
                    pass
                client = WebViewClient()
                refs["client"] = client
                web.setWebViewClient(client)
                try:
                    density = act.getResources().getDisplayMetrics().density
                except Exception:
                    density = 2.0
                try:
                    ViewGroup = jclass("android.view.ViewGroup")
                    web.setLayoutParams(ViewGroup.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT,
                        int(180 * density + 0.5)))
                except Exception:
                    pass

                def finish(success, reason=""):
                    if state["done"]:
                        return
                    state["done"] = True
                    state["reason"] = reason
                    if success:
                        ck = outer._read_cookies(manager, target_url)
                        if ck:
                            Spider._cookie = ck
                            outer._save_session()
                        outer._log("sf63 stage=wv_html ok=True len=%d names=%d shown=%s"
                                   % (len(state["html"]),
                                      len(outer._cookie_names(ck)),
                                      state["shown"]))
                    try:
                        web.stopLoading()
                        web.destroy()
                    except Exception:
                        pass
                    if state["dialog"] is not None:
                        try:
                            state["dialog"].dismiss()
                        except Exception:
                            pass
                    wait.set()

                def show_dialog():
                    if state["done"] or state["shown"] or not state["can_show"]:
                        return
                    try:
                        state["dialog"].show()
                        state["shown"] = True
                        outer._log("sf63 stage=wv_dialog tick=%d" % state["ticks"])
                    except Exception as e:
                        state["can_show"] = False
                        state["dialog"] = None
                        outer._log("sf63 stage=wv_dialog_fallback err="
                                   + type(e).__name__)

                def extract_html(force=False):
                    if state["done"] or state["extracting"]:
                        return
                    state["extracting"] = True

                    class HtmlCallback(dynamic_proxy(ValueCallback)):
                        def onReceiveValue(self, value):
                            state["extracting"] = False
                            try:
                                raw = str(value or "")
                                try:
                                    html_text = json.loads(raw) if raw else ""
                                except Exception:
                                    html_text = raw
                                if not isinstance(html_text, str):
                                    html_text = str(html_text or "")
                                if outer._looks_real(html_text) and not outer._is_blocked(html_text, 200):
                                    state["html"] = html_text
                                    finish(True)
                                    return
                                if state["ticks"] >= 6:
                                    show_dialog()
                            except Exception as e:
                                outer._log("sf63 stage=wv_grab err="
                                           + type(e).__name__)

                    callback = HtmlCallback()
                    refs["callback"] = callback
                    try:
                        web.evaluateJavascript(
                            "(function(){return document.documentElement.outerHTML;})()",
                            callback)
                    except Exception as e:
                        state["extracting"] = False
                        outer._log("sf63 stage=wv_grab err=" + type(e).__name__)

                class Listener(dynamic_proxy(OnClick)):
                    def __init__(self, positive):
                        super().__init__()
                        self.positive = positive

                    def onClick(self, dialog, which):
                        if self.positive:
                            extract_html(True)
                        else:
                            finish(False, "cancelled")

                class Poll(dynamic_proxy(Runnable)):
                    def run(self):
                        if state["done"]:
                            return
                        state["ticks"] += 1
                        if state["ticks"] >= 2:
                            extract_html(False)
                        if state["done"]:
                            return
                        max_ticks = 18 if silent_only else (
                            130 if state["can_show"] else 36)
                        if state["ticks"] >= max_ticks:
                            finish(False, "timeout" if state["shown"]
                                   else "offscreen_no_html")
                            return
                        handler.postDelayed(self, 700)

                poll = Poll()
                refs["poll"] = poll
                if kind == "activity" and not silent_only:
                    try:
                        positive = Listener(True)
                        negative = Listener(False)
                        refs["listener"] = (positive, negative)
                        builder = AlertDialog.Builder(act)
                        builder.setTitle("驗證（完成後自動關閉）")
                        builder.setView(web)
                        builder.setPositiveButton("完成", positive)
                        builder.setNegativeButton("取消", negative)
                        dialog = builder.create()
                        try:
                            dialog.setCanceledOnTouchOutside(False)
                        except Exception:
                            pass
                        state["dialog"] = dialog
                        refs["dialog"] = dialog
                        state["can_show"] = True
                    except Exception as e:
                        state["can_show"] = False
                        outer._log("sf63 stage=wv_dialog_build err="
                                   + type(e).__name__)
                web.loadUrl(target_url)
                handler.postDelayed(poll, 500)
            except Exception as e:
                outer._log("sf63 stage=wv_context err=" + type(e).__name__)
                if not state["reason"]:
                    state["reason"] = "offscreen_no_html"
                wait.set()

        class BuildImpl(dynamic_proxy(Runnable)):
            def run(self):
                build()

        refs["build"] = BuildImpl()
        try:
            handler.post(refs["build"])
        except Exception as e:
            self._log("sf63 stage=wv_post err=" + type(e).__name__)
            self._cf_last_reason = "handler"
            return ""
        if not wait.wait(20 if silent_only else 95):
            self._log("sf63 stage=wv_poll err=WaitTimeout")
            state["reason"] = state["reason"] or "timeout"
        html_text = state["html"] or ""
        if html_text and self._looks_real(html_text):
            return html_text
        self._cf_last_reason = state["reason"] or "offscreen_no_html"
        self._log("sf63 stage=wv_poll err=NoHtml reason=%s" % self._cf_last_reason)
        return ""


IMAGE_EXT = ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.avif')
VIDEO_EXT = ('.ts', '.m4s', '.mp4', '.aac', '.m4a', '.cmfv', '.cmfa', '.m4v')

# 重建时原样保留在头部的全局标签
_GLOBAL_TAGS = (
    '#EXTM3U', '#EXT-X-VERSION', '#EXT-X-TARGETDURATION', '#EXT-X-MEDIA-SEQUENCE',
    '#EXT-X-DISCONTINUITY-SEQUENCE', '#EXT-X-PLAYLIST-TYPE', '#EXT-X-INDEPENDENT-SEGMENTS',
    '#EXT-X-START', '#EXT-X-I-FRAMES-ONLY',
)


class M3U8AdFilter(object):
    """m3u8 广告分片过滤器。spider 只需提供 getProxyUrl() 与 fetch()。

    getProxyUrl() 必须来自宿主基类 BaseSpider，不要自己实现（见模块头禁令 1）。
    本类通过 _proxy_base() 向 spider 取它，取不到就退化为直接返回原始 URL
    （意味着分片不会被绝对化改写，根相对路径站点会播放失败）。
    """

    def __init__(self, spider=None, need_clean=True, ad_dirs=None, anchor_dirs=None,
                 min_coverage=0.30, long_factor=3.0, long_floor=25.0,
                 max_depth=2, logger=None):
        self.spider = spider
        self.need_clean = bool(need_clean)
        # 已知广告目录 / 已知正片目录（都可为空，留空则动态推导）
        self.ad_dirs = [self._norm_dir(d) for d in (ad_dirs or []) if d]
        self.anchor_dirs = [self._norm_dir(d) for d in (anchor_dirs or []) if d]
        self.min_coverage = float(min_coverage)   # 目录覆盖率门槛
        self.long_factor = float(long_factor)     # 长片判据倍数
        self.long_floor = float(long_floor)       # 长片判据秒数下限
        self.max_depth = int(max_depth)           # 主表/子表递归上限
        self.logger = logger

    # ================= 接入适配层 =================
    def _log(self, data):
        if self.logger:
            try:
                self.logger(data)
            except Exception:
                pass

    def _proxy_base(self):
        sp = self.spider
        if sp is None:
            return ''
        for name in ('getProxyUrl', 'get_proxy_url'):
            fn = getattr(sp, name, None)
            if callable(fn):
                try:
                    return str(fn() or '')
                except Exception:
                    return ''
        return ''

    @staticmethod
    def _resp_status(resp):
        if isinstance(resp, dict):
            v = resp.get('status_code', resp.get('status', 0))
        else:
            v = getattr(resp, 'status_code', None)
            if v is None:
                v = getattr(resp, 'status', 0)
        try:
            return int(v or 0)
        except Exception:
            return 0

    @staticmethod
    def _resp_ctype(resp):
        headers = resp.get('headers') if isinstance(resp, dict) else getattr(resp, 'headers', None)
        try:
            if isinstance(headers, dict):
                for k, v in headers.items():
                    if str(k).lower() == 'content-type':
                        return str(v).split(';')[0].strip()
        except Exception:
            pass
        return ''

    @staticmethod
    def _resp_bytes(resp):
        """二進制 body 多形態：stream iter_content 優先（非 stream content
        在宿主可能為空，sub807 實機），再 content/body/data/raw/text。
        text 為 latin-1 二進制 str 時按 latin-1 還原，不走 utf-8 損壞字節。"""
        if resp is None:
            return b''
        if isinstance(resp, (bytes, bytearray)):
            return bytes(resp)
        if isinstance(resp, str):
            return resp.encode('latin-1', 'ignore') if any(ord(c) > 127 for c in resp) \
                else resp.encode('utf-8', 'ignore')
        it = getattr(resp, 'iter_content', None)
        if callable(it):
            try:
                chunks, total = [], 0
                for chunk in it(8192):
                    if not chunk:
                        continue
                    if isinstance(chunk, str):
                        chunk = chunk.encode('latin-1', 'ignore')
                    chunks.append(bytes(chunk)); total += len(chunk)
                    if total > 33554432:      # 32MB 上限防沙盒 OOM
                        break
                if chunks:
                    return b''.join(chunks)
            except Exception:
                pass
        for name in ('content', 'body', 'data', 'raw', 'text'):
            v = resp.get(name) if isinstance(resp, dict) else getattr(resp, name, None)
            if isinstance(v, (bytes, bytearray)) and v:
                return bytes(v)
            if isinstance(v, str) and v:
                return v.encode('latin-1', 'ignore') if any(ord(c) > 127 for c in v) \
                    else v.encode('utf-8', 'ignore')
        return b''

    def _fetch(self, url, timeout=20, referer=None, range_header=None):
        """回 (status, body_bytes, ctype)。status=0 表示取不到/異常。
        stream=True 優先；宿主 fetch 不接受 stream 參數時退非 stream 重取。"""
        sp = self.spider
        if sp is None:
            return 0, b'', ''
        headers = {}
        for name in ('headers', '_headers'):
            h = getattr(sp, name, None)
            if isinstance(h, dict):
                headers.update(h)
                break
        if referer:
            headers.setdefault('Referer', referer)
            rp = urlparse(referer)
            if rp.scheme and rp.netloc:
                headers.setdefault('Origin', rp.scheme + '://' + rp.netloc)
        if range_header:
            headers['Range'] = range_header
        fn = getattr(sp, 'fetch', None)
        if not callable(fn):
            return 0, b'', ''
        resp = None
        try:
            try:
                resp = fn(url, headers=headers, timeout=timeout, stream=True)
            except TypeError:
                resp = fn(url, headers=headers, timeout=timeout)
        except Exception as e:
            if type(e).__name__ == 'SSLError':
                try:
                    import requests as _rq
                    import urllib3 as _u3
                    _u3.disable_warnings()
                    resp = _rq.get(url, headers=headers, timeout=timeout,
                                   verify=False, stream=True)
                except Exception:
                    resp = None
                if resp is None:
                    try:
                        import ssl as _ssl
                        import urllib.request as _ur
                        ctx = _ssl.create_default_context()
                        ctx.check_hostname = False
                        ctx.verify_mode = _ssl.CERT_NONE
                        _x = _ur.urlopen(_ur.Request(url, headers=headers),
                                         timeout=timeout, context=ctx)
                        _b = _x.read()

                        class _R(object):
                            pass

                        resp = _R()
                        resp.content = _b
                        resp.status_code = getattr(_x, 'status', 200)
                    except Exception:
                        return 0, b'', ''
            else:
                return 0, b'', ''
        if resp is None:
            return 0, b'', ''
        body = self._resp_bytes(resp)
        if not body:
            # stream 取空：換非 stream 重取一次（宿主形態差異）
            try:
                resp2 = fn(url, headers=headers, timeout=timeout)
                body2 = self._resp_bytes(resp2)
                if body2:
                    return self._resp_status(resp2), body2, self._resp_ctype(resp2)
            except Exception:
                pass
        return self._resp_status(resp), body, self._resp_ctype(resp)

    # ================= 工具 =================
    @staticmethod
    def _norm_dir(d):
        d = str(d or '').strip()
        if not d:
            return ''
        return d if d.endswith('/') else d + '/'

    @staticmethod
    def _path(url, source_url):
        u = url if url.startswith(('http://', 'https://')) else urljoin(source_url, url)
        return urlparse(u).path

    @staticmethod
    def _parse_duration(line):
        m = re.match(r'#EXTINF:\s*([\d.]+)', line or '')
        if not m:
            return None
        try:
            return float(m.group(1))
        except Exception:
            return None

    @staticmethod
    def _join_proxy(base, params):
        """單問號、單 do=py 拼接：base 尾 ?/& 先剝，do=py 按 query 鍵精確判
        （子串判會把 xdo=py 誤認已含）。"""
        base = str(base or '').strip().rstrip('?&')
        if not base:
            return ''
        keys = [kv.split('=', 1)[0] for kv in urlparse(base).query.split('&') if kv]
        if 'do' not in keys:
            params = 'do=py&' + params
        return base + ('&' if '?' in base else '?') + params

    @staticmethod
    def _abs(url, source_url):
        """相對行絕對化 + token query 傳播：相對行無 query 而清單 URL 帶
        簽名 query 時補上（7mmtv：variant/分片/KEY 丟 token 回源 403）。
        絕對行不動（自帶簽名，補 query 反而破壞）。"""
        u = str(url or '').strip()
        if u.startswith(('http://', 'https://')):
            return u
        full = urljoin(source_url, u)
        sq = urlparse(source_url).query
        if sq and not urlparse(full).query:
            full += '?' + sq
        return full

    def proxy_url(self, url, depth=0):
        """生成代理地址。已编码字符不再二次编码，避免签名 URL 失效。"""
        u = str(url or '').strip().replace('\\/', '/')
        base = self._proxy_base()
        if not base:
            return u
        params = 'url=' + quote(u, safe='')
        if depth:
            params += '&d=%d' % int(depth)
        return self._join_proxy(base, params) or u

    # ================= 取证（第 0 步）=================
    def probe(self, text, source_url):
        """不上代理也能先看清结构：返回证据 dict，据此决定 need_clean。"""
        lines = self._lines(text)
        evidence = {
            'segment_count': 0, 'is_multi_bitrate': False, 'is_fake_image_stream': False,
            'dirs': {}, 'key_uris': [], 'suspicious_ad_dirs': [], 'anchor_dirs': [],
            'dur_median': None, 'cue_segments': 0,
        }
        if any(l.startswith('#EXT-X-STREAM-INF') for l in lines):
            evidence['is_multi_bitrate'] = True
            evidence['sub_streams'] = [l for l in lines if not l.startswith('#') and '.m3u8' in l.lower()]
        pre, entries, _ = self._split(lines)
        evidence['segment_count'] = len(entries)
        if not entries:
            return evidence

        counter = self._dir_counter(entries, source_url)
        evidence['dirs'] = dict(sorted(counter.items(), key=lambda kv: -kv[1]))
        total = len(entries) or 1
        evidence['is_fake_image_stream'] = self._is_image_stream(entries, source_url)
        evidence['key_uris'] = [self._tag_uri(t) for t in pre + [x for e in entries for x in e['tags']]
                                if t.startswith(('#EXT-X-KEY', '#EXT-X-MAP')) and 'URI=' in t]
        evidence['cue_segments'] = sum(1 for e in entries if e.get('cue'))
        anchors, strength = self._resolve_anchors(entries, source_url, evidence['is_fake_image_stream'], pre)
        evidence['anchor_dirs'] = anchors
        evidence['anchor_strength'] = strength
        evidence['suspicious_ad_dirs'] = [d for d, c in counter.items()
                                          if d not in anchors and not any(d.startswith(a) for a in anchors)]
        durs = sorted(e['dur'] for e in entries
                      if e.get('dur') and any(self._path(e['url'], source_url).startswith(a) for a in anchors))
        evidence['dur_median'] = durs[len(durs) // 2] if durs else None
        evidence['need_clean'] = bool(evidence['suspicious_ad_dirs'] or evidence['is_fake_image_stream']
                                      or evidence['cue_segments'])
        return evidence

    @staticmethod
    def _tag_uri(tag):
        m = re.search(r'URI="([^"]+)"', tag or '')
        return m.group(1) if m else ''

    # ================= 解析 =================
    @staticmethod
    def _lines(text):
        return [l.strip() for l in str(text or '').replace('\r', '').split('\n') if l.strip()]

    def _split(self, lines):
        """拆成 (头部全局标签, 分片条目, 尾部标签)。

        关键点：分片之间出现的标签（KEY / MAP / DISCONTINUITY / CUE）属于**下一条**分片，
        不能丢到尾部，否则中途换 KEY 的流会整段解不开。
        """
        pre, entries, pending = [], [], []
        cur_inf, cur_tags = None, []
        cue_on = False
        seen_entry = False

        for line in lines:
            if line.startswith('#'):
                if line.startswith('#EXTINF'):
                    if cur_inf is not None:          # 缺媒体行的残条，丢弃
                        cur_inf, cur_tags = None, []
                    cur_inf = line
                    continue
                if cur_inf is not None:              # EXTINF 之后的标签归本条分片
                    cur_tags.append(line)
                elif seen_entry:                     # 分片之间的标签归下一条分片
                    pending.append(line)
                else:                                # 首个 EXTINF 之前：全局头
                    pre.append(line)
                if line.startswith('#EXT-X-CUE-OUT'):
                    cue_on = True
                elif line.startswith('#EXT-X-CUE-IN'):
                    cue_on = False
                continue

            # 媒体行
            if cur_inf is None:
                pre.append(line)                     # 少见的伪 m3u：无 EXTINF 的裸地址
                continue
            entries.append({'dur': self._parse_duration(cur_inf), 'inf': cur_inf,
                            'tags': pending + cur_tags, 'url': line, 'cue': cue_on})
            seen_entry = True
            pending, cur_inf, cur_tags = [], None, []

        trailer = pending + cur_tags
        # cue 标记过半时不可信，整体作废（防止把正片当广告区间）
        if entries:
            cue_n = sum(1 for e in entries if e['cue'])
            if cue_n * 2 >= len(entries):
                for e in entries:
                    e['cue'] = False
        return pre, entries, trailer

    def _dir_counter(self, entries, source_url):
        counter = {}
        for e in entries:
            d = posixpath.dirname(self._path(e['url'], source_url))
            if d and d != '/':
                d += '/'
                counter[d] = counter.get(d, 0) + 1
        return counter

    def _is_image_stream(self, entries, source_url):
        """强证据：有图片后缀分片且无视频后缀分片。不做域名特征猜测。"""
        has_video = has_image = False
        for e in entries:
            p = self._path(e['url'], source_url).lower()
            if p.endswith(VIDEO_EXT):
                has_video = True
            elif p.endswith(IMAGE_EXT):
                has_image = True
        return has_image and not has_video

    def _resolve_anchors(self, entries, source_url, is_img, pre=None):
        """返回 (锚点目录列表, 强度)。强度: config/key/dir/weak/none"""
        if self.anchor_dirs:
            return self.anchor_dirs, 'config'
        if not entries:
            return [], 'none'
        total = len(entries)
        counter = self._dir_counter(entries, source_url)
        if not counter:
            return [], 'none'

        # 强锚点：KEY / MAP 目录。多条 KEY 时取覆盖分片最多的那条，
        # 否则广告段自带的 KEY 目录会被误当成锚点（把广告一起放行）。
        key_dirs = []
        tags_all = list(pre or []) + [t for e in entries for t in e['tags']]
        for t in tags_all:
            if t.startswith(('#EXT-X-KEY', '#EXT-X-MAP')) and 'URI=' in t:
                kp = self._path(self._tag_uri(t), source_url)
                kd = posixpath.dirname(kp)
                if kd and kd != '/':
                    key_dirs.append(kd + '/')
        if key_dirs:
            best, best_n = None, 0
            for kd in sorted(set(key_dirs)):
                n = sum(1 for e in entries if self._path(e['url'], source_url).startswith(kd))
                if n > best_n:
                    best, best_n = kd, n
            if best:
                return [best], 'key'

        # 覆盖率锚点：以占比最高的目录为主锚点，
        # 同层数量不低于主目录一半的（分库正片）以及其子/父目录一并纳入。
        # 广告目录通常只占零头，不会进来；万一进来也是漏广告，不会误杀。
        top = max(counter.items(), key=lambda kv: kv[1])[0]
        topn = counter[top]
        anchors = [top]
        for d, c in counter.items():
            if d == top:
                continue
            if c * 2 > topn or d.startswith(top) or top.startswith(d):
                anchors.append(d)
        if anchors == [top] and topn * 2 < total:
            # 主目录都不到一半 -> 结构太散，退化为弱锚点
            return sorted(set(anchors)), 'weak'
        return sorted(set(anchors)), 'dir'

    # ================= 主入口 =================
    def clean(self, text, source_url, depth=0):
        lines = self._lines(text)
        if not lines:
            return '#EXTM3U\n'

        # 主表：子流改代理地址，音轨 / I-FRAME 的 URI 也要处理
        if any(l.startswith('#EXT-X-STREAM-INF') for l in lines):
            return self._rewrite_master(lines, source_url, depth)

        pre, entries, trailer = self._split(lines)
        if not entries:
            return '\n'.join(self._rewrite_tag(l, source_url) for l in lines) + '\n'

        is_img = self._is_image_stream(entries, source_url)
        anchors, strength = self._resolve_anchors(entries, source_url, is_img, pre)
        check = {'url': lambda u: self._path(u, source_url)}
        ctx = {'ad_dirs': self.ad_dirs, 'anchors': anchors, 'median': None,
               'path': check['url']}

        # 时长基线：只统计锚点内分片
        durs = sorted(e['dur'] for e in entries
                      if e.get('dur') and (not anchors or any(check['url'](e['url']).startswith(a) for a in anchors)))
        ctx['median'] = durs[len(durs) // 2] if durs else None

        last_idx = len(entries) - 1
        reasons, kept = {}, []
        for i, e in enumerate(entries):
            r = self._decide(e, ctx, i == last_idx)
            if r:
                reasons[r] = reasons.get(r, 0) + 1
            else:
                kept.append(e)

        removed = len(entries) - len(kept)

        # 误杀保护：一条不留、或滤掉一半以上 -> 整体回退
        if removed:
            suspicious = (not kept) or (removed * 2 >= len(entries))
            if suspicious:
                self._log({'stage': 'clean', 'fallback': 'no_filter', 'removed': removed,
                           'kept': len(kept), 'anchor': anchors, 'strength': strength,
                           'reasons': reasons})
                return '\n'.join(self._rewrite_tag(l, source_url) for l in lines) + '\n'
            self._log({'stage': 'clean', 'removed': removed, 'kept': len(kept),
                       'anchor': anchors, 'strength': strength, 'image': is_img,
                       'reasons': reasons})

        out = [t for t in pre if t.split(':')[0] in _GLOBAL_TAGS]
        if not out or out[0] != '#EXTM3U':
            out.insert(0, '#EXTM3U')

        cur_key, cur_map = self._initial_state(pre)
        emit_key, emit_map = None, None
        for e in entries:
            k, m = self._scan_state(e['tags'])
            if k is not None:
                cur_key = k
            if m is not None:
                cur_map = m
            if e not in kept:
                continue                                  # 状态照样更新，只是不输出
            if cur_key and cur_key != emit_key:
                out.extend(self._rewrite_tag(t, source_url) for t in cur_key)
                emit_key = cur_key
            if cur_map and cur_map != emit_map:
                out.append(self._rewrite_tag(cur_map, source_url))
                emit_map = cur_map
            out.append(e['inf'])
            out.extend(self._rewrite_tag(t, source_url) for t in e['tags']
                       if not t.startswith(('#EXT-X-KEY', '#EXT-X-MAP',
                                            '#EXT-X-CUE-', '#EXT-X-SCTE35')))
            out.append(self._abs(e['url'], source_url))

        for t in trailer:
            if t.startswith(_GLOBAL_TAGS):
                out.append(self._rewrite_tag(t, source_url))
        if not any(t.startswith('#EXT-X-ENDLIST') for t in out) and any(
                t.startswith('#EXT-X-ENDLIST') for t in lines):
            out.append('#EXT-X-ENDLIST')

        return '\n'.join(self._dedup(out)) + '\n'

    def _decide(self, e, ctx, is_last):
        if e.get('cue'):
            return 'cue'
        p = ctx['path'](e['url'])
        if self.ad_dirs and any(p.startswith(d) for d in self.ad_dirs):
            return 'ad_dir'
        if ctx['anchors'] and not any(p.startswith(a) for a in ctx['anchors']):
            return 'off_anchor'
        dur, median = e.get('dur'), ctx.get('median')
        if median and dur is not None and not is_last:
            if dur > max(median * self.long_factor, self.long_floor):
                return 'long'
            if dur < min(2.0, median * 0.25):
                return 'short'
        return None

    @staticmethod
    def _scan_state(tags):
        key, mp = None, None
        for t in tags:
            if t.startswith('#EXT-X-KEY'):
                if key is None:
                    key = [t]
                else:
                    key.append(t)
            elif t.startswith('#EXT-X-MAP'):
                mp = t
        return key, mp

    @staticmethod
    def _initial_state(pre):
        key_lines, mp = [], None
        for t in pre:
            if t.startswith('#EXT-X-KEY'):
                if not key_lines or not key_lines[-1].startswith('#EXT-X-KEY'):
                    key_lines = [t]
                else:
                    key_lines.append(t)
            elif t.startswith('#EXT-X-MAP'):
                mp = t
        return (key_lines or None), mp

    def _rewrite_master(self, lines, source_url, depth):
        out = []
        for line in lines:
            if line.startswith('#'):
                if 'URI="' in line:
                    def repl(m):
                        full = self._abs(m.group(1), source_url)
                        if '.m3u8' in full.lower() and depth < self.max_depth:
                            return 'URI="' + self.proxy_url(full, depth + 1) + '"'
                        return 'URI="' + full + '"'
                    line = re.sub(r'URI="([^"]+)"', repl, line)
                out.append(line)
                continue
            child = self._abs(line, source_url)
            if '.m3u8' in child.lower() and depth < self.max_depth:
                out.append(self.proxy_url(child, depth + 1))
            else:
                out.append(child)
        return '\n'.join(out) + '\n'

    def _rewrite_tag(self, line, source_url):
        """KEY/MAP 的 URI 走代理包裹（小文件，代理回源帶 spider headers，
        防 KEY 防盜鏈 403）；其餘 URI 與媒體行絕對化 + token 傳播。
        分片不包裹（法則30：直連，防代理串行逾時/OOM）。"""
        if 'URI="' in line:
            wrap = line.startswith(('#EXT-X-KEY', '#EXT-X-MAP'))
            def repl(m):
                full = self._abs(m.group(1), source_url)
                return 'URI="' + (self.proxy_url(full) if wrap else full) + '"'
            return re.sub(r'URI="([^"]+)"', repl, line)
        if line and not line.startswith('#'):
            return self._abs(line, source_url)
        return line

    @staticmethod
    def _dedup(lines):
        """清孤立噪声：连续 DISCONTINUITY、METHOD=NONE、断层 PDT。"""
        noise = ('#EXT-X-DISCONTINUITY', '#EXT-X-KEY:METHOD=NONE')
        out = []
        for i, line in enumerate(lines):
            if line in noise:
                prev = out[-1] if out else ''
                nxt = lines[i + 1] if i + 1 < len(lines) else ''
                if prev in noise or not nxt or nxt.startswith('#EXT-X-ENDLIST'):
                    continue
            out.append(line)
        while len(out) > 1 and out[-1] in noise:
            out.pop()
        return out

    # ================= localProxy =================
    def local_proxy(self, param):
        """三元組 [code, ctype, bytes] 契約；全包裹永不回 500，
        失敗一律 502。Range 透傳、206 保留。"""
        try:
            target, depth, range_header = self._parse_param(param)
            if not target or not re.match(r'^https?://', target, re.I):
                return [502, 'text/plain', b'invalid url']
            status, content, ctype = self._fetch(target, timeout=20,
                                                 range_header=range_header)
            if status not in (200, 206) or not content:
                # 二次尝试：带 Referer 再拉一次（不少 CDN 首次裸拉 403）
                p = urlparse(target)
                status, content, ctype = self._fetch(
                    target, timeout=20, range_header=range_header,
                    referer=p.scheme + '://' + p.netloc + '/')
            if status not in (200, 206) or not content:
                self._log({'stage': 'localProxy', 'status': status})
                return [502, 'text/plain', b'fetch failed']
            head = content[:1024].lstrip(b'\xef\xbb\xbf').lstrip()
            if head.startswith(b'#EXTM3U'):
                text = content.decode('utf-8', 'ignore')
                return [200, 'application/vnd.apple.mpegurl',
                        self.clean(text, target, depth).encode('utf-8')]
            if head[:15].lower().startswith((b'<!doctype', b'<html')):
                # 200 錯誤頁冒充 KEY/分片：拒收，防播放器拿 HTML 解密
                self._log({'stage': 'localProxy', 'status': status, 'html_body': True})
                return [502, 'text/plain', b'html body']
            # KEY / MAP / 分片原样透传；206 保留
            return [status, ctype or 'application/octet-stream', content]
        except Exception as e:
            self._log({'stage': 'localProxy', 'error': type(e).__name__})
            return [502, 'text/plain', b'proxy error']

    @staticmethod
    def _parse_param(param):
        """param 多形態：dict / query string / bytes，值 list/tuple/bytes。
        回 (target, depth, range_header)。target 已是 http 絕對址時不再
        unquote（宿主已解一層，再解破壞簽名 %XX）；整串編碼形態才解一次。"""
        raw = {}
        if isinstance(param, (bytes, bytearray)):
            param = bytes(param).decode('utf-8', 'ignore')
        if isinstance(param, dict):
            raw = dict(param)
        elif isinstance(param, str):
            raw = dict(parse_qsl(param.lstrip('?'), keep_blank_values=True))
        out = {}
        for k, v in raw.items():
            if isinstance(k, (bytes, bytearray)):
                k = bytes(k).decode('utf-8', 'ignore')
            if isinstance(v, (list, tuple)):
                v = v[0] if v else ''
            if isinstance(v, (bytes, bytearray)):
                v = bytes(v).decode('utf-8', 'ignore')
            out[str(k)] = '' if v is None else str(v)
        target = out.get('url') or out.get('source') or ''
        if target and '://' not in target and '%' in target:
            target = unquote(target)
        try:
            depth = int(out.get('d') or 0)
        except Exception:
            depth = 0
        range_header = out.get('range') or out.get('Range') or None
        return target, depth, range_header
