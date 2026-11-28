#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""知识星系图谱 JSON 校验器（六层钻取格式）

用途：外部团队交付图谱 JSON 前自检，或收到文件后验收。
规则来源：前端 js/knowledge-galaxy.js（buildIndex / drawNodeList / showDetail）
          + 后端 service/data_service.py（_load_file）
          凡是「写了但会被静默忽略」的字段，一律降级为 WARN 并说明后果。

用法：
    python scripts/validate_galaxy_json.py 文档/协议/样例/galaxy_template_min.json
    python scripts/validate_galaxy_json.py data/layered/v12_layered.json
    python scripts/validate_galaxy_json.py xxx.json --quiet     # 只打结论

退出码：0 = 通过（可有 WARN）；1 = 有 ERROR；2 = 文件读不了/不是合法 JSON
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys

# ---------------------------------------------------------------- 常量

LEVELS = ("domain", "macro", "meso", "micro", "explanation", "detail")
LEVEL_CN = {
    "domain": "领域", "macro": "学科", "meso": "主题",
    "micro": "知识点", "explanation": "名词解释", "detail": "深层内容",
}
# 父层级约束：explanation 与 detail 都直接挂在 micro 下（★ 不是 explanation → detail）
PARENT_LEVEL = {
    "macro": "domain",
    "meso": "macro",
    "micro": "meso",
    "explanation": "micro",
    "detail": "micro",
}
LEVEL_RANK = {lv: i for i, lv in enumerate(LEVELS)}
RELATIONS = ("包含", "前置", "应用", "影响", "度量", "映射")
KNOW_RELATIONS = ("前置", "应用", "影响", "度量", "映射")
DETAIL_TYPES = ("formula", "case", "person", "history", "debate")

# 前端三张登记表里硬编码的领域名（js/knowledge-galaxy.js L119-129）
# 用了别的名字：颜色回落成 dom1、扇区英文副标为空；「本体」视图下该域可能不显示
FRONTEND_DOMAINS = (
    "宏观金融", "微观金融", "交叉学科（学科本体）",
    "财经扩展", "跨学科知识（投资应用）",
)


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warns: list[str] = []

    def err(self, code: str, msg: str) -> None:
        self.errors.append(f"[E{code}] {msg}")

    def warn(self, code: str, msg: str) -> None:
        self.warns.append(f"[W{code}] {msg}")


def _as_list(v):
    return v if isinstance(v, list) else []


