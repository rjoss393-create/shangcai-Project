"""数据访问服务：从 data/ 目录的图谱 JSON 提供数据（GraphService 协议实现）

- 文件名 → graph_id 映射与 controller/graph_ids.py 的编码一致；
- 各书节点 ID 会重复，三个方法均按 graph_id 过滤；
- 数据文件缺失时服务仍可启动，对应调用抛带说明的 ValueError。
"""
import asyncio
import json
import logging
import os
from typing import Sequence

from controller.schemas import GraphData, GraphEdge, GraphNode

logger = logging.getLogger(__name__)

# graph_id -> 数据文件名（与 controller/graph_ids.py 的 GRAPH_IDS 编码一致；
# service 层不 import controller，避免层间依赖，此处维护同一份文件名映射）
#
# ★ 2026-09-24：四本书的「课程星系」图谱改用**新版课程知识图谱**
#   （data/media/graphs/course_graph_*.json，前端负责人交付、与前端本地兜底同一份文件）：
#     旧版 layered/*_layered.json 只抽到教材的一部分章（投资学 11/28 章、公司金融仅第 20~33 章），
#     课程星系里缺马科维茨、指数模型、行为金融、APT、久期、期权、期货等整章；
#     新版是六层完整图谱（课程 → 章 → 知识点 → 名词解释 → 深层内容），章名与教材一一对应，
#     知识点小漫画也因此才能按章挂上（见 scripts/link_comics.py）。
#   旧文件仍留在 data/layered/ 未删（回退只需把下面几行指回去）。
#   intl_inv 没有新版课程图谱，继续用旧分层文件（该课程已下架，界面无选项卡）；
#   econ / v6 / v12 不受影响。
GRAPH_FILES: dict[str, str] = {
    "ma": "media/graphs/course_graph_mergers.json",
    "corp_fin": "media/graphs/course_graph_corporate_finance.json",
    "intl_inv": "layered/intl_inv_layered.json",
    "invest": "media/graphs/course_graph_investment.json",
    "econ": "layered/econ_layered.json",
    # v6 统一知识星系（前端 v6 引擎数据，由 scripts/import_v6_galaxy.py 转换而来）
    "v6": "layered/v6_layered.json",
    # v12 统一知识星系（前端 v12 引擎数据，六层钻取，由 scripts/import_v12_galaxy.py 转换而来）
    "v12": "layered/v12_layered.json",
    # ★ 2026-09-25 新增四门课程图谱（前端课程星系新增 Python / ESG×2 / 习近平经济思想专题）
    "py": "media/graphs/course_graph_python.json",
    "esg_t": "media/graphs/course_graph_esg_theory.json",
    "esg_p": "media/graphs/course_graph_esg_practice.json",
    "xi_eco": "media/graphs/course_graph_xi_economic_thought.json",
}


