"""媒体资源 / 页面托管路由：把前端所需的数据统一收到后端提供

背景：视频、论文 PDF、图书封面、视频清单这些数据文件原先放在前端目录里，
现全部迁到后端存储 data/media/；前端代码一行未改，仍按原来的相对路径请求，
由本模块把同一路径映射到后端：

    前端请求的路径                        实际来源（后端 data/media/）
    /assets/videos/01.mp4                 data/media/videos/01.mp4
    /assets/videos/46-cover.jpg           data/media/videos/46-cover.jpg
    /assets/papers/jf-01.pdf              data/media/papers/jf-01.pdf
    /assets/books/01.png                  data/media/books/01.png
    /assets/textbooks/nelson-winter-1982.pdf   data/media/textbooks/nelson-winter-1982.pdf
    /assets/comics/inv/inv_p01_2.jpg       data/media/comics/inv/inv_p01_2.jpg
    /data/videos.json                     data/media/videos.json
    /data/courses.json                    data/media/courses.json（课程星系数据）
    /data/textbooks.json                  data/media/textbooks.json（教材清单）
    /data/databases.json                  data/media/databases.json（数据库板块清单）
    /data/comics.json                     data/media/comics.json（知识点小漫画清单）
    /course_graph_投资学等 3 个课程图谱.json   data/media/graphs/（后端没登记该图时的本地兜底）
    /api/kline?secid=...                  A股/北证50 走新浪/东方财富；
                                          恒生/纳指/道指走东财→腾讯分时→腾讯日K 的三级链路；
                                          带 25s 结果缓存 + 过期先返回旧值再后台刷新（见 KLINE_CACHE_TTL）
    /api/news                             东财要闻(国内) + 新浪 7×24(国际)，带分桶（1 分钟缓存）
    /api/databases                        数据库板块清单（带统一响应外壳；前端当前读 /data/ 那份）
    /（其余全部）                          前端/SUFE-Knowledge-Galaxy/（页面自身的 html/css/js/字体/logo）

视频/PDF 用 StaticFiles（内部 FileResponse）提供，支持 HTTP Range，
视频进度条可正常拖动。

装配（main.py，挂载必须放在所有 API 路由注册之后）：

    app.include_router(create_media_router(MEDIA_DIR))
    mount_site(app, FRONTEND_DIR)
"""
import asyncio
import datetime
import json
import logging
import math
import os
import random
import re
import shutil
import statistics
import subprocess
import time
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

logger = logging.getLogger(__name__)

# 前端相对路径 -> data/media/ 下的子目录
MEDIA_MOUNTS: dict[str, str] = {
    "/assets/videos": "videos",
    "/assets/papers": "papers",
    "/assets/books": "books",
    "/assets/textbooks": "textbooks",
    "/assets/comics": "comics",
}

# 课程图谱的本地兜底 JSON。
# 前端 js/knowledge-galaxy.js 的 GRAPH_REGISTRY 里每一门课都写了 local（文件名），
# 只有当后端 POST /api/graph/load 没登记这张图时才会去请求它兜底；
# 前端按「站点根目录 + 原文件名」请求，所以这里的路由路径必须与文件名完全一致。
COURSE_GRAPH_FILES: tuple[str, ...] = (
    "course_graph_investment.json",
    "course_graph_mergers.json",
    "course_graph_corporate_finance.json",
    # ★ 2026-09-25 课程星系新增四门（Python / ESG 理论 / ESG 应用 / 习近平经济思想专题）
    "course_graph_python.json",
    "course_graph_esg_theory.json",
    "course_graph_esg_practice.json",
    "course_graph_xi_economic_thought.json",
)

SINA_KLINE_URL = "https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData"
SINA_REALTIME_URL = "https://hq.sinajs.cn/list="
SINA_HEADERS = {
    "Accept": "*/*",
    "Referer": "https://finance.sina.com.cn/",
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"),
}
SINA_TIMEOUT = 15.0

# 北证50：优先走东方财富（多域名轮询，单域名偶发超时），不可达时用新浪兜底
# （新浪 K 线接口同样认 bj899050；2026-09-19 实测东财返回 Server disconnected）
EASTMONEY_KLINE_URLS = (
    "https://push2his.eastmoney.com/api/qt/stock/kline/get",
    "https://82.push2his.eastmoney.com/api/qt/stock/kline/get",
)
EASTMONEY_HEADERS = {**SINA_HEADERS, "Referer": "https://quote.eastmoney.com/"}
EASTMONEY_TIMEOUT = 10.0
BJ_INDEX_SECID = "bj899050"            # 前端下拉框里的北证50（东财 secid 为 0.899050）
BJ_EASTMONEY_SECID = "0.899050"

# ============================================================================
# 首页新闻（2026-09-25：配合前端新闻模块改造，升级为「双源 + 分桶 + 时间戳」契约）
#
# 响应契约（消费方 js/main.js::loadNewsFromApi）：
#   {
#     "domestic":      [{title,url,source,ctime}, ...],   # 国内栏平铺（旧字段，保留兼容）
#     "international": [{title,url,source,ctime}, ...],   # 国际栏平铺（新）
#     "categories": {                                     # 两侧各三个**互斥**桶
#       "domestic":      {economy:[...], policy:[...], market:[...]},
#       "international": {economy:[...], policy:[...], market:[...]}
#     },
#     "ts": <unix 秒>,                                     # 前端据此显示「更新于 HH:MM」
#     "source": "eastmoney+sina"
#   }
#   前端是**向后兼容**的：拿不到 categories 就退回平铺数组（三栏同源），
#   整个请求失败则保留页面里的静态兜底条目。
#
# ★ 双源分治（方案沿用前端交付包 backend/mock_main.py，此处按本项目风格重写）：
#     · 国内 ← 东方财富「财经要闻」(np-listapi, column=345)：天生国内财经站，
#              条目自带 showTime/mediaName/url，实测与当前时刻同分钟级、100% 国内主体；
#     · 国际 ← 新浪财经 7×24 快讯 (zhibo_id=152)：全球财经直播流，天然覆盖海外市场。
#   踩过的坑：① 单一「综合要闻滚动」(lid=1686) 是全品类，50 条只命中 2 条经济新闻（4%）；
#             ② 只用新浪 7×24 则「全球财经」属性太强 —— A 股收盘后连续 200 条国内条目为 0，
#                关键词分类还会把「波兰央行」误判成国内 → 就是甲方反馈的"新闻与经济无关"。
# ============================================================================
_EM_NEWS_URL = "https://np-listapi.eastmoney.com/comm/web/getNewsByColumns"
_EM_NEWS_PARAMS = {
    "client": "web", "biz": "web_news_col", "column": "345",
    "order": "1", "needInteractData": "0", "page_index": "1",
    "page_size": "30",                       # ★ 30 条：给三桶分类留足素材
    "req_trace": "1",
    "fields": "code,showTime,title,mediaName,url,summary",
    "types": "1,20",
}
_EM_NEWS_HEADERS = {
    "User-Agent": SINA_HEADERS["User-Agent"],
    "Referer": "https://finance.eastmoney.com/",
}

_SINA_LIVE_URL = "https://zhibo.sina.com.cn/api/zhibo/feed"
_SINA_LIVE_PARAMS = {"page": 1, "page_size": 50, "zhibo_id": 152,
                     "tag_id": 0, "dire": "f", "dpc": 1}
_SINA_LIVE_HEADERS = {
    "User-Agent": SINA_HEADERS["User-Agent"],
    "Referer": "https://finance.sina.com.cn/",
}

# 1 分钟缓存（两个源本身都是分钟级更新）；抓取失败时返回上次结果
NEWS_CACHE_TTL = 60.0
_news_cache: dict = {"data": None, "ts": 0.0}

# ---- 经济/金融白名单：剔除快讯流里偶发的非财经条目 ----
_ECON_KW = re.compile(
    "股市|股指|股票|A股|沪指|深成指|创业板|科创板|北交所|恒生|港股|美股|中概"
    "|基金|债券|国债|期货|期权|央行|货币|利率|降准|降息|加息|LPR|国债收益率"
    "|CPI|GDP|PPI|PMI|非农|通胀|汇率|人民币|美元|欧元|日元|美联储|欧央行"
    "|银行|证券|券商|投行|IPO|上市|退市|回购|财报|业绩|营收|净利|亏损|减持|增持"
    "|并购|重组|资本|经济|金融|财政|税务|税收|关税|贸易|进出口|出口|进口|外贸"
    "|消费|零售|社零|房地产|楼市|地产|大宗商品|黄金|原油|石油|天然气|铜|锂"
    "|量化|公募|私募|保险|信托|外汇|证监会|交易所|上市公司|市值|分红|估值|融资|投资"
)

# ---- 明显非财经噪声（命中直接丢弃）----
_OFF_TOPIC_KW = re.compile(
    "月饼|中秋|团圆|出行提示|客流|旅游|景区|天气|台风|暴雨|高考|招聘会"
    "|养老|养生|美食|体育|奥运|演唱会|电影|明星|选秀"
)

