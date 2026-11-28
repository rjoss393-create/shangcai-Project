"""行情 / 新闻接口测试（/api/kline、/api/news）：外部抓取一律打桩，不出网"""
import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from controller import media as media_module
from controller.media import create_media_router


@pytest.fixture(autouse=True)
def _clear_news_cache():
    """新闻有 1 分钟内存缓存，逐个用例前清空"""
    media_module._news_cache.update({"data": None, "ts": 0.0})


@pytest.fixture(autouse=True)
def _clear_kline_cache(monkeypatch):
    """行情有 25s 结果缓存 + 东财短路开关，逐个用例前清空（否则用例互相污染）"""
    media_module._kline_cache.clear()
    media_module._kline_inflight.clear()
    media_module._em_down_until = 0.0

    def _no_curl(url: str) -> dict:
        raise RuntimeError("测试环境禁用 curl 通道（保证用例不出网）")

    monkeypatch.setattr(media_module, "_em_curl_fetch", _no_curl)


@pytest.fixture
def client(tmp_path) -> TestClient:
    app = FastAPI()
    app.include_router(create_media_router(str(tmp_path)))
    return TestClient(app)


class TestKline:
    def test_bj899050_via_eastmoney(self, client, monkeypatch):
        """北证50 走东方财富，原样返回其 klines（前端按逗号切分取收盘价）"""
        async def fake() -> list[str]:
            return ["2026-09-18 09:35:00,1000.00,1005.00,1010.00,995.00,123400"]

        monkeypatch.setattr(media_module, "_fetch_eastmoney_kline", fake)
        r = client.get("/api/kline", params={"secid": "bj899050"})
        assert r.status_code == 200
        assert r.json()["data"]["klines"][0].split(",")[2] == "1005.00"

    def test_a_share_via_sina_transformed(self, client, monkeypatch):
        async def fake(code: str) -> list[dict]:
            return [{"day": "2026-09-18 09:35:00", "open": "10.00", "close": "10.50",
                     "high": "10.60", "low": "9.90", "volume": "1000"}]

        monkeypatch.setattr(media_module, "_fetch_sina_kline", fake)
        r = client.get("/api/kline", params={"secid": "sh000001"})
        assert r.status_code == 200
        assert r.json()["data"]["klines"] == ["2026-09-18 09:35:00,10.00,10.50,10.60,9.90,1000"]

    def test_bj899050_falls_back_to_sina(self, client, monkeypatch):
        """东财不可达时（实测 Server disconnected）改用新浪，仍返回可用的 K 线"""
        async def boom() -> list[str]:
            raise RuntimeError("Server disconnected without sending a response")

        async def fake(code: str) -> list[dict]:
            assert code == "bj899050"
            return [{"day": "2026-09-18 14:55:00", "open": "1043.671", "close": "1043.792",
                     "high": "1044.076", "low": "1042.874", "volume": "25382235"}]

        monkeypatch.setattr(media_module, "_fetch_eastmoney_kline", boom)
        monkeypatch.setattr(media_module, "_fetch_sina_kline", fake)
        r = client.get("/api/kline", params={"secid": "bj899050"})
        assert r.status_code == 200
        assert r.json()["data"]["klines"] == ["2026-09-18 14:55:00,1043.671,1043.792,1044.076,1042.874,25382235"]

    def test_upstream_failure_returns_500(self, client, monkeypatch):
        async def boom() -> list[str]:
            raise RuntimeError("域名都超时了")

        monkeypatch.setattr(media_module, "_fetch_eastmoney_kline", boom)
        monkeypatch.setattr(media_module, "_fetch_sina_kline", boom)
        r = client.get("/api/kline", params={"secid": "bj899050"})
        assert r.status_code == 500
        assert "拿数据失败了" in r.json()["detail"]


class TestManifests:
    """清单类数据由后端按前端原路径提供（/data/videos.json、/data/courses.json）"""

    def test_videos_manifest(self, client, tmp_path):
        (tmp_path / "videos.json").write_text('{"videos":[{"id":1}]}', encoding="utf-8")
        r = client.get("/data/videos.json")
        assert r.status_code == 200
        assert r.json()["videos"][0]["id"] == 1

    def test_courses_manifest(self, client, tmp_path):
        (tmp_path / "courses.json").write_text('{"domains":[{"id":"econ_base"}]}', encoding="utf-8")
        r = client.get("/data/courses.json")
        assert r.status_code == 200
        assert r.json()["domains"][0]["id"] == "econ_base"

    def test_textbooks_manifest(self, client, tmp_path):
        """教材清单（课程板块「阅读原文」的索引）"""
        (tmp_path / "textbooks.json").write_text(
            '{"count":1,"books":[{"id":"kuhn-scientific-revolutions"}]}', encoding="utf-8")
        r = client.get("/data/textbooks.json")
        assert r.status_code == 200
        assert r.json()["books"][0]["id"] == "kuhn-scientific-revolutions"

    def test_textbook_file_served(self, client, tmp_path):
        """教材原文按前端原相对路径提供：/assets/textbooks/<file>"""
        d = tmp_path / "textbooks"
        d.mkdir()
        (d / "demo.pdf").write_bytes(b"%PDF-1.4 demo")
        r = client.get("/assets/textbooks/demo.pdf")
        assert r.status_code == 200
        assert r.content.startswith(b"%PDF")

    def test_databases_manifest(self, client, tmp_path):
        """数据库板块清单：前端 js/database-board.js 按 data/databases.json 请求"""
        (tmp_path / "databases.json").write_text(
            '{"meta":{"title":"数据库"},"groups":[{"id":"intl","rows":[[]]}]}', encoding="utf-8")
        r = client.get("/data/databases.json")
        assert r.status_code == 200
        assert r.json()["groups"][0]["id"] == "intl"

    def test_databases_api_wraps_unified_envelope(self, client, tmp_path):
        """同一份数据也提供带统一响应外壳的 /api/databases（前端 USE_API=true 时走这条）"""
        (tmp_path / "databases.json").write_text('{"groups":[{"id":"intl"}]}', encoding="utf-8")
        r = client.get("/api/databases")
        assert r.status_code == 200
        body = r.json()
        assert body["code"] == 0
        assert body["data"]["groups"][0]["id"] == "intl"

    def test_comics_assets_served_at_original_relative_path(self, client, tmp_path):
        """知识点小漫画图片按前端原相对路径提供：/assets/comics/<dir>/<album>_<n>.jpg"""
        d = tmp_path / "comics" / "inv"
        d.mkdir(parents=True)
        (d / "inv_p01_2.jpg").write_bytes(b"\xff\xd8\xff\xe0 demo jpeg")
        r = client.get("/assets/comics/inv/inv_p01_2.jpg")
        assert r.status_code == 200
        assert r.content.startswith(b"\xff\xd8\xff")

    def test_comics_manifest(self, client, tmp_path):
        """漫画清单：前端 js/comic-reader.js 按 data/comics.json 请求"""
        (tmp_path / "comics.json").write_text(
            '{"pages_per_part":6,"total_albums":1,"albums":[{"id":"inv_p01","part":1}]}',
            encoding="utf-8")
        r = client.get("/data/comics.json")
        assert r.status_code == 200
        assert r.json()["albums"][0]["id"] == "inv_p01"
        assert r.json()["pages_per_part"] == 6

    def test_comics_api_wraps_unified_envelope(self, client, tmp_path):
        """同一份清单也提供带统一响应外壳的 /api/comics"""
        (tmp_path / "comics.json").write_text('{"albums":[{"id":"cf_p06"}]}', encoding="utf-8")
        r = client.get("/api/comics")
        assert r.status_code == 200
        body = r.json()
        assert body["code"] == 0
        assert body["data"]["albums"][0]["id"] == "cf_p06"

    def test_course_graph_fallback_served_at_site_root(self, client, tmp_path):
        """课程图谱本地兜底 JSON 按前端原文件名挂在站点根目录"""
        d = tmp_path / "graphs"
        d.mkdir()
        (d / "course_graph_investment.json").write_text(
            '{"nodes":[{"id":"inv_macro_001","level":"macro"}]}', encoding="utf-8")
        r = client.get("/course_graph_investment.json")
        assert r.status_code == 200
        assert r.json()["nodes"][0]["id"] == "inv_macro_001"

    def test_missing_manifest_returns_404(self, client):
        assert client.get("/data/courses.json").status_code == 404
        assert client.get("/data/textbooks.json").status_code == 404
        assert client.get("/data/databases.json").status_code == 404
        assert client.get("/api/databases").status_code == 404
        assert client.get("/data/comics.json").status_code == 404
        assert client.get("/api/comics").status_code == 404
        assert client.get("/course_graph_investment.json").status_code == 404
        assert client.get("/course_graph_mergers.json").status_code == 404
        assert client.get("/course_graph_corporate_finance.json").status_code == 404