class DataService:
    """基于 data/*.json 文件的图谱数据服务（进程内内存加载）"""

    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        self._graphs: dict[str, GraphData] = {}
        for graph_id, filename in GRAPH_FILES.items():
            path = os.path.join(data_dir, filename)
            if not os.path.exists(path):
                logger.warning("[DataService] 数据文件缺失: %s", path)
                continue
            try:
                self._graphs[graph_id] = self._load_file(path, graph_id)
            except Exception:
                logger.exception("[DataService] 图谱文件解析失败: %s", path)

    # ---------- GraphService 协议 ----------

    async def get_full_graph(self, graph_id: str | None = None) -> GraphData:
        graph = self._require(graph_id)
        # 返回副本，避免调用方改动污染缓存（Agent 传图时尤其重要）。
        # ★ 深拷贝很贵（v12 三万三千节点实测 ~1.6s），而 uvicorn 默认单进程单事件循环，
        #   放在循环里同步跑会把**所有**并发请求（静态资源、行情、新闻）一起堵住
        #   （实测并发轻请求被拖到 1.5s 才返回）。这里丢到线程池执行，语义不变但不阻塞循环。
        return await asyncio.to_thread(graph.model_copy, deep=True)

    async def get_sub_graph(
        self, node_id: str, depth: int = 1, graph_id: str | None = None
    ) -> GraphData:
        graph = self._require(graph_id)
        nodes = {n.id: n for n in graph.nodes}
        if node_id not in nodes:
            return GraphData(graph_id=graph.graph_id, title=graph.title)
        seen = {node_id}
        frontier = {node_id}
        for _ in range(depth):
            neighbors = set()
            for e in graph.edges:
                if e.source in frontier and e.target not in seen:
                    neighbors.add(e.target)
                if e.target in frontier and e.source not in seen:
                    neighbors.add(e.source)
            seen |= neighbors
            frontier = neighbors
        sub_edges = [e for e in graph.edges if e.source in seen and e.target in seen]
        return GraphData(
            graph_id=graph.graph_id,
            title=graph.title,
            nodes=[nodes[nid] for nid in seen],
            edges=sub_edges,
        )

    async def search_keywords(
        self, keywords: Sequence[str], limit: int = 20, graph_id: str | None = None
    ) -> GraphData:
        graph = self._require(graph_id)
        matched_ids = set()
        for kw in keywords:
            if not kw:
                continue
            for node in graph.nodes:
                haystack = node.label + node.type + json.dumps(node.extra, ensure_ascii=False)
                if kw in haystack:
                    matched_ids.add(node.id)
        if not matched_ids:
            return GraphData(graph_id=graph.graph_id, title=graph.title)
        matched_edges = [
            e for e in graph.edges if e.source in matched_ids or e.target in matched_ids
        ]
        nodes = [n for n in graph.nodes if n.id in matched_ids][:limit]
        return GraphData(
            graph_id=graph.graph_id, title=graph.title, nodes=nodes, edges=matched_edges
        )

    async def get_layer(self, graph_id: str, layer: str) -> GraphData:
        """按分层取子集：该层节点 + 该层派生边（供书籍详情小图等轻量场景）"""
        graph = self._require(graph_id)
        nodes = [n for n in graph.nodes if n.layer == layer]
        node_ids = {n.id for n in nodes}
        edges = [
            e for e in graph.edges
            if e.layer == layer and e.source in node_ids and e.target in node_ids
        ]
        return GraphData(graph_id=graph.graph_id, title=graph.title, nodes=nodes, edges=edges)

    # ---------- 内部 ----------

    def _require(self, graph_id: str | None) -> GraphData:
        if graph_id is None:
            raise ValueError(
                "graph_id 必填（可选值: " + ", ".join(self._graphs) + "）"
            )
        graph = self._graphs.get(graph_id)
        if graph is None:
            known = ", ".join(self._graphs) or "（data/ 目录为空，数据层文件尚未就绪）"
            raise ValueError(f"未知 graph_id: {graph_id}（当前可用: {known}）")
        return graph

    @staticmethod
    def _load_file(path: str, graph_id: str) -> GraphData:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)

        # 节点必填 id / label；type/page/layer/media/extra 可缺省（《字段.md》+ 分层设计）
        # ★ 新版课程图谱（course_graph_*.json）用 level/parent_id 而非 layer/parents，
        #   这里把 layer 兜到 level（parent_id 本来就在 extra 里，前端按 extra.level/parent_id 消费）
        nodes = []
        for n in raw.get("nodes", []):
            nodes.append(
                GraphNode(
                    id=str(n["id"]),
                    label=n.get("label") or n.get("name") or str(n["id"]),
                    type=n.get("type") or n.get("category", ""),
                    page=n.get("page"),
                    layer=n.get("layer") or n.get("level") or "",
                    media=n.get("media"),
                    extra={k: v for k, v in n.items()
                           if k not in {"id", "label", "name", "type", "category",
                                        "page", "layer", "media"}},
                )
            )
        edges = [
            GraphEdge(
                source=str(e["source"]),
                target=str(e["target"]),
                relation=e["relation"],
                layer=e.get("layer", ""),
                extra={k: v for k, v in e.items()
                       if k not in {"source", "target", "relation", "layer"}},
            )
            for e in raw.get("edges", [])
        ]
        return GraphData(
            graph_id=graph_id,
            title=raw.get("title", ""),
            nodes=nodes,
            edges=edges,
        )