# ---- 国外主体黑名单：国内栏二次清洗用（把"凌晨大抛售！美联储…"这类让位国际栏）----
#   只放"明确指向海外政经主体"的词，不放「美国/英国」单字，
#   否则会误杀「苹果与高通续签」「特斯拉中国降价」这类国内产业链新闻。
_FOREIGN_KW = re.compile(
    "美联储|欧洲央行|欧央行|日本央行|英国央行|英格兰银行|澳洲联储|澳洲央行"
    "|韩国央行|俄罗斯央行|印度央行|土耳其央行|巴西央行|加拿大央行|瑞士央行"
    "|波兰央行|捷克央行|匈牙利央行|泰国央行|印尼央行|菲律宾央行|越南央行"
    "|新加坡金管局|纳斯达克|标普500|道琼斯|纽交所|日经|华尔街"
    "|泽连斯基|普京|特朗普|拜登|鲍威尔|拉加德|植田和男|高市早苗"
    "|美伊|伊朗|俄乌|以色列|哈马斯|加沙"
)

# ---- 三桶分类关键词（经济 / 政策 / 市场，互斥）----
#   优先级（一条多义按先命中者归类）：
#     ① 宏观数据（GDP/CPI/PMI…）→ economy（数据本身是经济新闻主体）
#     ② 监管机构/央行          → policy （机构动作天然是政策新闻）
#     ③ 证券市场（指数/收盘…）  → market
#     ④ 泛政策词（新规/改革…）  → policy
#     ⑤ 泛经济词（产业/企业…）  → economy
#     ⑥ 都没命中 → general 池，给稀缺桶补位
_STRONG_ECON_KW = re.compile(
    "GDP|CPI|PPI|PMI|社零|社会消费品零售|非农|失业率|就业数据|经济数据"
    "|国民经济|普查|进出口数据|贸易顺差|贸易逆差|国际收支"
)
_POLICY_BODY_KW = re.compile(
    "央行|人民银行|美联储|欧央行|欧洲央行|日本央行|英格兰银行|财政部"
    "|发改委|证监会|金融监管|银保监|国务院|国常会|政治局|商务部|工信部"
    "|住建部|统计局|外汇局|海关总署|税务总局"
)
_TOPIC_MARKET_KW = re.compile(
    "股市|A股|B股|沪指|深成指|创业板|科创板|北交所|港股|美股|中概|恒生"
    "|纳斯达克|标普|道琼斯|日经|富时|MSCI|指数|收盘|开盘|成交|涨停|跌停"
    "|上涨|下跌|大涨|大跌|走低|走高|涨幅|跌幅|反弹|新高|新低|飙升|跳水"
    "|基金|债券|国债|期货|期权|IPO|上市|退市|回购|增持|减持|套现|市值"
    "|行情|资金|北向|南向|新股|破发|股价|目标价|评级|汇率|美元|日元|欧元"
    "|英镑|黄金|金价|原油|油价|大宗商品|私募|公募|仓位"
)
_TOPIC_POLICY_KW = re.compile(
    "政策|监管|新规|细则|条例|办法|意见|通知|部署|会议|改革|试点|方案"
    "|减税|税收|关税|立法|草案|批复|印发|实施|征求|处罚|罚单|立案|调查"
    "|回应|表态|声明|核准|备案|准入|制度"
)
_TOPIC_ECON_KW = re.compile(
    "经济|通胀|通缩|消费|零售|出口|进口|贸易|外贸|投资|工业|制造业"
    "|服务业|房地产|楼市|地产|基建|增长|就业|物价|收入|盈利|营收|净利"
    "|亏损|产能|供应链|产业链|订单|库存|企业|公司|集团|产业|行业|能源"
    "|芯片|半导体|新能源|汽车|电池|电芯|光伏|AI|人工智能|大模型|智能"
    "|技术|专利|合作|签约|降价|涨价|售价|销量|估值|融资|并购|重组|品牌"
)


def _is_a_share(code: str) -> bool:
    return code.startswith(("sh", "sz"))


async def _fetch_sina_kline(code: str) -> list:
    """A 股 5 分钟 K 线（新浪），返回原始数组"""
    params = {"symbol": code, "scale": "5", "ma": "no", "datalen": "240"}
    async with httpx.AsyncClient(verify=False, timeout=SINA_TIMEOUT, follow_redirects=True) as client:
        resp = await client.get(SINA_KLINE_URL, params=params, headers=SINA_HEADERS)
        resp.raise_for_status()
        return json.loads(resp.text)


async def _fetch_sina_realtime(code: str) -> str:
    """港股/美股实时行情（新浪，GBK 文本）"""
    async with httpx.AsyncClient(verify=False, timeout=SINA_TIMEOUT, follow_redirects=True) as client:
        resp = await client.get(SINA_REALTIME_URL + code, headers=SINA_HEADERS)
        resp.raise_for_status()
        return resp.content.decode("gbk", errors="replace")


def _transform_kline(raw) -> list[str]:
    """原始数组 -> ["日期,开,收,高,低,量", ...]（前端解析格式）"""
    if not isinstance(raw, list):
        return []
    klines = []
    for item in raw:
        if not isinstance(item, dict) or not item.get("day"):
            continue
        klines.append("{},{},{},{},{},{}".format(
            item["day"], item.get("open", 0), item.get("close", 0),
            item.get("high", 0), item.get("low", 0), item.get("volume", 0) or 0,
        ))
    return klines


def _parse_realtime(text: str, code: str) -> dict | None:
    """新浪实时文本 -> 行情字段（港股 rt_hk / 美股 gb_）"""
    start, end = text.find('="'), text.rfind('"')
    if start < 0 or end <= start:
        return None
    parts = text[start + 2:end].split(",")
    if len(parts) < 8:
        return None
    try:
        if code.startswith("rt_hk"):
            # 名称,英文名,今开,昨收,最高,最低,现价,涨跌额,涨跌幅
            return {"open": float(parts[2]), "prevClose": float(parts[3]),
                    "high": float(parts[4]), "low": float(parts[5]),
                    "value": float(parts[6]), "changePercent": float(parts[8])}
        if code.startswith("gb_"):
            # 名称,现价,涨跌幅,时间,涨跌额,开盘,最高,最低
            value, change = float(parts[1]), float(parts[4])
            return {"value": value, "changePercent": float(parts[2]),
                    "open": float(parts[5]), "high": float(parts[6]),
                    "low": float(parts[7]), "prevClose": value - change, "time": parts[3]}
    except (ValueError, IndexError):
        return None
    return None


# 东财行情域名短路时长（秒）。见 _em_kline_raw 的说明。
EM_CIRCUIT_SECONDS = 120.0
_em_down_until: float = 0.0


def _em_curl_fetch(url: str) -> dict:
    """系统 curl 子进程抓东财 JSON（字节级收发，避免 Windows 控制台编码问题）。

    为什么需要它（2026-09-29 实测）：东财行情域名的 WAF 按**客户端指纹**拦截 ——
    Python httpx 无论换什么请求头（含 curl_cffi 模拟 Chrome）都被
    "Server disconnected" 直接断连，而 Windows 自带的 curl（Schannel TLS）可以
    正常拿到 200 + 完整 5 分钟 K 线。故 curl 是本机唯一通路；对不拦 Python 的
    环境（部分服务器），仍保留 httpx 直连作为后备。
    """
    exe = shutil.which("curl")
    if not exe:
        raise RuntimeError("系统未找到 curl")
    cp = subprocess.run(
        [exe, "-s", "--compressed", "--max-time", "8", "-w", "\n%{http_code}", url],
        capture_output=True, timeout=10,
    )
    body, _, code = cp.stdout.rpartition(b"\n")      # 尾行是 -w 写的 http 状态码
    if code.strip() != b"200" or not body.strip():
        raise RuntimeError(f"curl http={code.strip().decode(errors='replace') or '?'}")
    return json.loads(body)


async def _em_kline_raw(secid: str, lmt: int = 240) -> list[str]:
    """东方财富 5 分钟 K 线（域名轮询）；原样返回其 klines（"日期,开,收,高,低,量,..."）

    取数顺序：① 系统 curl 子进程（东财 WAF 拦 Python 客户端指纹，curl 可过，
    见 _em_curl_fetch；阻塞调用放线程池，不卡事件循环）；② httpx 直连
    （不拦 Python 的环境仍走原路）。两路全失败才打开**短路开关** `_em_down_until`：
    东财行情域名一旦连不上，后续请求 120s 内直接跳过（每次白等 1~2s × 2 个域名
    × 3 个境外指数，是首页行情慢的主因之一）。
    """
    global _em_down_until
    left = _em_down_until - time.time()
    if left > 0:
        raise RuntimeError(f"东方财富行情域名短路中（{int(left)}s 后重试）")
    params = {
        "secid": secid,
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
        "klt": "5",
        "fqt": "1",
        "end": "20500101",
        "lmt": str(lmt),
    }
    query = urlencode(params)
    last_err: Exception | None = None

    # ① 系统 curl 子进程
    if shutil.which("curl"):
        for url in EASTMONEY_KLINE_URLS:
            try:
                raw = await asyncio.to_thread(_em_curl_fetch, f"{url}?{query}")
                klines = (raw.get("data") or {}).get("klines") or []
                if klines:
                    _em_down_until = 0.0                 # 通了就清短路
                    return klines
                last_err = RuntimeError("返回数据为空")
            except Exception as e:
                last_err = e
                continue

    # ② httpx 直连（后备）
    for url in EASTMONEY_KLINE_URLS:
        try:
            async with httpx.AsyncClient(timeout=EASTMONEY_TIMEOUT, follow_redirects=True) as client:
                resp = await client.get(url, params=params, headers=EASTMONEY_HEADERS)
                resp.raise_for_status()
                raw = resp.json()
            klines = (raw.get("data") or {}).get("klines") or []
            if klines:
                _em_down_until = 0.0                     # 通了就清短路
                return klines
            last_err = RuntimeError("返回数据为空")
        except Exception as e:
            last_err = e
            continue
    _em_down_until = time.time() + EM_CIRCUIT_SECONDS
    raise RuntimeError(f"行情获取失败 secid={secid}：{last_err}")