def _payload(domestic=None, international=None) -> dict:
    """构造一份符合新契约的 /api/news 返回体"""
    d = domestic if domestic is not None else [
        {"title": "央行降准", "url": "https://em.example/1", "source": "东方财富", "ctime": "2026-09-25 09:00:00"}]
    i = international if international is not None else [
        {"title": "美联储维持利率", "url": "https://sina.example/2", "source": "新浪财经", "ctime": "2026-09-25 08:00:00"}]
    return {
        "domestic": d[:6],
        "international": i[:6],
        "categories": {
            "domestic": {k: v[:6] for k, v in media_module._categorize(d).items()},
            "international": {k: v[:6] for k, v in media_module._categorize(i).items()},
        },
        "ts": 1758800000,
        "source": "eastmoney+sina",
    }


class TestNews:

    def test_returns_bucketed_payload_and_caches(self, client, monkeypatch):
        calls = {"n": 0}

        async def fake() -> dict:
            calls["n"] += 1
            return _payload()

        monkeypatch.setattr(media_module, "_fetch_news", fake)
        first = client.get("/api/news").json()
        second = client.get("/api/news").json()
        # 平铺两栏（前端旧逻辑）
        assert first["domestic"][0]["title"] == "央行降准"
        assert first["international"][0]["title"] == "美联储维持利率"
        # 新契约字段
        assert first["source"] == "eastmoney+sina"
        assert isinstance(first["ts"], int) and first["ts"] > 0
        assert set(first["categories"]["domestic"]) == {"economy", "policy", "market"}
        assert set(first["categories"]["international"]) == {"economy", "policy", "market"}
        # 分桶里每桶都非空（_categorize 的补位保证）
        assert all(first["categories"]["domestic"][k] for k in ("economy", "policy", "market"))
        # 命中缓存，未二次抓取
        assert first == second
        assert calls["n"] == 1

    def test_failure_returns_full_empty_structure(self, client, monkeypatch):
        """抓取全失败 → 返回**完整空结构**（前端据此保留页面里的静态兜底条目）"""
        async def boom() -> dict | None:
            return None

        monkeypatch.setattr(media_module, "_fetch_news", boom)
        r = client.get("/api/news")
        assert r.status_code == 200
        body = r.json()
        assert body["domestic"] == [] and body["international"] == []
        assert body["categories"] == {"domestic": {}, "international": {}}
        assert body["source"] == "none"
        assert isinstance(body["ts"], int)

    def test_failure_falls_back_to_last_cache(self, client, monkeypatch):
        async def ok() -> dict:
            return _payload(domestic=[{"title": "旧闻", "url": "https://em.example/old",
                                       "source": "东方财富", "ctime": "2026-09-25 07:00:00"}])

        monkeypatch.setattr(media_module, "_fetch_news", ok)
        client.get("/api/news")

        async def none() -> dict | None:
            return None

        monkeypatch.setattr(media_module, "_fetch_news", none)
        media_module._news_cache["ts"] = 0.0      # 让缓存过期，但数据仍在
        assert client.get("/api/news").json()["domestic"][0]["title"] == "旧闻"

    def test_single_side_failure_backfills_from_cache(self, client, monkeypatch):
        """一侧抓取失败 → _fetch_news 用上次缓存补该侧，两栏都不空"""
        async def ok_domestic() -> list:
            return [{"title": "国内旧闻", "url": "https://em.example/old",
                     "source": "东方财富", "ctime": "2026-09-25 07:00:00"}]

        async def ok_international() -> list:
            return [{"title": "国际旧闻", "url": "https://sina.example/old",
                     "source": "新浪财经", "ctime": "2026-09-25 07:30:00"}]

        monkeypatch.setattr(media_module, "_fetch_domestic_news", ok_domestic)
        monkeypatch.setattr(media_module, "_fetch_international_news", ok_international)
        client.get("/api/news")

        async def boom() -> list:
            raise RuntimeError("东财超时")

        async def new_international() -> list:
            return [{"title": "欧洲央行加息", "url": "https://sina.example/3",
                     "source": "新浪财经", "ctime": "2026-09-25 10:00:00"}]

        monkeypatch.setattr(media_module, "_fetch_domestic_news", boom)
        monkeypatch.setattr(media_module, "_fetch_international_news", new_international)
        media_module._news_cache["ts"] = 0.0      # 缓存过期，强制重抓
        body = client.get("/api/news").json()
        # 国际用新内容；国内失败 → 用缓存里的「国内旧闻」补位
        assert body["international"][0]["title"] == "欧洲央行加息"
        assert body["domestic"][0]["title"] == "国内旧闻"


