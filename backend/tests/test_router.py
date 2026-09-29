"""router 测试：HTTP 接口层（TestClient 走完整 ASGI 链路）"""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from controller.router import create_router
from fakes import FakeGraphService, FakeQaAgent


def make_client():
    app = FastAPI()
    app.include_router(create_router(
        FakeGraphService(), FakeQaAgent(),
    ))
    return TestClient(app)


class TestRouter:
    def test_load(self):
        client = make_client()
        r = client.post("/api/graph/load", json={"graph_id": "gsjr"})
        assert r.status_code == 200
        body = r.json()
        assert body["code"] == 0
        assert body["session_id"]
        assert {n["id"] for n in body["data"]["nodes"]} == {"n1", "n2", "n3"}
        assert [a["type"] for a in body["actions"]] == ["fade_in", "zoom"]
        assert body["answer"] is None

    def test_load_without_graph_id_ok(self):
        client = make_client()
        r = client.post("/api/graph/load", json={})
        assert r.status_code == 200
        assert r.json()["code"] == 0

    def test_click(self):
        client = make_client()
        r = client.post("/api/graph/click", json={"node_id": "n1"})
        assert r.status_code == 200
        body = r.json()
        assert body["code"] == 0
        assert body["actions"][0]["type"] == "focus"
        assert body["actions"][0]["targets"] == ["n1"]

    def test_query_keyword_fast_channel(self):
        client = make_client()
        r = client.post("/api/graph/query", json={"text": "杠杆收购"})
        body = r.json()
        assert body["code"] == 0
        assert [a["type"] for a in body["actions"]] == ["highlight", "zoom"]

    def test_book_graph_map_covers_all_books(self):
        """32 本书（前端 BOOKS 数组）每本都要有图谱，且用的图谱都有章层配置。
        映射是展示性随机分配，不要求与书籍内容对应。"""
        from controller.router import BOOK_GRAPH_MAP, CHAPTER_LAYER

        assert set(BOOK_GRAPH_MAP) == set(range(1, 33)), "1~32 号书必须都有图谱"
        assert set(BOOK_GRAPH_MAP.values()) <= set(CHAPTER_LAYER), \
            "映射到的 graph_id 必须在 CHAPTER_LAYER 里有章层配置"
        # 相邻两本不重复用同一张图（循环分配的直接结果）
        ids = [BOOK_GRAPH_MAP[i] for i in range(1, 33)]
        assert all(a != b for a, b in zip(ids, ids[1:]))

    def test_book_graph_returns_chapter_layer(self):
        """书详情小图只画「章」层。章所在的层随图谱格式而变（见 router.CHAPTER_LAYER）：
        invest/corp_fin/ma 是新版课程知识图谱（章在 meso），
        intl_inv/econ/v6/v12 是旧分层图谱（章在 macro）。"""
        from controller.router import BOOK_GRAPH_MAP, CHAPTER_LAYER, create_router as _create
        from fakes import FakeGraphService, FakeQaAgent

        assert CHAPTER_LAYER["invest"] == "meso"
        assert CHAPTER_LAYER["corp_fin"] == "meso"
        assert CHAPTER_LAYER["ma"] == "meso"
        assert CHAPTER_LAYER["intl_inv"] == "macro"
        assert CHAPTER_LAYER["econ"] == "macro"
        assert CHAPTER_LAYER["v6"] == "macro"
        assert CHAPTER_LAYER["v12"] == "macro"

        # 各取一本书，覆盖两种章层
        book_meso = next(i for i in range(1, 33) if CHAPTER_LAYER[BOOK_GRAPH_MAP[i]] == "meso")
        book_macro = next(i for i in range(1, 33) if CHAPTER_LAYER[BOOK_GRAPH_MAP[i]] == "macro")

        svc = FakeGraphService()
        svc.nodes["n1"].layer = "meso"
        svc.nodes["n3"].layer = "meso"           # 章在 meso 的那本 → 取 meso 层
        svc.edges[0].layer = "meso"              # n1-n2 相关边两端不都在该层 → 被过滤
        app = FastAPI()
        app.include_router(_create(svc, FakeQaAgent()))
        client = TestClient(app)
        r = client.get(f"/api/graph/book/{book_meso}")
        body = r.json()
        assert body["code"] == 0
        assert {n["id"] for n in body["data"]["nodes"]} == {"n1", "n3"}
        assert [e["relation"] for e in body["data"]["edges"]] == []

        svc.nodes["n1"].layer = "macro"
        svc.nodes["n3"].layer = "macro"          # 章在 macro 的那本 → 取 macro 层
        r3 = client.get(f"/api/graph/book/{book_macro}")
        assert {n["id"] for n in r3.json()["data"]["nodes"]} == {"n1", "n3"}

    def test_book_graph_unknown_book_returns_empty(self):
        client = make_client()
        r = client.get("/api/graph/book/999")
        body = r.json()
        assert body["code"] == 0
        assert body["data"]["nodes"] == []

    def test_query_nl_with_session_flow(self):
        client = make_client()
        sid = client.post("/api/graph/load",
                          json={"graph_id": "gsjr"}).json()["session_id"]
        r = client.post("/api/graph/query",
                        json={"text": "解释一下并购协同效应",
                              "session_id": sid, "graph_id": "gsjr"})
        body = r.json()
        assert body["session_id"] == sid
        assert body["degraded"] is False
        assert body["answer"] is not None
        assert body["answer"]["prediction_html"]
        assert [n["id"] for n in body["answer"]["related_nodes"]] == ["n1"]
        assert [a["type"] for a in body["actions"]] == ["focus", "highlight", "zoom"]

    def test_query_nl_without_graph_id_degraded(self):
        client = make_client()
        r = client.post("/api/graph/query",
                        json={"text": "解释一下并购协同效应"})
        body = r.json()
        assert body["code"] == 0
        assert body["degraded"] is True
        assert body["answer"] is None

    def test_invalid_request_422(self):
        client = make_client()
        assert client.post("/api/graph/query", json={"text": ""}).status_code == 422
        assert client.post("/api/graph/click", json={}).status_code == 422

    def test_session_info(self):
        client = make_client()
        sid = client.post("/api/graph/load", json={}).json()["session_id"]
        info = client.get(f"/api/graph/session/{sid}").json()
        assert info["exists"] is True
        assert info["visible_node_ids"] == ["n1", "n2", "n3"]
        assert info["focused_node_id"] is None

    def test_session_missing(self):
        client = make_client()
        info = client.get("/api/graph/session/nope").json()
        assert info["exists"] is False