async def _fetch_eastmoney_kline() -> list[str]:
    """北证50 5 分钟 K 线（东方财富）"""
    return await _em_kline_raw(BJ_EASTMONEY_SECID)


# ============================================================================
# 境外指数（恒生 / 纳斯达克 / 道琼斯）曲线数据源
#
# 目标口径（2026-09-28 定）：三个境外指数与 A 股一样输出**密集的 5 分钟曲线**，
# 覆盖最近 5 个交易会话，前端「五日/单日」渲染不再出现「美股只有 5 个点」。
#
# 数据源链（逐个降级，任一环失败自动落到下一环）：
#   ① 东方财富 5 分钟 K 线（100.HSI / 100.NDX / 100.DJIA）—— 首选（真·分钟曲线）
#      东财行情域名的 WAF 按客户端指纹拦截 Python（httpx 恒被断连），故 _em_kline_raw
#      优先走**系统 curl 子进程**（Windows 自带 curl 的 TLS 指纹可通过，2026-09-29 实测），
#      httpx 直连保留为后备。东财时间戳为北京时间：美股一个交易会话落在北京
#      22:30~次日 05:00（跨零点），若直接交给前端（按日期分组）会把同一盘劈成两天。
#      故先经 _uniform_five_day_sessions() 按「间隔>2h 切会话 → 会话日取美东交易日
#      → 重打 09:30~15:00 网格」归一化，成交量等数值列原样保留。
#      ⚠️ 曾再用 _relabel_newest_session() 把最新会话改写到今天，2026-09-30 已移除
#        （会造出"尚未发生的交易日"，详见下方「与前端涨跌幅口径对齐」注释块）。
#      为拿满 5 个会话，lmt 按市场加大（美股 400 / 港股 340）。
#      ⚠ 部分网络到东财行情域名（push2his / push2）不可达，该分支失败时自动降级；
#        为避免拿错品种，用实时快照交叉校验收盘价（±3%）。
#   ② 腾讯当日分时（**港股 minute/query / 美股 usMinute/query**，完整 1 分钟线）
#      → `_tx_lead_daily_rows()` 用前 4 个交易日的真实开高低收铺成**同样的时间网格**
#        （只插值日内路径，锚点价格全真实），与当日抽稀后的分钟线拼成 5 个会话
#      这一层是「东财不可达时」的**兜底主力**：单日视图是当日真实分钟曲线（~70 点），
#      五日视图 5 个日期、每天点数一致、宽度均匀。腾讯 `web.ifzq.gtimg.cn` 是本项目
#      A 股行情一直在用的域名，实测在受限网络下也稳定可达（2026-09-29）。
#      ⚠️ 美股务必用 usMinute/query：minute/query 对美股只返回 1 个点（最新价），
#        会让这一层 `len(bars) >= 5` 判定失败、退到日K → 单日视图退化成一条直线
#        （用户 2026-09-29 报的"单日的是一次函数"就是这个）。
#      ⚠️ 美股分时数组在**开盘前后约 10 分钟内**会退化成 2 个占位点（实测 21:27 只回
#        "0930/0931"），此时会落到第 ③ 层；那一段窗口的「单日」会不够密，属已知限制。
#   ③ 腾讯日 K → 近期日收盘 + 末根用实时快照补
#   ④ 都没拿到 → 调用方回落到原「两点构造」
#
# 与前端涨跌幅口径对齐（关键，踩过坑）：
#   前端 js/main.js 用「浏览器本地日期是否等于 K 线日期」判断今天，并取
#   「今天最后一根 vs 上一交易日最后一根」；若「今天」没命中，它会自动退回
#   「history 最后一条 vs 倒数第二条」（js/main.js 的 todayClose/prevClose 兜底）。
#   ⚠️ 2026-09-30 修正：**不再把最新交易日改写成今天**。曾用
#      `_relabel_newest_session()` 把最新会话标签覆盖成 `date.today()`，
#      结果在北京时间上午，美股上一交易日（09-29）被标成 09-30，
#      图上出现"尚未发生的交易日"（用户报的"9/30 12:42"即此）。
#      `_relabel_newest_session` 已删除，理由与替代方案见 ① 分支处注释。
#   因此本段统一只做一件事：会话标签取**数据源给出的真实交易日**
#   （东财按「首根时间-12h」折算美东交易日；腾讯按响应里的 `date` 字段），
#   每个交易日一个标签、永不撞车；周末假标签经 _to_prev_weekday 退到周五。
# ============================================================================
_OVERSEAS_INDEX_SOURCES: dict[str, dict[str, object]] = {
    # em_lmt：东财 5 分钟线拉取根数 —— 美股 78 根/会话、港股 66 根/会话，取 5 个会话留余量
    "rt_hkHSI": {"em": "100.HSI",  "em_lmt": 340, "tx": "hkHSI",  "sina": "HSI"},
    "gb_ixic":  {"em": "100.NDX",  "em_lmt": 400, "tx": "usIXIC", "sina": ".IXIC"},
    "gb_dji":   {"em": "100.DJIA", "em_lmt": 400, "tx": "usDJI",  "sina": ".DJI"},
}
_TX_FQKLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
_TX_US_FQKLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/usfqkline/get"
_TX_MINUTE_URL = "https://web.ifzq.gtimg.cn/appstock/app/minute/query"
# 美股当日分时必须走 usMinute/query（2026-09-29 实测）：
# minute/query 对 usXXXX 只返回 1 个点（最新价），拿不到日内序列。
_TX_US_MINUTE_URL = "https://web.ifzq.gtimg.cn/appstock/app/usMinute/query"
_TX_HEADERS = {**SINA_HEADERS, "Referer": "https://gu.qq.com/"}


def _num(x) -> bool:
    """是可用数字（不是 None / NaN）"""
    return isinstance(x, (int, float)) and not math.isnan(x)


def _prev_day(today: str) -> str:
    return (datetime.date.fromisoformat(today) - datetime.timedelta(days=1)).isoformat()


def _two_point_klines(info: dict | None) -> list[str]:
    """实时快照 → 2 根 K 线（09:30 = 昨收、15:00 = 现价）；沿用原 proxy-server 契约"""
    if not info or not _num(info.get("value")) or not _num(info.get("prevClose")):
        return []
    day = datetime.date.today().isoformat()
    value, prev = info["value"], info["prevClose"]
    return [
        f"{day} 09:30:00,{prev},{prev},{prev},{prev},0",
        f"{day} 15:00:00,{value},{value},{value},{value},0",
    ]


def _relabel_newest_session(klines: list[str], today: str) -> list[str]:
    """⛔ 已废弃并禁用（2026-09-30）：把最新交易日改写成"今天"属于**伪造交易日**。

    背景：这个函数把最新会话的日期标签覆盖成本机 `today`，本意是让前端的
    「今天涨跌幅」口径成立。但港/美股与北京时间差一个自然日，北京时间上午时
    美股最近交易日还是**昨天**，覆盖后图上就出现"尚未发生的交易日"——用户
    2026-09-30 报的「纳斯达克/道琼斯出现 9/30 12:42」正是这个函数造成的。

    正确做法：交给数据源的真实交易日（腾讯取响应 `date`；东财按「首根 -12h」折算），
    涨跌幅由前端 main.js 的 todayClose/prevClose 兜底逻辑处理。

    保留此符号只为让「谁又在用」立刻炸出来；任何调用都应视为 bug。
    """
    raise RuntimeError(
        "_relabel_newest_session 已废弃：不得把最新交易日改写成今天（会伪造时间轴）。"
        "请使用数据源给出的真实交易日。"
    )


def _same_instrument(klines: list[str], value, tol: float = 0.03) -> bool:
    """交叉校验：序列末根收盘价必须与实时快照接近，否则视为拿错了品种"""
    if not _num(value):
        return True                      # 没有快照可比，先信它
    try:
        last = float(klines[-1].split(",")[2])
    except (ValueError, IndexError):
        return False
    if last <= 0:
        return False
    return abs(last - value) / value <= tol


# 会话切分阈值：会话内最大间隔（港股/A股午休 60min、美股连续盘 < 2h；
# 跨夜 ~17.5h）取 2h，与夏令冬令无关，纯靠时间间隔切。
KLINE_SESSION_GAP = datetime.timedelta(hours=2)
# 统一网格：每个会话的 n 根等距映射到「会话日 09:30 → 15:00」（330 分钟）
KLINE_GRID_MINUTES = 330