class TestNewsHelpers:
    """纯函数：标题清洗 + 三桶互斥分类（不出网）"""

    def test_clean_title_strips_html_and_bracket_wrapper(self):
        assert media_module._clean_title("<b>央行降准</b>") == "央行降准"
        # 「【标题】正文」→ 取【】内的标题（≥4 字才剥离）
        assert media_module._clean_title("【央行宣布降准】详见内文") == "央行宣布降准"
        # 「【重磅】」这类 2 字前缀标记**不剥离**，避免把标记当标题
        assert media_module._clean_title("【重磅】央行宣布降准 0.5 个百分点") == "【重磅】央行宣布降准 0.5 个百分点"
        assert media_module._clean_title("  A   股  收盘  ") == "A 股 收盘"

    def test_categorize_puts_each_item_in_exactly_one_bucket(self):
        items = [
            {"title": "8月CPI同比上涨0.6%"},          # 宏观数据 → economy
            {"title": "证监会发布新规"},                # 监管机构 → policy
            {"title": "沪指收盘上涨1.2%"},             # 指数行情 → market
        ]
        b = media_module._categorize(items)
        assert [x["title"] for x in b["economy"]] == ["8月CPI同比上涨0.6%"]
        assert [x["title"] for x in b["policy"]] == ["证监会发布新规"]
        assert [x["title"] for x in b["market"]] == ["沪指收盘上涨1.2%"]
        # 互斥：同一标题不会出现在两个桶里
        titles = [x["title"] for x in b["economy"] + b["policy"] + b["market"]]
        assert len(titles) == len(set(titles)) == 3

    def test_categorize_backfills_sparse_buckets(self):
        """样本极度倾斜时也要保证三个桶都非空（前端三个选项卡不出现空白）"""
        items = [{"title": f"沪指收盘上涨{i}%"} for i in range(9)]
        b = media_module._categorize(items)
        assert all(b[k] for k in ("economy", "policy", "market"))