def validate(raw: dict, path: str, quiet: bool = False) -> int:
    rep = Report()

    # ---------------- 顶层
    nodes = raw.get("nodes")
    edges = raw.get("edges")
    if not isinstance(nodes, list) or not nodes:
        rep.err("01", "顶层必须有非空 nodes 数组")
        nodes = []
    if not isinstance(edges, list):
        rep.err("02", "顶层必须有 edges 数组（可以为空数组）")
        edges = []
    if not raw.get("graph_id"):
        rep.warn("01", "缺 graph_id：接入后端时要在 GRAPH_IDS/GRAPH_FILES 里登记的键，建议补上")

    by_id: dict[str, dict] = {}
    by_level: dict[str, list[dict]] = collections.defaultdict(list)

    # ---------------- 节点
    for i, n in enumerate(nodes):
        if not isinstance(n, dict):
            rep.err("03", f"nodes[{i}] 不是对象")
            continue
        nid = n.get("id")
        if not nid or not isinstance(nid, str):
            rep.err("03", f"nodes[{i}] 缺 id（必填，字符串，全局唯一）")
            continue
        if nid in by_id:
            rep.err("04", f"id 重复：{nid}")
            continue
        by_id[nid] = n

        lv = n.get("level")
        if lv not in LEVELS:
            rep.err("05", f"{nid}: level={lv!r} 非法，必须是 {list(LEVELS)} 之一")
            continue
        by_level[lv].append(n)

        if not n.get("label"):
            rep.err("06", f"{nid}: 缺 label（节点显示名，必填）")
        if n.get("type") and n["type"] != lv:
            rep.warn("02", f"{nid}: type={n['type']!r} 与 level={lv!r} 不一致（前端只看 level）")

        d = n.get("difficulty")
        if d is not None and (not isinstance(d, int) or not 1 <= d <= 5):
            rep.err("07", f"{nid}: difficulty={d!r} 必须是 1~5 的整数（前端按点数画圆点）")
        imp = n.get("importance")
        if imp is not None:
            if not isinstance(imp, (int, float)) or not 0 <= imp <= 1:
                rep.err("08", f"{nid}: importance={imp!r} 必须在 0~1（前端用它算气泡半径）")

    # ---------------- 父子链
    for nid, n in by_id.items():
        lv = n.get("level")
        pid = n.get("parent_id")
        if lv == "domain":
            if pid:
                rep.err("09", f"{nid}: 领域(domain)节点不能有 parent_id，实际 {pid!r}")
            continue
        if not pid:
            # 兼容老包：parents[0] 可兜底，但规范化后必须给 parent_id
            parents = _as_list(n.get("parents"))
            rep.err(
                "10",
                f"{nid}: 缺 parent_id（层级树只认这个字段）"
                + (f"；检测到 parents={parents}，可在导入脚本里补" if parents else ""),
            )
            continue
        parent = by_id.get(pid)
        if parent is None:
            rep.err("11", f"{nid}: parent_id={pid!r} 指向不存在的节点")
            continue
        want = PARENT_LEVEL.get(lv)
        if want and parent.get("level") != want:
            rep.err(
                "12",
                f"{nid}({LEVEL_CN.get(lv, lv)}) 的父节点是 {parent.get('level')}，"
                f"应为 {want}({LEVEL_CN.get(want, want)})",
            )

    # ---------------- 边的结构
    seen_edge = set()
    secondary_contain: list[tuple[str, str]] = []
    rel_cnt = collections.Counter()
    non_micro_know = []
    for j, e in enumerate(edges):
        if not isinstance(e, dict):
            rep.err("13", f"edges[{j}] 不是对象")
            continue
        s, t, r = e.get("source"), e.get("target"), e.get("relation")
        if not s or not t:
            rep.err("13", f"edges[{j}] 缺 source/target")
            continue
        if not r:
            rep.err("13", f"edges[{j}] ({s}→{t}) 缺 relation")
            continue
        if r not in RELATIONS:
            rep.err("14", f"edges[{j}] relation={r!r} 非法，必须是 {list(RELATIONS)} 之一")
            continue
        rel_cnt[r] += 1

        sn, tn = by_id.get(s), by_id.get(t)
        if sn is None:
            rep.err("15", f"edges[{j}] source={s!r} 不在 nodes 里")
            continue
        if tn is None:
            rep.err("15", f"edges[{j}] target={t!r} 不在 nodes 里")
            continue

        key = (s, t, r)
        if key in seen_edge:
            rep.warn("03", f"重复边：{s} --{r}--> {t}")
        seen_edge.add(key)

        if r == "包含":
            # 包含边只要求「层级由高到低」。
            # ★ 与 parent_id 不一致是允许的：本项目真实数据里有 3,888 条 meso→micro 的
            #   包含边指向「非主归属」的主题（一个知识点可被多个主题包含，parent_id 只记主归属）。
            #   前端不渲染包含边，主归属始终由 parent_id 决定。
            if LEVEL_RANK.get(tn.get("level"), 9) <= LEVEL_RANK.get(sn.get("level"), -1):
                rep.err(
                    "16",
                    f"包含边方向不对：{s}({sn.get('level')}) → {t}({tn.get('level')})；"
                    f"包含边必须「层级高 → 层级低」",
                )
            elif tn.get("parent_id") != s:
                secondary_contain.append((s, t))
        else:
            # 知识边只有在两端都是知识点时才画得出来
            if sn.get("level") != "micro" or tn.get("level") != "micro":
                non_micro_know.append((s, t, r))

    if non_micro_know:
        sample = "；".join(f"{s}--{r}-->{t}" for s, t, r in non_micro_know[:3])
        rep.warn(
            "04",
            f"有 {len(non_micro_know)} 条知识边两端不是知识点，前端不会渲染（会静默丢弃）：{sample}"
            + (" ..." if len(non_micro_know) > 3 else ""),
        )

    if secondary_contain:
        rep.warn(
            "14",
            f"有 {len(secondary_contain)} 条包含边指向「非主归属」子节点"
            f"（如 {secondary_contain[0][0]}→{secondary_contain[0][1]}）：这是允许的多归属写法，"
            f"但前端只按 parent_id 挂在主归属下；若不是刻意为之，请检查 parent_id 是否写错",
        )

    # ---------------- detail_type / explanation 唯一性
    for n in by_level["detail"]:
        dt = n.get("detail_type")
        if dt not in DETAIL_TYPES:
            rep.err(
                "17",
                f"{n['id']}: detail_type={dt!r} 非法，必须是 {list(DETAIL_TYPES)} 之一"
                f"（前端按它决定颜色与中文标签）",
            )
    exp_by_micro = collections.Counter(
        n.get("parent_id") for n in by_level["explanation"] if n.get("parent_id")
    )
    dup = [k for k, v in exp_by_micro.items() if v > 1]
    if dup:
        rep.err("18", f"同一个知识点下有多条名词解释（应为 1:1）：{dup[:5]}")

    # ---------------- 内容与覆盖
    for n in by_level["explanation"]:
        if not (n.get("content") or "").strip():
            rep.warn("05", f"{n['id']}: content 为空，详情面板会显示「暂无释义内容」")
    for n in by_level["detail"]:
        if not (n.get("content") or "").strip():
            rep.warn("05", f"{n['id']}: content 为空")
    no_exp = [m["id"] for m in by_level["micro"] if m["id"] not in exp_by_micro]
    if no_exp:
        rep.warn("06", f"{len(no_exp)}/{len(by_level['micro'])} 个知识点没有名词解释（第 5 层会空）")

    # ---------------- 树的完整性（空节点 = 点进去看不到东西）
    kids = collections.defaultdict(list)
    for nid, n in by_id.items():
        if n.get("parent_id"):
            kids[n["parent_id"]].append(n)

    for n in by_level["macro"]:
        if not any(k.get("level") == "meso" for k in kids[n["id"]]):
            rep.warn("07", f"{n['id']}（学科「{n.get('label')}」）下没有主题，学科星域会是空的")
    for n in by_level["meso"]:
        if not any(k.get("level") == "micro" for k in kids[n["id"]]):
            rep.warn("08", f"{n['id']}（主题「{n.get('label')}」）下没有知识点，主题星团会是空的")

    if not by_level["domain"]:
        rep.err("19", "没有任何领域(domain)节点，总览层无法渲染")
    if not by_level["micro"]:
        rep.err("19", "没有任何知识点(micro)节点，整张图没有内容")

    # ---------------- 领域名硬约束
    unknown = [d.get("label") for d in by_level["domain"] if d.get("label") not in FRONTEND_DOMAINS]
    if unknown:
        rep.warn(
            "09",
            f"领域名 {unknown} 不在前端登记表里：颜色会回落成同一个蓝、扇区英文副标为空；"
            f"若要新增，需同步改 js/knowledge-galaxy.js 的 DOMAINS_CORE / DOM_VAR / DOM_EN",
        )

    # ---------------- 同一父下重名
    for pid, arr in kids.items():
        c = collections.Counter((a.get("label") or "").strip() for a in arr)
        for label, cnt in c.items():
            if cnt > 1 and label:
                rep.warn("10", f"父节点 {pid} 下有 {cnt} 个同名子节点「{label}」，界面上会分不清")

    # ---------------- cluster 字段成对
    for n in by_level["micro"]:
        has_name, has_id = bool(n.get("cluster_name")), n.get("cluster_id") is not None
        if has_name != has_id:
            rep.warn(
                "11",
                f"{n['id']}: cluster_name / cluster_id 只给了一个（建议成对给；前端只显示 name）",
            )

    # ---------------- name 字段（离线/local 模式的硬需求）
    no_name = [n["id"] for n in by_id.values() if not n.get("name")]
    if no_name:
        rep.warn(
            "15",
            f"{len(no_name)}/{len(by_id)} 个节点只有 label、没有 name："
            f"走后端 API 没问题，但离线单页(local 模式)会让名字全部变空"
            f"（引擎在 local 分支只把 name 补成 label，不反向补）。建议两个字段等值都给",
        )

    if not any(r in KNOW_RELATIONS for r in rel_cnt):
        rep.warn("12", "全图没有任何横向关系边（前置/应用/影响/度量/映射），星系里不会出现连线")

    # ---------------- metadata 自洽（给了才查）
    sm = raw.get("source_metadata") or raw.get("metadata") or {}
    if isinstance(sm, dict):
        for k, real in (("total_nodes", len(nodes)), ("total_edges", len(edges))):
            if isinstance(sm.get(k), int) and sm[k] != real:
                rep.warn("13", f"source_metadata.{k}={sm[k]} 与实际 {real} 不一致")
        ld = sm.get("level_distribution")
        if isinstance(ld, dict):
            diff = {lv: (ld.get(lv), len(by_level[lv])) for lv in LEVELS
                    if lv in ld and ld.get(lv) != len(by_level[lv])}
            if diff:
                rep.warn("13", f"level_distribution 与实际不符（写/实际）：{diff}")

    # ---------------- 输出
    if not quiet:
        print(f"文件：{path}")
        print(f"体积：{os.path.getsize(path):,} 字节")
        print(f"节点：{len(by_id):,}   边：{len(edges):,}")
        print("  分层：" + "  ".join(
            f"{LEVEL_CN[lv]}={len(by_level[lv])}" for lv in LEVELS))
        if by_level["macro"]:
            per = collections.Counter()
            for m in by_level["macro"]:
                dom = by_id.get(m.get("parent_id") or "", {}).get("label") or "?"
                per[dom] += 1
            print("  学科/领域：" + "  ".join(f"{k}={v}" for k, v in per.most_common()))
        if rel_cnt:
            print("  关系：" + "  ".join(f"{k}={v}" for k, v in rel_cnt.most_common()))
        print()

    for line in rep.errors:
        print(line)
    for line in rep.warns:
        print(line)
    if rep.errors or rep.warns:
        print()

    title = "PASS" if not rep.errors else "FAIL"
    tail = f"（ERROR {len(rep.errors)} / WARN {len(rep.warns)}）"
    if rep.errors:
        print(f"结论：{title} {tail} —— 有阻断问题，修完再交付")
    elif rep.warns:
        print(f"结论：{title} {tail} —— 可以加载，但上面这些会静默丢失或显示不全")
    else:
        print(f"结论：{title} {tail} —— 格式完全合规")
    return 1 if rep.errors else 0


def main() -> int:
    ap = argparse.ArgumentParser(description="校验知识星系图谱 JSON 格式")
    ap.add_argument("path", help="要校验的 json 文件")
    ap.add_argument("--quiet", action="store_true", help="只输出问题与结论")
    args = ap.parse_args()

    try:
        with open(args.path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except FileNotFoundError:
        print(f"文件不存在：{args.path}")
        return 2
    except json.JSONDecodeError as e:
        print(f"不是合法 JSON：{e}")
        return 2

    if not isinstance(raw, dict):
        print("顶层必须是对象 { ... }")
        return 2
    return validate(raw, args.path, args.quiet)


if __name__ == "__main__":
    sys.exit(main())