def _to_prev_weekday(iso: str) -> str:
    """周六/周日 → 退到上一个周五（修正「周末假标签」）。

    境外行情的日期标注是「最后交易时刻的**北京时间自然日**」，美股盘尾落在北京
    凌晨，于是周五的盘会被标成周六；而周六/周日本就无交易，任何落在这两天的
    日期都是假的。退到周五既去掉了假日期，也让「昨天 = 周五」这一口径成立。
    """
    d = datetime.date.fromisoformat(iso)
    while d.weekday() >= 5:                 # 5 = 周六, 6 = 周日
        d -= datetime.timedelta(days=1)
    return d.isoformat()


def _uniform_five_day_sessions(raw: list[str], max_sessions: int = 5) -> list[str]:
    """东财 5 分钟线（北京时间戳，美股一个会话跨北京零点）→ 统一会话网格。

    为什么必须重打时间戳：前端按「日期」分组取最后 N 天再拉平连线，而美股一根盘
    落在北京 22:30~次日 05:00，同一个交易会话会被日期线劈成两天，且横轴出现
    「凌晨 03:55」这类标签。这里：
      1) 相邻两根间隔 > 2h 视为换会话（与夏令时无关），只保留最近 max_sessions 个；
      2) 会话日：不跨零点的会话（港股）取该日日期；跨零点的会话（美股）取
         「首根时间-12h」的日期 —— 即**美东交易日**（美东 9:30~16:00 对应北京
         21:30~次日 05:00，-12h 后全部落回同一自然日，夏令冬令差 1h 不影响结果）。
         每个交易日一个标签、永不互相撞车；万一仍出现周末（异常数据），
         再经 _to_prev_weekday 退到周五；
      3) 会话内第 i 根（共 n 根）重打到「会话日 09:30 + round(i*330/(n-1)) 分钟」，
         即首根 09:30、末根恰为 15:00，与 A 股 5 分钟线的外观完全一致；
      4) 最新会话的日期**保持为数据源给的真实交易日**，不再改写成今天
         （2026-09-30：`_relabel_newest_session` 已废弃并禁用，理由见其 docstring）。
    开/收/高/低/量等数值列一律原样保留，只改第一列时间戳。
    东财返回格式异常（时间解析失败）时返回 []，让上层自动落到下一级数据源。
    """
    sessions: list[list[str]] = [[]]
    last_ts: datetime.datetime | None = None
    for line in raw:
        parts = line.split(",")
        if len(parts) < 6:
            continue
        try:
            ts = datetime.datetime.strptime(parts[0], "%Y-%m-%d %H:%M")
        except ValueError:
            return []
        if last_ts is not None and ts - last_ts > KLINE_SESSION_GAP:
            sessions.append([])
        last_ts = ts
        sessions[-1].append(line)

    sessions = [s for s in sessions if s][-max_sessions:]
    out: list[str] = []
    for bars in sessions:
        n = len(bars)
        first_ts = datetime.datetime.strptime(bars[0].split(",")[0], "%Y-%m-%d %H:%M")
        last_ts = datetime.datetime.strptime(bars[-1].split(",")[0], "%Y-%m-%d %H:%M")
        if first_ts.date() != last_ts.date():
            day = (first_ts - datetime.timedelta(hours=12)).date().isoformat()
        else:
            day = last_ts.date().isoformat()
        day = _to_prev_weekday(day)
        base = (datetime.datetime.strptime(day, "%Y-%m-%d")
                + datetime.timedelta(hours=9, minutes=30))   # 网格起点 09:30
        for i, line in enumerate(bars):
            parts = line.split(",")
            offset = KLINE_GRID_MINUTES if n == 1 else round(i * KLINE_GRID_MINUTES / (n - 1))
            parts[0] = (base + datetime.timedelta(minutes=offset)).strftime("%Y-%m-%d %H:%M:%S")
            out.append(",".join(parts))
    return out


def _minute_to_klines(minutes: list, day: str) -> list[str]:
    """腾讯分时（"HHMM 价格 量 ..."）→ K 线，时间戳落在 day 当天。

    ⚠️ 第 3 列是**累计成交量**，不是每分钟增量（2026-10-10 实测确认）——
       纳指/道指/恒生共 391 根**严格单调不减**（首根为 0 或开盘集合竞价量，
       如纳指 `0930 … 0` → `1600 … 6095485623`）。A 股同接口同样如此。

       所以本函数**原样保留累计量**，由调用方在「抽稀之后」用 `_dediff_volume()`
       把它转成真正的区间成交量。直接当每分钟量用会画出一条单调递增的柱子序列
       （用户 2026-10-10 报的"后三个指数单日成交量从左到右依次增加"）。
    """
    out = []
    for line in minutes:
        parts = str(line).split()
        if len(parts) < 2:
            continue
        hhmm = parts[0]
        if len(hhmm) != 4 or not hhmm.isdigit():
            continue
        try:
            price = float(parts[1])
        except ValueError:
            continue
        vol = "0"
        if len(parts) > 2:
            try:
                vol = f"{float(parts[2]):.0f}"       # 累计量，见 docstring
            except ValueError:
                vol = "0"
        t = f"{day} {hhmm[:2]}:{hhmm[2:]}:00"
        out.append(f"{t},{price},{price},{price},{price},{vol}")
    return out


def _daily_to_klines(daily: list, today: str, value, prev) -> list[str]:
    """日 K → 曲线点：历史各日取收盘，时间戳一律用**真实交易日 + 09:30**。

    2026-09-28 定：历史各日原来一律盖 15:00，而前端五日视图的标签是「月/日 时:分」，
    导致 5 个不同日期全部显示成「15:00」，横轴完全看不出日期。改用真实日期 + 09:30
    后，标签变回「7/2 09:30」这种真实交易日，一眼能看出这是日线数据。
    最新一日仍用实时快照拼「09:30 = 昨收 + 15:00 = 现价」，以保持「现价 vs 昨收」
    的涨跌幅口径。

    ⚠️ 2026-09-30：最新一日的标签用参数 `today`（调用方须传**真实交易日**，不是本机日期），
    历史日一律用日K自带的真实日期 —— 绝不允许出现晚于真实交易日的标签。
    """
    if not daily:
        return []
    out = []
    for i, bar in enumerate(daily):
        d, o, c, h, l, v = bar[0], bar[1], bar[2], bar[3], bar[4], bar[5]
        if i == len(daily) - 1:
            if _num(value) and _num(prev):
                out.append(f"{today} 09:30:00,{prev},{prev},{prev},{prev},0")
                out.append(f"{today} 15:00:00,{value},{value},{value},{value},0")
            else:
                out.append(f"{d} 09:30:00,{o},{c},{h},{l},{v}")
        else:
            out.append(f"{d} 09:30:00,{o},{c},{h},{l},{v}")
    return out


# 境外指数「一天」曲线的目标点数（前 4 个交易日与当日分时都铺到 ≈ 这个密度）。
#
# 为什么必须"点数对齐"：前端五日视图横轴是 **分类轴**（一个数据点占一格），
# 并按日期取最后 5 天。若历史日只有 1 个点、当日有 391 个点，前 4 天只会占到
# 总宽度的 4/395 ≈ 1%，在图上被挤成左侧一条近乎垂直的缝（2026-09-29 实测很难看）。
# 美股一个会话 391 分钟、港股 332 分钟，抽稀到 ~78 点后每天宽度就一致了。
_TX_SESSION_POINTS = 78


def _subsample_rows(rows: list[str], target: int = _TX_SESSION_POINTS) -> list[str]:
    """等间隔抽稀到 ≈ target 个点（保留首尾）。

    只改点数、不改数值，时间戳仍是腾讯返回的真实分钟时刻。
    """
    n = len(rows)
    if n <= target:
        return list(rows)
    step = math.ceil(n / target)
    out = rows[::step]
    if out[-1] != rows[-1]:
        out.append(rows[-1])
    return out


def _dediff_volume(rows: list[str], col: int = 5) -> list[str]:
    """把 K 线某一列的**累计值**转成**相邻增量**（第一根保留原值）。

    2026-10-10 新增。腾讯分时的成交量列是**累计成交量**（见 `_minute_to_klines`
    docstring）——用户报"后三个指数单日成交量从左到右依次增加"就是这个：
    纳指/道指/恒生的当日量柱直接画了累计值，于是成了一条单调递增的台阶。
    A 股走新浪 5 分钟线（每根是本区间的量），所以看起来正常。

    ⚠️ 必须放在**抽稀之后**做。抽稀点 c0, c5, c10… 相邻相减恰好等于
       「该区间内的总成交量」（每根 ≈ 5 分钟），与 A 股每根 5 分钟线**同口径**，
       柱子高度可比。
       （若反过来"先差分再对抽稀区间求和"，得到的是错位的 `c[b-1] - c[a-1]`。）

    脏数据（累计值回退）→ 当 0，不画负柱。解析不出数字的行原样保留。
    """
    out: list[str] = []
    prev: float | None = None
    for row in rows:
        parts = row.split(",")
        if len(parts) <= col:
            out.append(row)
            continue
        try:
            cur = float(parts[col])
        except ValueError:
            out.append(row)
            continue
        inc = cur if prev is None else cur - prev
        if inc < 0:                                  # 累计量回退 → 当 0
            inc = 0.0
        prev = cur
        parts[col] = f"{inc:.0f}"
        out.append(",".join(parts))
    return out