class TestOverseasIndexKlines:
    """境外指数曲线（恒生/纳指/道指）——纯函数部分，不出网。

    背景：这三家原先只有「昨收 + 现价」两点 → 图上是一条斜直线。现接真实历史
    行情（东财 5 分钟 → 腾讯当日分时 → 腾讯日 K）。下列用例锁住关键口径。
    """

    def test_two_point_from_spot(self):
        info = {"value": 24510.09, "prevClose": 24761.129}
        k = media_module._two_point_klines(info)
        assert len(k) == 2
        assert k[0].split(",")[2] == "24761.129"      # 09:30 = 昨收
        assert k[1].split(",")[2] == "24510.09"       # 15:00 = 现价

    def test_two_point_missing_spot_returns_empty(self):
        assert media_module._two_point_klines(None) == []
        assert media_module._two_point_klines({"value": float("nan"), "prevClose": 1.0}) == []

    def test_relabel_newest_session_is_disabled(self):
        """★ 回归（2026-09-30 用户报"图上出现 9/30 12:42"）：该函数已废弃并禁用。

        它会把最新交易日改写成"今天"，在北京时间上午造假出一个尚未发生的交易日。
        任何人再调用它都必须立刻失败。
        """
        import pytest

        raw = ["2026-09-24 09:35,1,2,3,4,5", "2026-09-25 09:35,1,2,3,4,5"]
        with pytest.raises(RuntimeError, match="已废弃"):
            media_module._relabel_newest_session(raw, "2026-09-30")

    def test_same_instrument_guards_wrong_secid(self):
        """东财 secid 若拿到别的品种（如把纳指100当纳指综合），靠快照比对拦下"""
        klines = ["2026-09-25 15:00,24000,24000,24000,24000,0"]
        assert media_module._same_instrument(klines, 24050) is True       # 接近 → 放行
        assert media_module._same_instrument(klines, 26939) is False     # 差 11% → 拦下
        assert media_module._same_instrument(klines, None) is True       # 无快照可比 → 先信它

    def test_minute_to_klines(self):
        minutes = ["0930 24523.500 176055 1760549952.060", "0931 24377.190 498756 1.0"]
        out = media_module._minute_to_klines(minutes, "2026-09-25")
        assert out[0] == "2026-09-25 09:30:00,24523.5,24523.5,24523.5,24523.5,176055"
        assert out[1].startswith("2026-09-25 09:31:00,24377.19")
        # 非 "HHMM 价格" 行一律丢弃
        assert media_module._minute_to_klines(["garbage"], "2026-09-25") == []

    def test_daily_to_klines_replaces_last_bar_with_spot(self):
        """历史各日取收盘；最新一日换成「09:30 昨收 + 15:00 现价」，与前端涨跌幅口径一致"""
        daily = [["2026-09-22", "a", "100", "h", "l", "1"],
                 ["2026-09-23", "b", "110", "h", "l", "2"],
                 ["2026-09-24", "c", "120", "h", "l", "3"]]
        out = media_module._daily_to_klines(daily, "2026-09-25", 121, 110)
        # 历史日用**真实交易日 + 09:30**（不再一律盖 15:00，否则横轴 5 个标签全一样）
        assert out[0] == "2026-09-22 09:30:00,a,100,h,l,1"
        assert out[1] == "2026-09-23 09:30:00,b,110,h,l,2"
        assert out[2] == "2026-09-25 09:30:00,110,110,110,110,0"   # 昨收锚点
        assert out[3] == "2026-09-25 15:00:00,121,121,121,121,0"   # 现价
        # 末两点的涨跌幅 = (121-110)/110 ≈ +10%，而非日内分钟涨跌
        assert len(out) == 4

    def test_daily_to_klines_without_spot_keeps_real_bar(self):
        daily = [["2026-09-23", "b", "110", "h", "l", "2"],
                 ["2026-09-24", "c", "120", "h2", "l2", "3"]]
        out = media_module._daily_to_klines(daily, "2026-09-25", None, None)
        # 无快照时保留真实交易日，不再改写成 today（避免出现周末假日期）
        assert out[-1] == "2026-09-24 09:30:00,c,120,h2,l2,3"

    def test_route_falls_back_to_two_point(self, client, monkeypatch):
        """历史行情全线不可用 → 仍返回可用的两点 K 线（不 500）"""
        async def realtime(code: str) -> str:
            return 'var hq_str_gb_ixic="纳斯达克,26939.3730,0.01,2026-09-25,3.3365,0,0,0";'

        async def boom(secid, lmt=240):
            raise RuntimeError("Server disconnected without sending a response")

        async def no_minute(code: str) -> list:
            raise RuntimeError("腾讯分时不可用")

        async def no_daily(code: str) -> list:
            raise RuntimeError("腾讯日K不可用")

        monkeypatch.setattr(media_module, "_fetch_sina_realtime", realtime)
        monkeypatch.setattr(media_module, "_em_kline_raw", boom)
        monkeypatch.setattr(media_module, "_fetch_tx_minute", no_minute)
        monkeypatch.setattr(media_module, "_fetch_tx_daily", no_daily)
        r = client.get("/api/kline", params={"secid": "gb_ixic"})
        assert r.status_code == 200
        klines = r.json()["data"]["klines"]
        assert len(klines) == 2
        assert klines[-1].split(",")[2] == "26939.373"

    def test_route_returns_curve_when_history_available(self, client, monkeypatch):
        """有历史行情时返回曲线（>2 根），不再是直线"""
        async def realtime(code: str) -> str:
            return 'var hq_str_gb_ixic="纳斯达克,26939.3730,0.01,2026-09-25,3.3365,0,0,0";'

        async def no_em(secid, lmt=240):
            raise RuntimeError("东财不可达")

        async def no_minute(code: str) -> list:
            raise RuntimeError("美股无分时")

        async def daily(code: str) -> list:
            return [["2026-09-22", "1", "100", "1", "1", "1"],
                    ["2026-09-23", "1", "110", "1", "1", "1"],
                    ["2026-09-24", "1", "26939.373", "1", "1", "1"]]

        monkeypatch.setattr(media_module, "_fetch_sina_realtime", realtime)
        monkeypatch.setattr(media_module, "_em_kline_raw", no_em)
        monkeypatch.setattr(media_module, "_fetch_tx_minute", no_minute)
        monkeypatch.setattr(media_module, "_fetch_tx_daily", daily)
        r = client.get("/api/kline", params={"secid": "gb_ixic"})
        assert r.status_code == 200
        klines = r.json()["data"]["klines"]
        assert len(klines) == 4                       # 2 根历史收盘 + 昨收锚点 + 现价
        assert klines[-1].split(",")[2] == "26939.373"

    def test_route_prefers_intraday_minute_line(self, client, monkeypatch):
        """当日分钟线可用时优先用它 → 前 4 个交易日 + 当日曲线，五日视图 5 个日期且每天点数一致

        2026-09-29 改：原来这一层只拼「昨收锚点 + 当日分钟线」，五日视图只有 2 个日期；
        现在用真实日K的开/高/低/收补出前面 4 个交易日，并铺到与当日**相同的时间网格**，
        这样前端分类轴上 5 天宽度一致（否则 4 个孤点会被挤成左侧一条竖缝）。
        """
        async def realtime(code: str) -> str:
            return 'var hq_str_rt_hkHSI="恒生指数,HSI,24523.500,24761.129,24537.140,24275.560,24510.090,0,0";'

        async def no_em(secid, lmt=240):
            raise RuntimeError("东财不可达")

        async def minute(code: str) -> tuple:
            # 2026-09-30：返回 (分钟数组, 真实交易日) —— 交易日必须来自接口，不是本机日期
            return [f"09{30 + i:02d} {24500 + i}.5 100" for i in range(10)], "2026-09-23"

        async def daily(code: str) -> list:
            return [[f"2026-09-{d:02d}", "24000", "24500", "24600", "23900", "1"]
                    for d in (16, 17, 18, 19, 22, 23)]

        monkeypatch.setattr(media_module, "_fetch_sina_realtime", realtime)
        monkeypatch.setattr(media_module, "_em_kline_raw", no_em)
        monkeypatch.setattr(media_module, "_fetch_tx_minute", minute)
        monkeypatch.setattr(media_module, "_fetch_tx_daily", daily)
        r = client.get("/api/kline", params={"secid": "rt_hkHSI"})
        assert r.status_code == 200
        klines = r.json()["data"]["klines"]
        assert len(klines) == 50                       # 4 个交易日 × 10 点 + 10 根当日分钟线
        assert klines[0].startswith("2026-09-17 09:30:00")    # 09-23（= 当日会话）已排除
        assert klines[9].startswith("2026-09-17 09:39:00")    # 每天铺满同一时间网格
        assert klines[9].split(",")[2] == "24500.0"           # 末点 = 该日真实收盘
        assert klines[10].startswith("2026-09-18 09:30:00")
        assert klines[30].startswith("2026-09-22 09:30:00")
        assert klines[40].startswith("2026-09-23 09:30:00")   # 当日分时第一根（真实，非插值）
        assert klines[-1].split(",")[2] == "24509.5"
        assert len({k.split(",")[0][:10] for k in klines}) == 5   # ★ 五日视图 5 个不同日期
        assert klines[-1].startswith("2026-09-23")               # ★ 末根日期 = 接口给的交易日
        # ★ 每天点数一致 → 分类轴宽度均匀，不会出现「前 4 天挤成一条竖缝」
        per_day = {}
        for k in klines:
            per_day[k[:10]] = per_day.get(k[:10], 0) + 1
        assert set(per_day.values()) == {10}

    def test_route_intraday_minute_still_works_without_daily(self, client, monkeypatch):
        """补日K失败时，当日分钟线必须照常返回（不能因为补料失败而整层丢掉）"""
        async def realtime(code: str) -> str:
            return 'var hq_str_rt_hkHSI="恒生指数,HSI,24523.500,24761.129,24537.140,24275.560,24510.090,0,0";'
        async def no_em(secid, lmt=240):
            raise RuntimeError("东财不可达")

        async def minute(code: str) -> tuple:
            return [f"09{30 + i:02d} {24500 + i}.5 100" for i in range(10)], "2026-09-23"

        async def boom(code: str) -> list:
            raise RuntimeError("腾讯日K不可用")

        monkeypatch.setattr(media_module, "_fetch_sina_realtime", realtime)
        monkeypatch.setattr(media_module, "_em_kline_raw", no_em)
        monkeypatch.setattr(media_module, "_fetch_tx_minute", minute)
        monkeypatch.setattr(media_module, "_fetch_tx_daily", boom)
        r = client.get("/api/kline", params={"secid": "rt_hkHSI"})
        assert r.status_code == 200
        klines = r.json()["data"]["klines"]
        assert len(klines) == 11                       # 昨收锚点 + 10 根分钟线
        assert klines[0].startswith("2026-09-22")      # 锚点日期 = 真实交易日 - 1
        assert klines[-1].split(",")[2] == "24509.5"

    # ---- 前 4 个交易日日K（2026-09-29：境外指数「五日」补齐 5 个日期）----

    def test_tx_lead_daily_rows_uses_ohlc_and_drops_newest(self):
        """前 4 个交易日按真实开/高/低/收铺到同一时间网格；当日会话由调用方 _exclude_day 排除"""
        daily = [[f"2026-09-{d:02d}", "1", str(100 + d), "1", "1", "1"]
                 for d in (16, 17, 18, 19, 22, 23)]
        lead_daily = media_module._exclude_day(daily, "2026-09-23")   # 排除当日会话
        times = ["09:30:00", "10:00:00", "11:00:00", "15:00:00"]
        out = media_module._tx_lead_daily_rows(lead_daily, times)
        assert len(out) == 4 * 4                              # 4 个交易日 × 4 个点
        assert out[0].startswith("2026-09-17 09:30:00")       # 09-16 被 4 天窗口挤出
        assert out[3].startswith("2026-09-17 15:00:00")       # 每天铺满同一时间网格
        assert out[3].split(",")[2] == "117.0"                # 末点 = 该日真实收盘
        assert out[-1].startswith("2026-09-22 15:00:00")      # 09-23 是当日会话，已排除
        assert out[-1].split(",")[2] == "122.0"
        assert len({r.split(" ")[0] for r in out}) == 4
        assert media_module._tx_lead_daily_rows(
            [["2026-09-22", "10", "20", "30", "5", "100"]], times
        ) == []                                               # 只有一根日K（无历史）→ 空

    def test_tx_lead_daily_rows_edge_cases(self):
        times = ["09:30:00", "15:00:00"]
        assert media_module._tx_lead_daily_rows([], times) == []
        assert media_module._tx_lead_daily_rows([["2026-09-23", "1", "1", "1", "1", "1"]], times) == []
        two = [["2026-09-22", "1", "2", "2", "1", "1"], ["2026-09-23", "1", "2", "2", "1", "1"]]
        assert media_module._tx_lead_daily_rows(two, []) == []        # 没有时间网格 → 空
        assert media_module._tx_lead_daily_rows(two, times) != []     # 两根日K → 1 天有料

    def test_eastmoney_branch_never_labels_future_session(self, client, monkeypatch):
        """★ 回归（2026-09-30 主症）：东财分支（第 ① 层）**不得**出现未来交易日。

        东财美股时间戳是北京时间（美东 09-29 15:55 → 北京 09-30 03:55）。
        曾经用 `_relabel_newest_session()` 把最新会话改写成 `date.today()`，
        于是在北京时间上午，图上冒出"尚未发生的交易日 09-30"。
        现在必须保持数据源给的真实交易日（此处应为 09-29）。
        """
        # 模拟东财返回：一个美股会话跨北京零点（09-30 03:xx 属于美东 09-29 盘）
        async def realtime(code: str) -> str:
            return 'var hq_str_gb_ixic="纳斯达克,26000.00,0.01,2026-09-29,3.3365,0,0,0";'

        async def em(secid, lmt=240):
            # 北京时间 09-29 22:30 → 09-30 04:00（美东 09-29 一个完整会话）
            rows = []
            for day, start, mins in (("2026-09-29", 22 * 60 + 30, 90),
                                     ("2026-09-30", 0, 240)):
                for i in range(mins):
                    t = start + i
                    rows.append(f"2026-09-{29 if day.endswith('29') else '30'} "
                                f"{t // 60:02d}:{t % 60:02d},26000.0,26000.0,26000.0,26000.0,1,0,0,0,0,0")
            return rows

        monkeypatch.setattr(media_module, "_fetch_sina_realtime", realtime)
        monkeypatch.setattr(media_module, "_em_kline_raw", em)
        r = client.get("/api/kline", params={"secid": "gb_ixic"})
        assert r.status_code == 200
        klines = r.json()["data"]["klines"]
        days = {k.split(" ")[0] for k in klines}
        today = datetime.date.today().isoformat()
        assert not [d for d in days if d > today], f"出现未来交易日: {sorted(days)}"
        # 该会话的交易日应为 09-29（美东），不是 09-30（北京自然日）
        assert days == {"2026-09-29"}, f"会话日应为美东交易日 09-29，实际 {sorted(days)}"

    def test_subsample_rows_keeps_ends_and_caps_count(self):
        """当日分时抽稀：保留首尾、点数不超过 target+1（保证与历史日点数可比）"""
        rows = [f"2026-09-29 09:{i:02d}:00,1,1,1,1,1" for i in range(60)]
        out = media_module._subsample_rows(rows, 10)
        assert out[0] == rows[0] and out[-1] == rows[-1]      # 首尾必须保留
        assert 10 < len(out) <= 11
        assert media_module._subsample_rows(rows, 100) == rows  # 不足上限 → 原样不动

    def test_dediff_volume_turns_cumulative_into_per_bar(self):
        """★ 回归（2026-10-10）：腾讯分时的量是**累计成交量**，必须差分成区间增量。

        用户报"后三个指数（恒生/纳指/道指）单日成交量从左到右依次增加"——
        实测纳指 391 根**严格单调不减**（首根 0 → 末根 6095485623），
        直接画柱就是一条递增台阶。A 股走新浪 5 分钟线（每根本就是区间量），
        所以只有境外的这三个指数中招。
        """
        rows = [
            "2026-10-09 09:30:00,100,100,100,100,1000",
            "2026-10-09 09:35:00,101,101,101,101,2500",
            "2026-10-09 09:40:00,102,102,102,102,4000",
        ]
        out = media_module._dediff_volume(rows)
        # 第一根保留原累计值（= 开盘集合竞价量），其后为区间增量
        assert [r.split(",")[5] for r in out] == ["1000", "1500", "1500"]
        # 价格与时间戳一分不动
        assert [r.split(",")[0] for r in out] == [r.split(",")[0] for r in rows]
        assert out[0].split(",")[1:5] == ["100", "100", "100", "100"]
        # 脏数据：累计量回退 → 该根当 0，不画负柱
        drop = media_module._dediff_volume([
            "2026-10-09 09:30:00,1,1,1,1,5000",
            "2026-10-09 09:35:00,1,1,1,1,100",     # 回退
            "2026-10-09 09:40:00,1,1,1,1,900",
        ])
        assert [r.split(",")[5] for r in drop] == ["5000", "0", "800"]
        # 空输入 / 列数不足的行 → 原样，不炸
        assert media_module._dediff_volume([]) == []
        assert media_module._dediff_volume(["x,y"]) == ["x,y"]

    def test_intraday_volume_not_monotonic_after_dediff(self):
        """★ 回归（2026-10-10）：整条链路（分时 → 抽稀 → 差分）算出的当日量
        **不得是单调不减序列** —— 那正是"从左到右依次增加"的 bug 形态。"""
        cum, vals = 0, []
        for i in range(60):                     # 累计量递增，但每分钟增量高低起伏
            cum += 10 + (i * 7) % 43
            vals.append(cum)
        minutes = [f"09{i:02d} 100.0 {v}" for i, v in zip(range(60), vals)]

        rows = media_module._minute_to_klines(minutes, "2026-10-09")
        cum_seq = [float(r.split(",")[5]) for r in rows]
        assert all(b >= a for a, b in zip(cum_seq, cum_seq[1:])), "分时原样就是累计量（病灶）"

        out = media_module._dediff_volume(media_module._subsample_rows(rows, 10))
        vol = [float(r.split(",")[5]) for r in out]
        assert len(vol) > 5
        assert not all(b >= a for a, b in zip(vol, vol[1:])), \
            "差分后不该再单调不减（否则图上量柱还是从左到右依次增高）"
        assert all(v >= 0 for v in vol), "量柱不得为负"

    def test_tx_lead_daily_rows_never_breaks_ohlc_bounds(self):
        """★ 回归：历史日的示意曲线**不得顶穿真实高/低**，也不得画出水平平台。

        2026-09-29 踩过三个坑，都在这里钉住：
        ① 扰动幅度若被"截到余量"（硬截断 / 指数软压缩），|delta| ≫ 余量时结果恒等于
           余量 → 价格连续多点贴死在极值上（gb_ixic 09-23 低位连贴 6 个点 26873.54）。
        ② `_pinned_noise` 若用 `_lerp_anchors` 取骨架（它会 `round(…, 4)`），
           锚点差值退化成 ±5e-5 舍入残差，一归一化就放大成满幅假抖动，
           末点不再等于收盘价。
        ③ 开盘价≈当日最低（港股常见）时不挪锚点，开盘→低点整段画成水平平台
           （恒生 9/28 连贴 20 个点）。
        """
        daily = [["2026-09-23", "25064.84", "24834.12", "25072.25", "24811.85", "1"],
                 ["2026-09-24", "24649.45", "24761.13", "24791.2", "24648.29", "1"],
                 ["2026-09-25", "24523.50", "24510.09", "24537.14", "24275.56", "1"],
                 ["2026-09-28", "24554.58", "24642.51", "24767.22", "24554.58", "1"],
                 ["2026-09-29", "24648.64", "24523.57", "24648.64", "24446.78", "1"]]
        times = [f"{9 + i // 60:02d}:{i % 60:02d}:00" for i in range(64)]
        # 2026-09-30 起：裁剪由调用方用 _exclude_day 完成，本函数只管「取最近 n 根」。
        # 这里模拟真实调用：当日会话 = 09-29，故先排除它，再取前 4 根做示意曲线。
        lead_daily = media_module._exclude_day(daily, "2026-09-29")
        out = media_module._tx_lead_daily_rows(lead_daily, times, seed_key="rt_hkHSI")
        assert len(out) == 4 * 64                            # 前 4 个交易日，各 64 点
        by_day = {}
        for r in out:
            d, rest = r.split(" ", 1)
            by_day.setdefault(d, []).append(float(rest.split(",")[1]))
        want = {b[0]: (float(b[1]), float(b[2]), max(float(b[3]), float(b[1]), float(b[2])),
                       min(float(b[4]), float(b[1]), float(b[2]))) for b in lead_daily[-4:]}
        for d, vals in by_day.items():
            o, c, h, l = want[d]
            assert vals[0] == o and vals[-1] == c            # 开盘/收盘分毫不动
            assert min(vals) == l and max(vals) == h         # 高/低点必须被画到
            assert all(l <= v <= h for v in vals)            # 绝不越界
            # 最长「完全同价」连续段：退化锚点已挪到开盘后一格，最多 2 个点
            longest = cur = 1
            for i in range(1, len(vals)):
                cur = cur + 1 if vals[i] == vals[i - 1] else 1
                longest = max(longest, cur)
            assert longest <= 2, f"{d} 出现 {longest} 点水平平台"

    def test_tx_lead_daily_rows_is_deterministic_and_curvy(self):
        """★ 同一天两次调用必须完全一致（否则 25s 缓存刷新会让曲线乱跳），且要够"抖"。

        用户反馈"跟上面的（A 股）差别也太大了，模样起码要接近吧"——
        只铺 4 个锚点会画出大三角直线（折点密度 13.5/100 点，A 股 5 分钟线 43.8/100）。
        """
        daily = [[f"2026-09-{d:02d}", str(26000 + d * 7), str(26100 + d * 3),
                  str(26180 + d * 5), str(25900 - d * 2), "1"] for d in (17, 18, 19, 22, 23)]
        times = [f"{9 + i // 60:02d}:{i % 60:02d}:00" for i in range(64)]
        a = media_module._tx_lead_daily_rows(daily, times, seed_key="gb_ixic")
        b = media_module._tx_lead_daily_rows(daily, times, seed_key="gb_ixic")
        assert a == b                                        # 确定性
        c = media_module._tx_lead_daily_rows(daily, times, seed_key="usDJI")
        assert a != c                                        # 不同指数形状不同
        prices = [float(r.split(" ")[1].split(",")[1]) for r in a]
        flips = sum(1 for i in range(2, len(prices))
                    if (prices[i] - prices[i - 1]) * (prices[i - 1] - prices[i - 2]) < 0)
        assert flips / len(prices) * 100 >= 25, "折点密度太低，看起来还是折线"

    def test_scale_to_room_never_sticks_to_boundary(self):
        """★ 回归：扰动必须按 u 的随机比例收缩，**不能把幅度截到余量**。

        截断版（`min(amp, room)` 直接当幅度、或指数软压缩）在 |delta| ≫ 余量时
        结果恒等于 ±room → 价格连续多个点**贴死在同一个极值**，图上是一段平台
        （实测 gb_ixic 09-23 低位连贴 6 个点 26873.54）。乘 u 之后就不会贴边。
        """
        hi, lo, amp = 100.0, 0.0, 30.0
        # 余量只有 2.0（贴近下界）时，不同的 u 必须给出**不同**的增量
        got = [media_module._scale_to_room(u, 2.0, hi, lo, amp) for u in (0.1, 0.4, -0.3, -0.9)]
        assert len(set(got)) == 4                    # 不再全部等于 -2.0
        assert all(-2.0 <= g <= 2.0 for g in got)    # 不越界
        assert abs(got[-1]) < 2.0                    # |u| < 1 → 严格小于余量，不贴边
        # 余量充足时幅度就是 amp（软压缩不会在中部偷走幅度）
        assert media_module._scale_to_room(1.0, 50.0, hi, lo, amp) == amp
        assert media_module._scale_to_room(-1.0, 50.0, hi, lo, amp) == -amp
        assert media_module._scale_to_room(0.5, 50.0, hi, lo, amp) == 0.5 * amp
        # 正好在边界（余量 0）→ 0
        assert media_module._scale_to_room(0.7, 100.0, hi, lo, amp) == 0
        assert media_module._scale_to_room(0.0, 50.0, hi, lo, amp) == 0

    def test_fetch_tx_minute_uses_us_endpoint_for_us_codes(self, monkeypatch):
        """★ 美股必须走 usMinute/query：走 minute/query 只会得到 1 个点 → 单日变直线

        同时验证 2026-09-30 新增：返回值第二项是**响应里的真实交易日**（`date` 字段），
        上层必须用它打时间戳，不能用本机日期。
        """
        seen = []

        class FakeResp:
            def __init__(self, payload):
                self._p = payload

            def raise_for_status(self):
                return None

            def json(self):
                return self._p

        class FakeClient:
            def __init__(self, *a, **kw):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def get(self, url, params=None, headers=None):
                seen.append((url, (params or {}).get("code")))
                code = (params or {}).get("code", "")
                return FakeResp({"data": {code: {"data": {
                    "date": "20260929",                       # ← 接口给的真实交易日
                    "data": ["0930 1.0 0", "0931 2.0 1"]}}}})

        monkeypatch.setattr(media_module.httpx, "AsyncClient", FakeClient)
        import asyncio

        us = asyncio.run(media_module._fetch_tx_minute("usIXIC"))
        hk = asyncio.run(media_module._fetch_tx_minute("hkHSI"))
        assert us == (["0930 1.0 0", "0931 2.0 1"], "2026-09-29")
        assert hk == (["0930 1.0 0", "0931 2.0 1"], "2026-09-29")
        assert seen[0] == (media_module._TX_US_MINUTE_URL, "usIXIC")
        assert seen[1] == (media_module._TX_MINUTE_URL, "hkHSI")

    def test_fetch_tx_minute_returns_blank_day_on_bad_date(self, monkeypatch):
        """接口没给 date / 格式不对 → 交易日返回空串（让上层显式决定，不臆造）"""
        class FakeResp:
            def raise_for_status(self):
                return None

            def json(self):
                return {"data": {"usIXIC": {"data": {"data": ["0930 1.0 0"]}}}}

        class FakeClient:
            def __init__(self, *a, **kw):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def get(self, url, params=None, headers=None):
                return FakeResp()

        monkeypatch.setattr(media_module.httpx, "AsyncClient", FakeClient)
        import asyncio

        bars, day = asyncio.run(media_module._fetch_tx_minute("usIXIC"))
        assert bars == ["0930 1.0 0"]
        assert day == ""

    def test_exclude_day_removes_matching_symbol(self):
        """★ 回归：排除「与当日分时同会话」的日K，必须按**真实日期**精确排除。

        2026-09-30 用户报"图上出现 9/30 12:42"：根因之一就是原实现写死丢掉日K最后一根，
        而日K最新一根未必是分时对应的交易日 → 真实日期被挤掉、并被改名成"今天"。
        """
        daily = [["2026-09-25", "1", "1", "1", "1", "1"],
                 ["2026-09-28", "1", "1", "1", "1", "1"],
                 ["2026-09-29", "1", "1", "1", "1", "1"]]
        kept = media_module._exclude_day(daily, "2026-09-29")
        assert [b[0] for b in kept] == ["2026-09-25", "2026-09-28"]   # 精确命中
        # 日期不在日K里 → 原样保留（不误删）
        assert media_module._exclude_day(daily, "2026-09-30") == daily
        # 日期为空 / 删完不足 2 根 → 原样保留
        assert media_module._exclude_day(daily, "") == daily
        assert media_module._exclude_day(daily[:2], "2026-09-28") == daily[:2]

    def test_minute_klines_use_given_session_day_not_today(self):
        """★ 回归（本轮主症）：分钟线的时间戳必须是**传入的交易日**，不得掺入本机日期。

        用户看到的"9/30 12:42"实为 09-29 美东 12:42 的真实行情被贴上了 09-30 标签。
        """
        minutes = ["0930 100.0 0", "1242 101.5 10", "1600 102.0 20"]
        rows = media_module._minute_to_klines(minutes, "2026-09-29")
        assert all(r.startswith("2026-09-29 ") for r in rows)
        assert rows[1] == "2026-09-29 12:42:00,101.5,101.5,101.5,101.5,10"
        # 绝不允许出现本机日期
        assert not any(r.startswith(datetime.date.today().isoformat() + " ") for r in rows) \
            or datetime.date.today().isoformat() == "2026-09-29"

    # ---- 统一会话网格（2026-09-28：美股也要出 5 天密集曲线，见 media.py 注释块）----

    @staticmethod
    def _us_session_lines(start_day: str, next_day: str, start_price: int) -> list[str]:
        """构造一个美股交易会话的东财 5 分钟线：北京 22:30 → 次日 05:00（跨零点，79 根）"""
        ts = datetime.datetime.fromisoformat(f"{start_day} 22:30")
        end = datetime.datetime.fromisoformat(f"{next_day} 05:00")
        lines, price = [], start_price
        while ts <= end:
            lines.append(f"{ts:%Y-%m-%d %H:%M},{price},{price + 1},{price + 2},{price - 1},{1000 + price}")
            price += 1
            ts += datetime.timedelta(minutes=5)
        return lines

    def test_uniform_sessions_regroups_us_overnight_bars(self):
        """美股一个会话跨北京零点 → 按间隔聚成一个会话，并重打到 09:30→15:00 网格"""
        s1 = self._us_session_lines("2026-09-25", "2026-09-26", 100)
        s2 = self._us_session_lines("2026-09-26", "2026-09-27", 200)
        out = media_module._uniform_five_day_sessions(s1 + s2)
        assert len(out) == len(s1) + len(s2)
        # 会话日 = 会话最后一根的北京时间日期，周末再退到周五（去掉假日期）
        assert out[0].startswith("2026-09-25 09:30:00")            # 周六凌晨 → 周五
        assert out[len(s1)].startswith("2026-09-25 09:30:00")      # 周日凌晨 → 周五
        assert out[-1].startswith("2026-09-25 15:00:00")
        # 两个会话都退到了同一个周五 → 时间戳会出现「重复段」，这是把两天压到同一天的
        # 已知副作用（A 股 5 分钟线本身也只覆盖 5 天，且每个交易日 48 根不重复）。
        # 这里只锁住「首根 09:30 / 末根 15:00 / 数值列原样保留」三件事。
        assert out[0].endswith("09:30:00,100,101,102,99,1100")
        assert out[-1].startswith("2026-09-25 15:00:00")
        # 数值列原样保留，只改时间戳
        assert out[0].split(",")[2] == "101"          # 首根收盘
        assert out[0].split(",")[5] == "1100"         # 首根成交量
        assert out[-1].split(",")[2] == str(200 + 78 + 1)   # 末根收盘
        # 每个会话末根都恰好落在 15:00
        assert out[len(s1) - 1].startswith("2026-09-25 15:00:00,178,179,180,177,1178")

    def test_uniform_sessions_keeps_hk_lunch_as_one_session(self):
        """港股午休（<2h）不算换会话 → 整个交易日仍是一个会话"""
        raw = ["2026-09-25 09:30,1,100,1,1,5",
               "2026-09-25 11:30,1,101,1,1,5",
               "2026-09-25 13:00,1,102,1,1,5",
               "2026-09-25 14:00,1,103,1,1,5",
               "2026-09-25 16:00,1,104,1,1,5"]
        out = media_module._uniform_five_day_sessions(raw)
        assert len(out) == 5
        assert all(k.startswith("2026-09-25 ") for k in out)
        assert out[0].startswith("2026-09-25 09:30:00")
        assert out[-1].startswith("2026-09-25 15:00:00")

    def test_uniform_sessions_keeps_recent_five_only(self):
        """超过 5 个会话只保留最近 5 个（单根会话重打为 15:00）"""
        raw = [f"2026-09-{20 + d} 09:30,1,{100 + d},1,1,5" for d in range(6)]   # 6 个会话
        out = media_module._uniform_five_day_sessions(raw)
        assert len(out) == 5
        assert out[0].startswith("2026-09-21 15:00:00")   # 9/20 那个被裁掉
        assert out[-1].startswith("2026-09-25 15:00:00")

    def test_uniform_sessions_bad_format_returns_empty(self):
        """时间格式不认识 → 返回空，让上层自动落到下一级数据源"""
        assert media_module._uniform_five_day_sessions(["2026/09/25 09:30,1,2,3,4,5"]) == []

    def test_to_prev_weekday_drops_weekend_label(self):
        """跨零点会让周五的盘标成周六 → 退到周五，去掉周末假日期"""
        assert media_module._to_prev_weekday("2026-09-26") == "2026-09-25"   # 周六 → 周五
        assert media_module._to_prev_weekday("2026-09-27") == "2026-09-25"   # 周日 → 周五
        assert media_module._to_prev_weekday("2026-09-25") == "2026-09-25"   # 周五不动
        assert media_module._to_prev_weekday("2026-09-28") == "2026-09-28"   # 周一不动

    def test_uniform_sessions_session_day_falls_back_to_friday(self):
        """会话日落在周六（美股周五的北京时间盘）→ 会话日退到周五"""
        raw = ["2026-09-25 22:30,1,100,1,1,5",
               "2026-09-25 22:35,1,101,1,1,5",
               "2026-09-26 00:05,1,102,1,1,5"]      # 末根在周六凌晨
        out = media_module._uniform_five_day_sessions(raw)
        assert all(k.startswith("2026-09-25 ") for k in out)   # 不出现 9/26 周六
        assert out[0].startswith("2026-09-25 09:30:00")
        assert out[-1].startswith("2026-09-25 15:00:00")

    def test_em_kline_raw_prefers_curl_channel(self, monkeypatch):
        """东财 WAF 拦 Python 客户端指纹 → _em_kline_raw 优先走系统 curl 子进程通道"""
        import asyncio
        seen = {}

        def fake_curl(url: str) -> dict:
            seen["url"] = url
            return {"data": {"klines": ["2026-09-25 15:00,1,2,3,4,5"]}}

        class _Boom:
            def __init__(self, *a, **k):
                raise AssertionError("curl 可用时不应再走 httpx")

        monkeypatch.setattr(media_module, "_em_curl_fetch", fake_curl)
        monkeypatch.setattr(media_module.httpx, "AsyncClient", _Boom)
        klines = asyncio.run(media_module._em_kline_raw("100.NDX", lmt=400))
        assert klines == ["2026-09-25 15:00,1,2,3,4,5"]
        assert "klt=5" in seen["url"] and "lmt=400" in seen["url"]

    def test_route_returns_dense_uniform_curve_when_em_available(self, client, monkeypatch):
        """东财可达 → 美股返回多会话密集 5 分钟线（会话重对齐 + **保持真实交易日**）"""
        async def realtime(code: str) -> str:
            return 'var hq_str_gb_ixic="纳斯达克,120,0.01,2026-09-28,0,0,0,0";'

        async def em(secid, lmt=240):
            # 三个跨北京零点的会话（各 7 根，23:35→次日 00:05），收盘价与快照同量级以过 ±3% 校验
            lines, price = [], 100
            for day, _nxt in (("2026-09-22", "2026-09-23"), ("2026-09-23", "2026-09-24"),
                              ("2026-09-24", "2026-09-25")):
                ts = datetime.datetime.fromisoformat(f"{day} 23:35")
                for _ in range(7):
                    lines.append(f"{ts:%Y-%m-%d %H:%M},1,{price},1,1,9")
                    price += 1
                    ts += datetime.timedelta(minutes=5)
            return lines

        async def boom(code: str) -> list:
            raise RuntimeError("不应走到腾讯")

        monkeypatch.setattr(media_module, "_fetch_sina_realtime", realtime)
        monkeypatch.setattr(media_module, "_em_kline_raw", em)
        monkeypatch.setattr(media_module, "_fetch_tx_minute", boom)
        monkeypatch.setattr(media_module, "_fetch_tx_daily", boom)
        r = client.get("/api/kline", params={"secid": "gb_ixic"})
        assert r.status_code == 200
        klines = r.json()["data"]["klines"]
        assert len(klines) == 21
        # 会话日取美东交易日（跨零点按首根-12h 折算）：9/22、9/23 各一天，永不撞车
        assert klines[0] == "2026-09-22 09:30:00,1,100,1,1,9"
        assert klines[6] == "2026-09-22 15:00:00,1,106,1,1,9"
        assert klines[7] == "2026-09-23 09:30:00,1,107,1,1,9"
        assert klines[13] == "2026-09-23 15:00:00,1,113,1,1,9"
        # ★ 2026-09-30 修：最新会话**保持美东真实交易日 09-24**，
        #   不再改写成"今天"（旧行为会造出北京时间当天的假交易日，用户报的 bug 即此）
        assert klines[14] == "2026-09-24 09:30:00,1,114,1,1,9"
        assert klines[20] == "2026-09-24 15:00:00,1,120,1,1,9"
        # 兜底断言：任何一侧都不许出现未来交易日
        days = {k.split(" ")[0] for k in klines}
        today = datetime.date.today().isoformat()
        assert not [d for d in days if d > today], f"出现未来交易日: {sorted(days)}"


