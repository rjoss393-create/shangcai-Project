# -*- coding: utf-8 -*-
"""
生成 macro_finance v13 第 5-7 章分片：frag_ch5-7.json
数据源：galaxy_v13.json（已通过的标准件）+ micro_id_plan.fixed.json（权威编号方案）
本脚本只做「骨架 + 搬运」，语义增强（补边、补 detail）由 patch_ch5_7.py 完成。
"""
import json, os, re, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'output', 'v13_merge_20261020')

SRC = os.path.join(ROOT, 'galaxy_v13.json')
PLAN = os.path.join(OUT, 'micro_id_plan.fixed.json')

OFFSET = 20000           # micro 1561 -> 20561
SEG_START, SEG_END = 1561, 1980

DT_KEY = {'formula': 'formulas', 'case': 'cases', 'person': 'people',
          'history': 'history', 'debate': 'debates'}
DT_CODE = {'formula': 'f', 'case': 'c', 'person': 'p', 'history': 'h', 'debate': 'd'}
DT_CN = {'formula': '公式', 'case': '案例', 'person': '人物', 'history': '史实', 'debate': '争论'}


def load(p):
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def main():
    g = load(SRC)
    plan = load(PLAN)['micros']
    gns = {n['id']: n for n in g['nodes']}

    seq = [p for p in plan if 561 <= int(p['k_id'].split('-')[1]) <= 980]
    assert len(seq) == 420, len(seq)

    # ---------- 映射表 ----------
    micro_map = {}     # galaxy micro id -> 新 id
    expl_map = {}      # galaxy expl id  -> 新 id
    for k, p in enumerate(seq):
        gid = 'kp_micro_%d' % (SEG_START + k)
        micro_map[gid] = p['micro_id']
        expl_map['kp_l4_%d' % (SEG_START + k)] = 'kp_l4_' + p['micro_id'].split('_')[-1]

    # meso: galaxy meso id -> plan meso_id
    gmes_name = {}     # galaxy meso id -> 名
    for n in g['nodes']:
        if n['level'] == 'meso':
            gmes_name[n['id']] = n.get('name') or n.get('label')
    meso_map = {}
    for p_group in seq:
        pass
    # 用 plan 的 (macro, meso) -> meso_id 建表，再用 galaxy 的父节点名反查
    plan_meso = {}
    for p in seq:
        plan_meso[(p['macro'], p['meso'])] = p['meso_id']

    # galaxy micro -> 归入哪个 (macro, meso)：以 plan 为准，plan 已给出每点的 macro/meso
    micro_parent = {}   # 新 micro id -> 新 meso id
    for p in seq:
        micro_parent[p['micro_id']] = p['meso_id']

    # galaxy meso -> 新 meso id：取该 meso 下第一个点的 plan meso_id
    for p in seq:
        pass

    # 直接由 plan 构造 meso 清单（保持章内节序）
    meso_list = []      # [(macro_name, meso_name, meso_id)]
    seen = set()
    for p in seq:
        key = (p['macro'], p['meso'])
        if key not in seen:
            seen.add(key)
            meso_list.append((p['macro'], p['meso'], p['meso_id']))
    assert len(meso_list) == 21, len(meso_list)

    # macro：章名 -> kp_macro_20x
    MACRO_ID = {}
    for i, name in enumerate(['宏观审慎与金融稳定', '开放经济宏观金融', '财政政策与公共债务']):
        MACRO_ID[name] = 'kp_macro_%d' % (205 + i)
    # galaxy macro 名 -> 新 id
    gmac_name = {n['id']: (n.get('name') or n.get('label'))
                 for n in g['nodes'] if n['level'] == 'macro'}

    # meso 名 -> 新 id
    meso_id_by_name = {(m[0], m[1]): m[2] for m in meso_list}

    # ---------- cluster 段：接 frag_ch1-2 的 313 往后 ----------
    CLUSTER_START = 314
    cluster_of_meso = {}
    for i, (mac, me, mid) in enumerate(meso_list):
        cluster_of_meso[mid] = CLUSTER_START + i

    # ---------- 节点 ----------
    nodes = []
    # macrograph
    for mac in ['宏观审慎与金融稳定', '开放经济宏观金融', '财政政策与公共债务']:
        nodes.append({
            'id': MACRO_ID[mac], 'name': mac, 'label': mac,
            'level': 'macro', 'type': 'macro',
            'parent_id': 'kp_domain_001', 'parents': ['kp_domain_001'],
            'domain': '宏观金融',
        })
    # meso
    for mac, me, mid in meso_list:
        nodes.append({
            'id': mid, 'name': me, 'label': me,
            'level': 'meso', 'type': 'meso',
            'parent_id': MACRO_ID[mac], 'parents': [MACRO_ID[mac]],
            'domain': '宏观金融',
        })

    gdet = collections.defaultdict(list)
    for n in g['nodes']:
        if n['level'] == 'detail':
            gdet[n['parent_id']].append(n)

    # importance 重标定：标准件是「980 点独立成图」标定（7 档，0.55~1.0），
    # 分片按「与现网 11,249 点同图」标定，保序摊开到 0.13~0.89（对齐第 1-2 章分片 0.13~0.89 / 中位 0.32）。
    # 档内次序：有 detail 展开的点略靠前，其次按节内原始顺序。
    BAND = {0.55: (0.13, 0.22), 0.60: (0.23, 0.45), 0.70: (0.46, 0.55),
            0.80: (0.56, 0.68), 0.90: (0.69, 0.74), 0.95: (0.75, 0.80),
            1.00: (0.81, 0.89)}

    def build_importance():
        groups = collections.defaultdict(list)
        for k in range(420):
            gid = 'kp_micro_%d' % (SEG_START + k)
            v = float(gns[gid].get('importance') or 0.6)
            v = min(BAND, key=lambda x: abs(x - v))
            has_det = 1 if gdet.get(gid) else 0
            groups[v].append((k, has_det))
        out = {}
        for v, lst in groups.items():
            lo, hi = BAND[v]
            lst.sort(key=lambda x: (-x[1], x[0]))
            n = len(lst)
            for i, (k, _) in enumerate(lst):
                out[k] = round(lo + (hi - lo) * (i / (n - 1.0) if n > 1 else 0.5), 2)
        return out

    # core 压到每章 4 个（共 12 个，2.9%，对齐第 1-2 章分片的 8/280）
    by_core = collections.defaultdict(list)
    for k in range(420):
        m = seq[k]
        by_core[m['macro']].append((gns['kp_micro_%d' % (SEG_START + k)].get('importance') or 0.6, k))
    core_keep = set()
    for mac, lst in by_core.items():
        lst.sort(key=lambda x: (-x[0], x[1]))
        core_keep.update(k for _, k in lst[:4])

    detail_nodes = []
    micro_nodes = []
    expl_nodes = []
    IMP = build_importance()
    for k, p in enumerate(seq):
        gid = 'kp_micro_%d' % (SEG_START + k)
        src = gns[gid]
        nid = p['micro_id']
        cid = cluster_of_meso[p['meso_id']]
        name = p['name']

        # detail（含重编号）
        subs = {'formulas': [], 'cases': [], 'people': [], 'history': [], 'debates': []}
        for j, d in enumerate(gdet.get(gid, []), 1):
            dt = d['detail_type']
            dn = d.get('name') or d.get('label')
            # 标准件的 detail 名常与所属 micro 同名，分片内加类型标注以区分
            if dn == name:
                dn = '%s（%s）' % (dn, DT_CN[dt])
            subs[DT_KEY[dt]].append(dn)
            detail_nodes.append({
                'id': 'kp_l5_%s_%s%d' % (nid.split('_')[-1], DT_CODE[dt], j),
                'name': dn, 'label': dn,
                'level': 'detail', 'type': 'detail',
                'parent_id': nid, 'parents': [nid],
                'detail_type': dt,
                'content': d['content'],
                'source_origin': d.get('source_origin') or 'original',
            })

        micro_nodes.append({
            'id': nid, 'name': name, 'label': name,
            'level': 'micro', 'type': 'micro',
            'parent_id': p['meso_id'], 'parents': [p['meso_id']],
            'domain': '宏观金融', 'domains': ['宏观金融'],
            'disciplines': src.get('disciplines') or [],
            'tags': src.get('tags') or {},
            'cluster_id': cid, 'cluster_ids': [cid],
            'cluster_name': p['meso'],
            'difficulty': min(4, int(src.get('difficulty') or 3)),
            'importance': IMP[k],
            'source_origin': 'original',
            'core': bool(k in core_keep),
            'sub_nodes': subs,
        })

        ge = gns.get('kp_l4_%d' % (SEG_START + k))
        content = ge['content'] if ge else ''
        expl_nodes.append({
            'id': expl_map['kp_l4_%d' % (SEG_START + k)],
            'name': name + '的解释', 'label': name + '的解释',
            'level': 'explanation', 'type': 'explanation',
            'parent_id': nid, 'parents': [nid],
            'role': 'explanation',
            'content': content,
        })

    nodes += meso_nodes if False else []
    nodes = nodes[:24] + micro_nodes + expl_nodes + detail_nodes

    # ---------- 包含边 ----------
    hier = []
    # macro -> meso
    for mac, me, mid in meso_list:
        hier.append({'source': MACRO_ID[mac], 'target': mid, 'relation': '包含', 'layer': 'hier'})
    # meso -> micro
    for n in micro_nodes:
        hier.append({'source': n['parent_id'], 'target': n['id'], 'relation': '包含', 'layer': 'hier'})
    # micro -> explanation
    for n in expl_nodes:
        hier.append({'source': n['parent_id'], 'target': n['id'], 'relation': '包含', 'layer': 'hier'})
    # micro -> detail
    for n in detail_nodes:
        hier.append({'source': n['parent_id'], 'target': n['id'], 'relation': '包含', 'layer': 'hier'})

    # ---------- 横向边（搬运标准件片内边）----------
    seg_set = set(micro_map.keys())
    lat = []
    for e in g['edges']:
        if e.get('relation') == '包含':
            continue
        s, t = e['source'], e['target']
        if s in seg_set and t in seg_set:
            lat.append({
                'source': micro_map[s], 'target': micro_map[t],
                'relation': e['relation'], 'layer': 'micro',
                'confidence': e.get('confidence', 1.0),
                'source_origin': 'original',
            })

    edges = hier + lat

    doc = {
        'graph_id': 'v13_macro_finance',
        'title': '统一知识星系（v13 宏观金融）第 5-7 章片段',
        'schema': 'layered-knowledge-graph',
        'version': '1.0',
        'source': ['宏观金融知识点.docx'],
        'source_metadata': {
            'chapters': ['第五章 宏观审慎与金融稳定', '第六章 开放经济宏观金融', '第七章 财政政策与公共债务'],
            'domains': 0, 'macros': 3, 'mesos': 21,
            'micros': len(micro_nodes), 'explanations': len(expl_nodes), 'details': len(detail_nodes),
            'nodes_total': len(nodes), 'edges_total': len(edges),
            'edges_horizontal': len(lat),
            'horizontal_per_point': round(len(lat) / len(micro_nodes), 2),
            'note': 'domain 节点 kp_domain_001 由主控统一创建，本片段不重复建',
        },
        'nodes': nodes,
        'edges': edges,
    }

    p = os.path.join(OUT, 'frag_ch5-7.skeleton.json')
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)

    print('nodes', len(nodes), collections.Counter(n['level'] for n in nodes))
    print('edges', len(edges), 'hier', len(hier), 'lat', len(lat))
    print('detail coverage %.1f%%' % (len(detail_nodes) / len(micro_nodes) * 100))
    print('importance sample', [n['importance'] for n in micro_nodes[:8]])
    print('core', sum(1 for n in micro_nodes if n['core']))
    print('written', p)


if __name__ == '__main__':
    main()