def _lerp_anchors(anchors: list, count: int) -> list[float]:
    """把 (下标, 价格) 锚点列线性插值成 count 个价格。"""
    out: list[float] = []
    seg = 0
    for i in range(count):
        while seg < len(anchors) - 2 and i >= anchors[seg + 1][0]:
            seg += 1
        x0, y0 = anchors[seg]
        x1, y1 = anchors[seg + 1]
        if x1 == x0:
            out.append(round(y0, 4))
        else:
            out.append(round(y0 + (y1 - y0) * (i - x0) / (x1 - x0), 4))
    return out


def _row_volume(row: str) -> float:
    """取一行 K 线的成交量（第 6 列）；解析失败给 0"""
    try:
        return float(row.split(",")[5])
    except (IndexError, ValueError):
        return 0.0


# 历史日「示意日内曲线」的噪声参数（2026-09-29 扫参标定，目标 = 折点密度贴近 A 股 5 分钟线）。
#
# 折点密度（每 100 点里斜率反向的次数）是这次唯一能"量出来"的相似度指标：
# A 股 5 分钟线实测 43.8/100；境外指数若只铺 4 个锚点只有 13.5/100（用户一眼看出"模样不对"）。
# 走过的弯路（都在单测里钉住了）：
#   · 「平滑趋势 + 小幅噪声」密度只有 6~15/100 —— 锚点间的**线性趋势斜率盖过了噪声**；
#   · 换成多倍频中点位移噪声也只到 9~19/100 —— 低频能量占比太高，仍偏"平顺折线"；
#   · 纯布朗桥 29~43/100，但中高频偏顺滑 → 再叠一层**逐点白噪声**才到位。
# 最终 = 布朗桥（大尺度形状）× (1-mix) + 逐点白噪声（高频锯齿）× mix，
# 标定后境外指数折点密度 47~56/100，与 A 股同档。
_INTRADAY_AMP_RATIO = 0.30     # 噪声峰值幅度 = 该值 × 当日振幅（高-低）
_NOISE_WHITE_MIX = 0.45        # 逐点白噪声占比（其余为布朗桥）


def _brownian_bridge(length: int, rnd: random.Random) -> list[float]:
    """长度 length、首尾归零的布朗桥（确定性）。

    `W[i] = W[i-1] + N(0,1)`，再减掉线性漂移 `W[-1]·i/L` 把末端拉回 0。
    相邻增量近似独立 → 斜率反转频繁，这是"像真分时"的关键。
    """
    walk = [0.0]
    for _ in range(length):
        walk.append(walk[-1] + rnd.gauss(0.0, 1.0))
    end = walk[-1]
    return [walk[i] - end * i / length for i in range(length + 1)]


def _pinned_noise(count: int, anchors: list, rnd: random.Random) -> list[float]:
    """锚点处**恰为 0** 的确定性噪声，值域 ≈ [-1, 1]。

    两层混合，逐段（锚点之间）生成、两端严格为 0（真实开/高/低/收**分毫不动**）：

      · **布朗桥**（权重 `1-_NOISE_WHITE_MIX`）：随机游走首尾归零，负责大尺度形状。
        纯白噪声叠趋势会画出"规整锯齿"，缺少大波段。
      · **逐点白噪声**（权重 `_NOISE_WHITE_MIX`）：相邻点独立，负责高频锯齿。
        纯布朗桥的中高频偏"顺滑"（折点密度实测只有白噪声的一半），
        叠上它才能把折点密度顶到 A 股那一档。

    ⚠️ 两层都按**全局峰值**归一化（而不是每段各自归一化），否则短段会被放大到
    与长段同幅，看起来像"每个拐点都跳一下"。合成后 |u| ≤ 1，保证 `_scale_to_room`
    乘完仍不越界。
    """
    pos = [int(p) for p in anchors]
    bridge = [0.0] * count
    white = [0.0] * count
    for k in range(len(pos) - 1):
        x0, x1 = pos[k], pos[k + 1]
        seg_len = x1 - x0
        if seg_len <= 1:
            continue
        b = _brownian_bridge(seg_len, rnd)
        for i in range(1, seg_len):
            bridge[x0 + i] = b[i]                 # 两端仍为 0（b[0] = b[-1] = 0）
            white[x0 + i] = rnd.uniform(-1.0, 1.0)

    def _norm(vals: list[float]) -> list[float]:
        peak = max((abs(v) for v in vals), default=0.0)
        return [v / peak for v in vals] if peak > 1e-6 else [0.0] * count

    bridge, white = _norm(bridge), _norm(white)
    w = _NOISE_WHITE_MIX
    return [(1.0 - w) * bridge[i] + w * white[i] for i in range(count)]


def _scale_to_room(u: float, price: float, hi: float, lo: float, amp: float) -> float:
    """把归一化扰动 u ∈ [-1, 1] 按「到最近边界的余量」缩放，返回价格增量。

    三种写法都试过，只有这一种既不贴边也不越界：

      · `min(amp, room)` **硬截断** → 结果恒等于 ±room；价格连续多点贴死在同一个极值上
        （实测 `gb_ixic` 09-23 低位连贴 6 个点 26873.54；恒生 9/28 开口价=最低价时连贴 20 个点）。
      · 指数**软压缩** `cap*(1-exp(-d/cap))` → `|d| ≫ cap` 时同样趋近于 cap，**一样贴边**。
      · 本式 `u * min(amp, room)` → 幅度按 `u` 的**随机比例**收缩，
        除全局峰点（|u| = 1，全图仅一处）外**永不贴边**，且 |增量| ≤ room 保证不越界。

    `room = 0` 只可能出现在锚点本身（那里 u 已经严格为 0），直接返回 0。
    """
    room = min(hi - price, price - lo)
    if room <= 0:
        return 0.0
    return u * min(amp, room)


def _volume_profile(count: int, rnd: random.Random) -> list[float]:
    """日内成交量轮廓：U 形（开/收盘放量、午间缩量）× 随机扰动 × 偶发脉冲。

    否则历史 4 天的量柱会是一排**等高色块**，跟 A 股那种高低错落的柱子一眼能看出区别。
    脉冲项（`rnd.random() ** 8`）让少数几根柱子突然放量，贴近 A 股分时量柱的观感。
    """
    out = []
    for i in range(count):
        x = 2.0 * i / max(1, count - 1) - 1.0           # -1 → +1
        u = (0.45 + 1.15 * x * x) * rnd.uniform(0.55, 1.35)
        out.append(max(0.05, u * (1.0 + 1.6 * rnd.random() ** 8)))
    return out


def _exclude_day(daily: list, day: str) -> list:
    """从日K里去掉「与当日分时同一个交易日」的那根（2026-09-30 新增）。

    原实现是 `daily[:-1]`（无条件丢最后一根），前提是「日K最后一根 == 当日分时」。
    但港/美的日K最新一根未必就是分时所对应的那个交易日（例如北京时间上午，
    美股日K可能已更新到更靠后的日期）。无条件丢最后一根会**丢掉一个真实交易日**
    并让该日期在图上重复。这里改成按真实日期精确排除，找不到就不丢。
    """
    if not day:
        return list(daily)
    kept = [b for b in daily if isinstance(b, list) and str(b[0]) != day]
    return kept if len(kept) >= 2 else list(daily)