class TestKlineCache:
    """行情结果缓存：这是「打开页面行情 20~30s 不出数」的主要修法（见 media.py 注释块）"""

    def test_second_call_hits_cache(self, client, monkeypatch):
        calls = {"n": 0}

        async def fake(secid: str) -> list:
            calls["n"] += 1
            return ["2026-09-25 09:35:00,1,2,3,4,5"]

        monkeypatch.setattr(media_module, "_compute_kline", fake)
        first = client.get("/api/kline", params={"secid": "gb_ixic"}).json()
        second = client.get("/api/kline", params={"secid": "gb_ixic"}).json()
        assert first == second
        assert calls["n"] == 1                        # 第二次命中缓存，未再抓

    def test_stale_entry_returns_old_value_and_refreshes_in_background(self, client, monkeypatch):
        """过期时**先返回旧值**（前端不干等），刷新放到后台"""
        spawns = []

        async def fake(secid: str) -> list:
            return ["2026-09-25 15:00:00,1,9,9,9,9"]

        monkeypatch.setattr(media_module, "_compute_kline", fake)
        monkeypatch.setattr(media_module, "_spawn_kline_refresh", lambda s: spawns.append(s))

        client.get("/api/kline", params={"secid": "gb_ixic"})
        ts, klines = media_module._kline_cache["gb_ixic"]
        media_module._kline_cache["gb_ixic"] = (ts - 999, klines)   # 手动置为过期

        r = client.get("/api/kline", params={"secid": "gb_ixic"})
        assert r.status_code == 200
        assert r.json()["data"]["klines"] == klines      # 返回的是旧值，没有等待
        assert spawns == ["gb_ixic"]                     # 已安排后台刷新

    def test_first_call_failure_returns_500(self, client, monkeypatch):
        async def boom(secid: str) -> list:
            raise RuntimeError("全挂了")

        monkeypatch.setattr(media_module, "_compute_kline", boom)
        r = client.get("/api/kline", params={"secid": "gb_ixic"})
        assert r.status_code == 500
        assert "拿数据失败了" in r.json()["detail"]

    def test_warm_kline_cache_fills_cache(self, monkeypatch):
        """启动预热：把首页要用的指数先拉一遍"""
        import asyncio
        seen = []

        async def fake(secid: str) -> list:
            seen.append(secid)
            return ["2026-09-25 15:00:00,1,2,3,4,5"]

        monkeypatch.setattr(media_module, "_compute_kline", fake)
        asyncio.run(media_module.warm_kline_cache(("sh000001", "gb_ixic")))
        assert sorted(seen) == ["gb_ixic", "sh000001"]
        assert set(media_module._kline_cache) == {"sh000001", "gb_ixic"}

    def test_em_circuit_breaker_skips_after_failure(self, monkeypatch):
        """东财行情域名连不上 → 120s 内不再重试（本机不可达时省掉一半请求）"""
        import asyncio
        attempts = {"n": 0}

        class _Boom:
            def __init__(self, *a, **k): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False
            async def get(self, *a, **k):
                attempts["n"] += 1
                raise RuntimeError("Server disconnected")

        monkeypatch.setattr(media_module.httpx, "AsyncClient", _Boom)
        for _ in range(3):
            with pytest.raises(RuntimeError):
                asyncio.run(media_module._em_kline_raw("100.HSI"))
        # 第一次会轮询 2 个域名；之后两次被短路拦住，不再发请求
        assert attempts["n"] == len(media_module.EASTMONEY_KLINE_URLS)