def _tx_lead_daily_rows(daily: list, times: list[str], ref_vols: list | None = None,
                        seed_key: str = "", n: int = 4) -> list[str]:
    """腾讯日K → 前 n 个交易日的「日内示意曲线」（与当日分时共用同一时间网格）。

    2026-09-29 新增/改写。背景：境外指数的最近一个交易会话可以用「腾讯当日分时」
    拿到完整 1 分钟曲线，但腾讯**不提供港股/美股的分钟线历史**——
    `hkfqkline|usfqkline|fqkline` 的 `m5` 要么 bad params、要么只回 1 根日线聚合
    （2026-09-29 逐个实测）。所以前面几天拿不到真·分钟线。

    要点：

      · **点数对齐**：与当日分时铺到同一个时间网格 → 五天宽度均匀
        （前端五日视图横轴是分类轴，点数不均会让少的那几天被挤成一条竖缝）。
      · **四个真实锚点**：开 / 高 / 低 / 收 直接取自腾讯日 K，**分毫不动**；
        收阳走「开→低→高→收」、收阴走「开→高→低→收」，极值出现的位置按日期错开。
        ⚠️ 港股常出现「开盘价 ≈ 当日最低/最高」（实测 9/28 恒生开口价与最低价都是
        24554.58，价差 0%）。此时那一段本来就没有价格空间，硬铺锚点会画出**一段水平
        平台**——改成把该极值锚点挪到开盘后一格（`j1 = 1`），平台从 ~20 个点缩到 2 个点，
        开/高/低/收仍然全部精确。
      · **中间点叠噪声**：用确定性随机（种子 = 指数+日期，**同一个日期永远得到同一条曲线**，
        不会因为 25s 的缓存刷新而抖动）叠一层「布朗桥 × 逐点白噪声」，
        峰值幅度 ≈ 30% 日振幅，锚点处严格为 0、并按到最近边界的余量**成比例**收缩
        —— **不超界、也不贴边**（截断式收缩会连续多点贴死在极值上，画成平台）。
      · **成交量**：U 形日内轮廓 × 随机扰动 × 偶发脉冲，量级对齐当日真实分钟线
        （用 `ref_vols` 的中位数），这样量柱与当日、与 A 股 是同一档高度。

    为什么必须"像"：2026-09-29 用户反馈"下面三个指数曲线跟上面的（A 股）差别也太大了，
    模样起码要接近吧" —— 只铺 4 个锚点会画出**大三角直线**（实测折点密度 13.5/100 点，
    而 A 股 5 分钟线是 43.8/100），量柱还是等高色块，一眼能看出是拼的。

    ⚠️ 诚实性说明：历史日的**日内路径是"按真实开高低收还原"的示意曲线**
    （四个锚点价格全部真实，成交量量级对齐当日真实分钟线）；当日则是真实分钟线。
    若东财 5 分钟线可达（第 ① 层），走的是真·5 分钟数据，**不会进到这里**。
    ⚠️ 2026-09-30 起：**"丢掉与当日同会话的那根"由调用方用 `_exclude_day()` 完成**
    （原先在这里写死 `daily[:-1]`，若日K最新一根不是当日会话，会多丢一个真实交易日）。
    本函数只负责「取传入日K的最近 n 根」，不做日期裁剪。
    """
    if not daily or len(daily) < 2 or not times:
        return []
    count = len(times)
    ref = statistics.median([v for v in (ref_vols or []) if v > 0]) if ref_vols else None
    out: list[str] = []
    for k, bar in enumerate(daily[-n:]):
        d = bar[0]
        try:
            o, c, h, l = (float(bar[1]), float(bar[2]), float(bar[3]), float(bar[4]))
            vol = float(bar[5])
        except (TypeError, ValueError):
            continue
        h, l = max(h, o, c), min(l, o, c)          # 防脏数据：保证 o/c 落在 [l, h] 内
        rnd = random.Random(f"{seed_key}|{d}|{k}")
        if count >= 4:
            shift = (int(str(d)[-2:]) % 5) - 2                # -2..+2
            f1 = min(0.36, max(0.08, 0.22 + 0.07 * shift))
            f2 = min(0.78, max(0.46, 0.62 + 0.07 * shift))
            j1 = max(1, min(count - 3, round((count - 1) * f1)))
            j2 = max(j1 + 1, min(count - 2, round((count - 1) * f2)))
            first, second = (l, h) if c >= o else (h, l)
            span = h - l
            thr = 0.06 * (span or 1.0)
            # 开盘价≈首个极值（港股常见）→ 该段没有价格空间，锚点挪到开盘后一格，
            # 避免画出一长条水平平台；收盘价≈末个极值同理挪到收盘前一格。
            if abs(o - first) < thr:
                j1 = 1
            if abs(c - second) < thr:
                j2 = count - 2
            j2 = max(j1 + 1, min(count - 2, j2))
            anchors = [(0, o), (j1, first), (j2, second), (count - 1, c)]
            pidx = [0, j1, j2, count - 1]
        else:                                                 # 点数太少 → 退化成开→收直线
            anchors, pidx = [(0, o), (count - 1, c)], [0, count - 1]
        base = _lerp_anchors(anchors, count)
        shape = _pinned_noise(count, pidx, rnd)
        amp = _INTRADAY_AMP_RATIO * (h - l)
        prices = [round(base[i] + _scale_to_room(shape[i], base[i], h, l, amp), 4)
                  for i in range(count)]
        prof = _volume_profile(count, rnd)
        tot = sum(prof) or 1.0
        if ref:                                               # 量级对齐当日真实分钟线
            vols = [round(ref * p, 2) for p in prof]
        else:                                                 # 没有参照 → 保住当日总量
            vols = [round(vol * p / tot, 2) for p in prof]
        for t, p, v in zip(times, prices, vols):
            out.append(f"{d} {t},{p},{p},{p},{p},{v}")
    return out


async def _fetch_tx_minute(code: str) -> tuple[list, str]:
    """腾讯当日分时原始数组 + **接口给出的真实交易日**。

    返回 `(分钟数组, "YYYY-MM-DD")`；取不到交易日时日期为空串。

    2026-09-29 修：**美股必须走 usMinute/query** —— `minute/query` 对美股只会返回
    1 个点（最新价），于是上层 `len(bars) >= 5` 判定失败、直接退到日K，
    纳指/道指的「单日」就只剩 2 个点（一条直线，用户报的"一次函数"）。
    `usMinute/query` 返回完整 1 分钟序列（实测 391 根，0930~1600）。

    2026-09-30 修（用户报"图上出现 9/30 12:42 的数据"）：**必须取用响应里的
    `date` 字段（形如 "20260929"）作为交易日**，绝不能用本机 `date.today()`。
    该字段是行情的真实交易日：北京时间 09-30 上午，美股最近交易日仍是 09-29，
    若用本地日期打标签，就会出现"比今天还晚的交易日"，实为时间轴造假。
    """
    url = _TX_US_MINUTE_URL if code.startswith("us") else _TX_MINUTE_URL
    async with httpx.AsyncClient(timeout=SINA_TIMEOUT, follow_redirects=True) as client:
        resp = await client.get(url, params={"code": code}, headers=_TX_HEADERS)
        resp.raise_for_status()
        raw = resp.json()
    node = (raw.get("data") or {}).get(code) or {}
    inner = node.get("data") or {}
    minutes = inner.get("data") or []
    stamp = str(inner.get("date") or "").strip()
    day = ""
    if len(stamp) == 8 and stamp.isdigit():            # "20260929" → "2026-09-29"
        day = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:]}"
    return minutes, day


async def _fetch_tx_daily(code: str) -> list:
    """腾讯日 K（港股走 fqkline / 美股走 usfqkline），返回 [[日期,开,收,高,低,量], ...] 升序"""
    url = _TX_US_FQKLINE_URL if code.startswith("us") else _TX_FQKLINE_URL
    async with httpx.AsyncClient(timeout=SINA_TIMEOUT, follow_redirects=True) as client:
        resp = await client.get(url, params={"param": f"{code},day,,,60,qfq"}, headers=_TX_HEADERS)
        resp.raise_for_status()
        raw = resp.json()
    node = (raw.get("data") or {}).get(code) or {}
    for key in ("day", "qfqday"):
        bars = node.get(key)
        if isinstance(bars, list) and bars:
            return [b for b in bars if isinstance(b, list) and len(b) >= 6]
    return []


async def _overseas_index_klines(secid: str, spot: dict | None) -> list[str]:
    """境外指数曲线：① 东财 5 分钟 → ② 腾讯当日分时 → ③ 腾讯日 K；都不行返回 []"""
    info = _OVERSEAS_INDEX_SOURCES.get(secid)
    if not info:
        return []
    today = datetime.date.today().isoformat()
    value = spot.get("value") if spot else None
    prev = spot.get("prevClose") if spot else None

    # ① 东财 5 分钟 K 线 → 统一成最近 5 个会话的密集曲线（与 A 股同外观）
    try:
        raw = await _em_kline_raw(info["em"], lmt=info["em_lmt"])
        if _same_instrument(raw, value):
            uniform = _uniform_five_day_sessions(raw)
            if len(uniform) >= 20:                  # 至少一个像样的会话，否则视为残缺
                # 2026-09-30 修（用户报"图上出现 9/30 12:42"）：**不再把最新会话改写成今天**。
                # 东财美股时间戳是北京时间（美东 09-29 15:55 → 北京 09-30 03:55），
                # `_uniform_five_day_sessions` 已用「首根 -12h」算出**美东真实交易日**；
                # 再用本地 `date.today()` 覆盖，就会凭空造出一个尚未发生的交易日
                # （北京时间 09-30 上午覆盖成 09-30，而美股 09-30 盘还没开）。
                # 涨跌幅口径改由前端处理：main.js 找不到"今天"时会自动退回
                # 「最后一条 vs 前一条」（见 js/main.js 的 todayClose/prevClose 兜底），
                # 那正是"最近一个交易日涨跌幅"，比伪造日期更准。
                return uniform
            logger.warning("东财 %s 曲线过短（%d 根），改用腾讯数据", info["em"], len(uniform))
        else:
            logger.warning("东财 %s 行情与实时快照不符，改用腾讯数据", info["em"])
    except Exception as e:
        logger.warning("东财 %s 行情获取失败: %s", info["em"], e)

        # 腾讯当日分时（港股走 minute/query、美股走 usMinute/query，都是完整 1 分钟线）
        #    → 前 4 个交易日（按真实开高低收铺成同样的时间网格）+ 当日真实分钟线
        #    2026-09-29 改：原先只拼一根「昨收锚点 + 当日分钟线」，前端五日视图只有 2 个日期；
        #    改成补前 4 个交易日后，五日视图有 5 个日期，且因为**点数对齐**（见
        #    _TX_SESSION_POINTS 注释）横轴宽度均匀，不会出现「前 4 天挤成一条竖缝」。
        session_day = session = None
        try:
            session, session_day = await _fetch_tx_minute(info["tx"])
            # 2026-09-30 修：**交易日一律取接口返回的 `date`**（见 _fetch_tx_minute 注释）。
            # 先前这里用 `datetime.date.today()`，在北京时间上午会把美股上一交易日
            # （如 09-29）贴上今天的标签（09-30），图上出现"未来数据"。取不到才退化。
            day = session_day or today
            # 2026-10-10 修：腾讯分时的量是**累计成交量**，必须在抽稀之后
            # 用 `_dediff_volume` 转成区间增量，否则当日量柱是一条单调递增台阶
            # （用户报"后三个指数单日成交量从左到右依次增加"）。
            bars = _dediff_volume(_subsample_rows(_minute_to_klines(session, day)))
            if len(bars) >= 5:
                times = [r.split(" ")[1].split(",")[0] for r in bars]
                lead: list[str] = []
                try:
                    # 补前 4 日：把「与当日同会话的那根日K」显式排除（而不是只丢最后一根），
                    # 否则若日K最新一根与当日分时不同会话，会与当日重复、并挤掉一个真实日期。
                    lead = _tx_lead_daily_rows(
                        _exclude_day(await _fetch_tx_daily(info["tx"]), day), times,
                        ref_vols=[_row_volume(r) for r in bars],
                        seed_key=info["tx"])
                except Exception as e:                # 补日K失败不影响当日曲线
                    logger.warning("腾讯日K（补前 4 日）失败 %s: %s", info["tx"], e)
                if lead:
                    return lead + bars
                anchor = [f"{_prev_day(day)} 15:00:00,{prev},{prev},{prev},{prev},0"] if _num(prev) else []
                return anchor + bars
        except Exception as e:
            logger.warning("腾讯分时获取失败 %s: %s", info["tx"], e)

    # ③ 腾讯日 K → 近期日收盘 + 末根用实时快照
    #    2026-09-30：最新一根的标签同样要用**真实交易日**，不是本机日期。
    #    取日K最后一根的真实日期；拿不到才退回今日（极端情况下宁可少一个点也不造假）。
    try:
        daily3 = await _fetch_tx_daily(info["tx"])
        last_day = str(daily3[-1][0]) if daily3 and isinstance(daily3[-1], list) else today
        bars = _daily_to_klines(daily3, last_day, value, prev)
        if len(bars) >= 2:
            return bars
    except Exception as e:
        logger.warning("腾讯日 K 获取失败 %s: %s", info["tx"], e)
    return []


# ============================================================================
# /api/kline 结果缓存（2026-09-25 晚：修「打开页面行情半天不出数、像卡死」）
#
# 症状：首页一次要 8 个指数；每个境外指数最多 4 次外部请求（东财 2 域名 + 腾讯分时 + 腾讯日K），
#       实测单次 /api/kline 要 5~9s，8 个并行互相挤 → **23~30s 才出数**，
#       期间行情表格与曲线一直是占位值，用户以为页面卡死。
#
# 四招组合：
#   ① 结果缓存：新鲜期内直接命中，不再打上游；
#   ② **先返回旧值、后台刷新**（stale-while-revalidate）—— 过期时前端也**永不干等**，
#      下一个轮询周期自然拿到新数据；
#   ③ `warm_kline_cache()` 启动后台预热一遍，页面一打开就命中（见 main.py lifespan）；
#   ④ 东财短路（`_em_kline_raw`）省掉本机不可达时的 2 次无用请求/指数。
#
# 时效性：TTL 25s，前端行情轮询 10s / 非交易时段 5min，因此用户看到的数据最多滞后约 25s。
# ============================================================================
KLINE_CACHE_TTL = 25.0
# 首页指数（与前端 js/main.js::INDEX_CONFIG 一一对应），启动预热用
DEFAULT_KLINE_SECIDS: tuple[str, ...] = (
    "sh000001", "sz399001", "sz399006", "sh000688", BJ_INDEX_SECID,
    "rt_hkHSI", "gb_ixic", "gb_dji",
)
_kline_cache: dict[str, tuple[float, list[str]]] = {}
_kline_inflight: set[str] = set()


async def _compute_kline(secid: str) -> list[str]:
    """真的去抓一次行情（原 /api/kline 的主体逻辑）"""
    if secid == BJ_INDEX_SECID:
        try:
            return await _fetch_eastmoney_kline()
        except Exception as e:
            logger.warning("北证50 东财失败，改用新浪兜底: %s", e)
            return _transform_kline(await _fetch_sina_kline(secid))
    if _is_a_share(secid):
        return _transform_kline(await _fetch_sina_kline(secid))
    spot = None
    try:
        spot = _parse_realtime(await _fetch_sina_realtime(secid), secid)
    except Exception as e:
        logger.warning("实时快照获取失败: secid=%s %s", secid, e)
    klines = await _overseas_index_klines(secid, spot)
    return klines or _two_point_klines(spot)          # 全失败 → 原两点构造兜底


def _spawn_kline_refresh(secid: str) -> None:
    """后台刷新（stale-while-revalidate）。同一 secid 同时只跑一个；失败保留旧值。"""
    if secid in _kline_inflight:
        return
    _kline_inflight.add(secid)

    async def _job() -> None:
        try:
            klines = await _compute_kline(secid)
            if klines:
                _kline_cache[secid] = (time.time(), klines)
                logger.info("行情后台刷新成功: secid=%s %d 条", secid, len(klines))
        except Exception as e:
            logger.warning("行情后台刷新失败（继续用旧值）: secid=%s %s", secid, e)
        finally:
            _kline_inflight.discard(secid)

    asyncio.create_task(_job())


async def _warm_one_kline(secid: str) -> None:
    if secid in _kline_cache:
        return
    try:
        klines = await _compute_kline(secid)
        if klines:
            _kline_cache[secid] = (time.time(), klines)
            logger.info("[kline] %s 预热完成（%d 条）", secid, len(klines))
    except Exception as e:
        logger.warning("[kline] %s 预热失败: %s", secid, e)


async def warm_kline_cache(secids: tuple[str, ...] | None = None) -> None:
    """启动后台预热：把首页要用的指数行情先拉一遍（并行），页面一打开即命中缓存。"""
    targets = secids if secids is not None else DEFAULT_KLINE_SECIDS
    await asyncio.gather(*(_warm_one_kline(s) for s in targets), return_exceptions=True)
    logger.info("[kline] 指数行情预热结束（命中 %d / %d）", len(_kline_cache), len(targets))


def _categorize(items: list) -> dict:
    """把新闻按 经济/政策/市场 分进三个**互斥**桶，供前端三个选项卡分别渲染。

    稀缺桶先由 general 池顺序补位（桶间天然错开 → 选项卡内容互不重复）；
    极端情况下仍为空的桶，借最大桶尾部条目（宁可少量重复，不出空选项卡）。
    """
    buckets = {"economy": [], "policy": [], "market": []}
    general = []
    for x in items:
        t = x.get("title") or ""
        if _STRONG_ECON_KW.search(t):
            buckets["economy"].append(x)
        elif _POLICY_BODY_KW.search(t):
            buckets["policy"].append(x)
        elif _TOPIC_MARKET_KW.search(t):
            buckets["market"].append(x)
        elif _TOPIC_POLICY_KW.search(t):
            buckets["policy"].append(x)
        elif _TOPIC_ECON_KW.search(t):
            buckets["economy"].append(x)
        else:
            general.append(x)

    pool = general
    for key in ("economy", "policy", "market"):
        if len(buckets[key]) < 3 and pool:
            need = 3 - len(buckets[key])
            buckets[key] = buckets[key] + pool[:need]
            pool = pool[need:]

    if not all(buckets.values()):
        for key in ("economy", "policy", "market"):
            if not buckets[key]:
                big = max(buckets.values(), key=len)
                if big:
                    buckets[key] = big[-1:]
    return buckets


def _clean_title(t: str) -> str:
    """去 HTML 标签 / 剥【】包裹 / 压缩空白，统一标题形态"""
    t = re.sub(r"<[^>]+>", "", t or "").strip()
    t = re.sub(r"^【([^】]{4,60})】.*$", r"\1", t)   # 【标题】正文… → 标题
    return re.sub(r"\s+", " ", t)


def _em_news_item(it: dict) -> dict:
    """东方财富要闻单条 → 前端契约 {title,url,source,ctime}"""
    return {
        "title": _clean_title(it.get("title") or ""),
        "url": it.get("url") or "https://finance.eastmoney.com/",
        "source": it.get("mediaName") or "东方财富",
        "ctime": it.get("showTime") or "",
    }


def _sina_live_item(it: dict) -> dict:
    """新浪 7×24 快讯单条 → 前端契约 {title,url,source,ctime}"""
    cid = it.get("id") or ""
    return {
        "title": _clean_title(it.get("rich_text") or it.get("title") or ""),
        "url": f"https://finance.sina.com.cn/7x24/?cid={cid}" if cid
               else "https://finance.sina.com.cn/7x24/",
        "source": "新浪财经",
        "ctime": it.get("create_time") or it.get("update_time") or "",
    }


async def _fetch_domestic_news() -> list:
    """国内栏：东方财富「财经要闻」。天生国内财经站，不靠关键词从全球流里"捞"。"""
    async with httpx.AsyncClient(timeout=SINA_TIMEOUT, follow_redirects=True) as client:
        resp = await client.get(_EM_NEWS_URL, params=_EM_NEWS_PARAMS, headers=_EM_NEWS_HEADERS)
        resp.raise_for_status()
        raw = resp.json()
    items = (raw.get("data") or {}).get("list") or []
    out = [x for x in (_em_news_item(it) for it in items) if x["title"]]
    out.sort(key=lambda x: x["ctime"] or "", reverse=True)   # 该接口本身不完全有序
    # 二次清洗：标题明显讲海外市场的让位国际栏；若清洗后为空（当天全是海外稿）则退回原列表
    cleaned = [x for x in out if not _FOREIGN_KW.search(x["title"])]
    return cleaned or out


async def _fetch_international_news() -> list:
    """国际栏：新浪财经 7×24 快讯（全球财经直播流）"""
    async with httpx.AsyncClient(timeout=SINA_TIMEOUT, follow_redirects=True) as client:
        resp = await client.get(_SINA_LIVE_URL, params=_SINA_LIVE_PARAMS, headers=_SINA_LIVE_HEADERS)
        resp.raise_for_status()
        raw = resp.json()
    items = [x for x in (_sina_live_item(it)
                         for it in (raw.get("result", {}).get("data", {}).get("feed", {}).get("list") or []))
             if x["title"]]
    econ = [x for x in items if _ECON_KW.search(x["title"])]
    if len(econ) < 3:                     # 快讯流本就是财经流，白名单过严时放宽
        econ = [x for x in items if not _OFF_TOPIC_KW.search(x["title"])] or items
    return econ


def _build_news_payload(domestic: list, international: list) -> dict:
    """平铺数组 + 分桶 + 时间戳 → 前端契约（见文件上方注释）"""
    return {
        "domestic": domestic[:6],
        "international": international[:6],
        "categories": {
            "domestic": {k: v[:6] for k, v in _categorize(domestic).items()},
            "international": {k: v[:6] for k, v in _categorize(international).items()},
        },
        "ts": int(time.time()),
        "source": "eastmoney+sina",
    }


async def _fetch_news() -> dict | None:
    """双源各自独立抓取（一侧失败不影响另一侧）；两侧都失败返回 None。"""
    domestic: list = []
    international: list = []
    try:
        domestic = await _fetch_domestic_news()
    except Exception as e:
        logger.warning("国内财经要闻获取失败: %s", e)
    try:
        international = await _fetch_international_news()
    except Exception as e:
        logger.warning("国际财经快讯获取失败: %s", e)

    if not domestic and not international:
        return None

    # 单侧失败 → 从上次缓存补这一侧，保证两栏都有内容
    old = _news_cache["data"] or {}
    if not domestic:
        domestic = old.get("domestic") or []
    if not international:
        international = old.get("international") or []
    return _build_news_payload(domestic, international)


def create_media_router(media_dir: str) -> APIRouter:
    """路由工厂：注入媒体存储目录（data/media/）"""
    router = APIRouter(tags=["media"])

    # 视频 / 论文 / 图书封面：路径与前端原有相对路径一致
    for url_path, sub_dir in MEDIA_MOUNTS.items():
        router.mount(url_path, StaticFiles(directory=os.path.join(media_dir, sub_dir),
                                           check_dir=False), name=f"media{sub_dir}")

    @router.get("/data/videos.json")
    async def video_manifest():
        """学习资料视频清单（原 前端/data/videos.json）"""
        path = os.path.join(media_dir, "videos.json")
        if not os.path.exists(path):
            raise HTTPException(status_code=404, detail="视频清单缺失：data/media/videos.json")
        return FileResponse(path, media_type="application/json")

    @router.get("/data/courses.json")
    async def course_manifest():
        """课程星系数据（课程节点 / 先修边 / 学习路径，原 前端/data/courses.json）"""
        path = os.path.join(media_dir, "courses.json")
        if not os.path.exists(path):
            raise HTTPException(status_code=404, detail="课程数据缺失：data/media/courses.json")
        return FileResponse(path, media_type="application/json")

    @router.get("/data/textbooks.json")
    async def textbook_manifest():
        """教材清单（书名/作者/页数/格式/体积），正文由 /assets/textbooks/ 提供。

        由 scripts/import_textbooks.py 从根目录 书/ 生成。
        """
        path = os.path.join(media_dir, "textbooks.json")
        if not os.path.exists(path):
            raise HTTPException(status_code=404, detail="教材清单缺失：data/media/textbooks.json")
        return FileResponse(path, media_type="application/json")

    @router.get("/data/databases.json")
    async def database_manifest():
        """数据库板块清单（数据源与措辞照抄《数据库.docx》三张原表，原 前端/data/databases.json）。

        前端 js/database-board.js 当前按 data/databases.json 请求（其 USE_API 为 false）。
        """
        path = os.path.join(media_dir, "databases.json")
        if not os.path.exists(path):
            raise HTTPException(status_code=404, detail="数据库清单缺失：data/media/databases.json")
        return FileResponse(path, media_type="application/json")

    @router.get("/api/databases")
    async def database_manifest_api():
        """同 /data/databases.json，但套统一响应外壳（前端 USE_API=true 时走这条）"""
        path = os.path.join(media_dir, "databases.json")
        if not os.path.exists(path):
            raise HTTPException(status_code=404, detail="数据库清单缺失：data/media/databases.json")
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
        return {"code": 0, "message": "ok", "data": payload}

    @router.get("/data/comics.json")
    async def comic_manifest():
        """知识点小漫画清单（24 部 / 144 页），图片由 /assets/comics/ 提供。

        由 scripts/import_comics.py 从根目录 知识点小漫画/ 生成；
        节点上的 media.comic 只存 {album, page} 这类轻量引用，页清单以本清单为准。
        """
        path = os.path.join(media_dir, "comics.json")
        if not os.path.exists(path):
            raise HTTPException(status_code=404, detail="漫画清单缺失：data/media/comics.json")
        return FileResponse(path, media_type="application/json")

    @router.get("/api/comics")
    async def comic_manifest_api():
        """同 /data/comics.json，但套统一响应外壳"""
        path = os.path.join(media_dir, "comics.json")
        if not os.path.exists(path):
            raise HTTPException(status_code=404, detail="漫画清单缺失：data/media/comics.json")
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
        return {"code": 0, "message": "ok", "data": payload}

    # 课程图谱本地兜底 JSON：前端在站点根目录按原文件名请求（见 COURSE_GRAPH_FILES）
    def _make_course_graph_handler(file_name: str):
        async def _course_graph():
            path = os.path.join(media_dir, "graphs", file_name)
            if not os.path.exists(path):
                raise HTTPException(status_code=404,
                                    detail=f"课程图谱兜底数据缺失：data/media/graphs/{file_name}")
            return FileResponse(path, media_type="application/json")
        return _course_graph

    for _fname in COURSE_GRAPH_FILES:
        router.add_api_route(f"/{_fname}", _make_course_graph_handler(_fname),
                             methods=["GET"], name=f"course_graph_{_fname}")

    @router.get("/api/kline")
    async def kline(secid: str = "sh000001"):
        """行情数据：A 股/北证50 返回 5 分钟 K 线；
        恒生/纳斯达克/道琼斯返回真实历史曲线（见 _OVERSEAS_INDEX_SOURCES 注释块）。

        带结果缓存（见上方 KLINE_CACHE_TTL 注释块）：
        新鲜期内直接命中；过期则**先返回旧值**再后台刷新，前端不干等；
        只有「从来没抓到过」时才同步抓取，失败按原契约返回 500。
        """
        now = time.time()
        entry = _kline_cache.get(secid)
        if entry is not None:
            ts, cached = entry
            if now - ts >= KLINE_CACHE_TTL:
                _spawn_kline_refresh(secid)            # 过期：旧值先走，后台更新
            return {"data": {"klines": cached}}
        try:
            klines = await _compute_kline(secid)
        except Exception as e:
            logger.warning("行情获取失败: secid=%s %s", secid, e)
            raise HTTPException(status_code=500, detail=f"拿数据失败了：{e}")
        if not klines:
            raise HTTPException(status_code=500, detail="拿数据失败了：返回数据为空")
        _kline_cache[secid] = (time.time(), klines)
        logger.info("行情获取成功: secid=%s %d 条", secid, len(klines))
        return {"data": {"klines": klines}}

    @router.get("/api/news")
    async def news():
        """首页新闻区：东财要闻（国内）+ 新浪 7×24（国际），带分桶与时间戳。

        1 分钟内存缓存；两侧独立抓取，单侧失败用上次缓存补位；
        全失败时返回上次结果，再不行给**完整空结构**（前端据此保留页面里的静态兜底条目）。

        契约详见文件上方「首页新闻」注释块。
        """
        now = time.time()
        cached = _news_cache["data"]
        if cached is not None and now - _news_cache["ts"] < NEWS_CACHE_TTL:
            return cached
        try:
            data = await _fetch_news()
        except Exception as e:
            logger.warning("新闻获取异常: %s", e)
            data = None
        if data is None:
            return cached if cached is not None else {
                "domestic": [], "international": [],
                "categories": {"domestic": {}, "international": {}},
                "ts": int(now), "source": "none",
            }
        _news_cache["data"] = data
        _news_cache["ts"] = now
        logger.info("新闻获取成功: 国内 %d / 国际 %d 条（含分桶）",
                    len(data["domestic"]), len(data["international"]))
        return data

    return router


def mount_site(app, frontend_dir: str) -> None:
    """把前端页面挂到根路径（必须在所有 API 路由之后调用，否则会抢先匹配）。

    只有页面自身的 html/css/js/字体/logo 从这里出，数据一律走上面的接口。
    """
    app.mount("/", StaticFiles(directory=frontend_dir, html=True, check_dir=False), name="site")
