# -*- coding: utf-8 -*-
"""把语义边与补写 detail 合并进 frag_ch5-7 骨架，输出正式分片。"""
import json, os, re, collections, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from edges_ch5 import E as E5
from edges_ch6 import E as E6
from edges_ch7 import E as E7
from edges_cross import E as EC
from edges_cross2 import E as EC2
from details_ch5_7 import D as DT

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'output', 'v13_merge_20261020')
SKEL = os.path.join(OUT, 'frag_ch5-7.skeleton.json')

DT_KEY = {'formula': 'formulas', 'case': 'cases', 'person': 'people',
          'history': 'history', 'debate': 'debates'}
DT_CODE = {'formula': 'f', 'case': 'c', 'person': 'p', 'history': 'h', 'debate': 'd'}
VALID_REL = {'前置', '应用', '影响', '映射', '度量'}


def main():
    doc = json.load(open(SKEL, encoding='utf-8'))
    nodes = doc['nodes']
    byid = {n['id']: n for n in nodes}
    micro_ids = {n['id'] for n in nodes if n['level'] == 'micro'}

    # ---------- 1. 校验新边 ----------
    raw = E5 + E6 + E7 + EC + EC2
    prob = []
    new_edges = []
    seen = set()
    for s, t, rel, note in raw:
        sid, tid = 'kp_micro_%d' % s, 'kp_micro_%d' % t
        if sid not in micro_ids or tid not in micro_ids:
            prob.append(('missing', s, t))
            continue
        if sid == tid:
            prob.append(('self', s, t))
            continue
        if rel not in VALID_REL:
            prob.append(('relation', s, t, rel))
            continue
        key = (sid, tid)
        if key in seen:
            prob.append(('dup', s, t))
            continue
        seen.add(key)
        new_edges.append({
            'source': sid, 'target': tid, 'relation': rel, 'layer': 'micro',
            'relation_note': note, 'confidence': 1.0, 'source_origin': 'generated',
        })

    print('新边 raw %d  有效 %d  问题 %d' % (len(raw), len(new_edges), len(prob)))
    for p in prob[:20]:
        print('  ', p)

    # ---------- 2. 去重合并（新边优先）----------
    old_lat = [e for e in doc['edges'] if e['relation'] != '包含']
    new_keys = {(e['source'], e['target']) for e in new_edges}
    kept_old = []
    dropped = 0
    for e in old_lat:
        if (e['source'], e['target']) in new_keys:
            dropped += 1
            continue
        # 反向也算同一条语义关系（映射/度量无向），记录但不合并
        kept_old.append(e)
    print('原横向 %d，被新边覆盖 %d，保留 %d' % (len(old_lat), dropped, len(kept_old)))

    # ---------- 3. 合并 detail ----------
    dt_nodes = [n for n in nodes if n['level'] == 'detail']
    cnt = collections.Counter()
    for n in dt_nodes:
        cnt[(n['parent_id'], n['detail_type'])] += 1
    added = 0
    for mid_num, dtype, name, content in DT:
        mid = 'kp_micro_%d' % mid_num
        if mid not in micro_ids:
            print('  !! detail 目标不存在', mid)
            continue
        k = cnt[(mid, dtype)] + 1
        cnt[(mid, dtype)] = k
        nid = 'kp_l5_%d_%s%d' % (mid_num, DT_CODE[dtype], k)
        dt_nodes.append({
            'id': nid, 'name': name, 'label': name,
            'level': 'detail', 'type': 'detail',
            'parent_id': mid, 'parents': [mid],
            'detail_type': dtype, 'content': content,
            'source_origin': 'generated',
        })
        byid[mid]['sub_nodes'][DT_KEY[dtype]].append(name)
        added += 1
    print('detail 原 %d + 新增 %d = %d' % (len(dt_nodes) - added, added, len(dt_nodes)))

    # ---------- 4. 重组节点与边 ----------
    order = {'macro': 0, 'meso': 1, 'micro': 2, 'explanation': 3, 'detail': 4}
    nodes = [n for lv in ['macro', 'meso', 'micro', 'explanation']
             for n in doc['nodes'] if n['level'] == lv] + dt_nodes

    hier = [e for e in doc['edges'] if e['relation'] == '包含']
    # detail 新增后补包含边
    have = {(e['source'], e['target']) for e in hier}
    for n in dt_nodes:
        if (n['parent_id'], n['id']) not in have:
            hier.append({'source': n['parent_id'], 'target': n['id'],
                         'relation': '包含', 'layer': 'hier'})
            have.add((n['parent_id'], n['id']))

    lat = new_edges + kept_old
    edges = hier + lat

    # ---------- 5. 元数据 ----------
    n_micro = sum(1 for n in nodes if n['level'] == 'micro')
    meta = doc['source_metadata']
    meta.update({
        'details': len(dt_nodes), 'nodes_total': len(nodes), 'edges_total': len(edges),
        'edges_horizontal': len(lat), 'horizontal_per_point': round(len(lat) / n_micro, 2),
        'detail_coverage': round(len(dt_nodes) / n_micro * 100, 1),
        'note': 'domain 节点 kp_domain_001 由主控统一创建，本片段不重复建',
    })
    doc['nodes'] = nodes
    doc['edges'] = edges

    p = os.path.join(OUT, 'frag_ch5-7.json')
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)

    print('\n== 结果 ==')
    print('nodes', len(nodes), collections.Counter(n['level'] for n in nodes))
    print('edges', len(edges), 'hier', len(hier), 'lat', len(lat),
          collections.Counter(e['relation'] for e in lat))
    print('横向每点 %.2f  detail 覆盖 %.1f%%' % (len(lat) / n_micro, len(dt_nodes) / n_micro * 100))
    print('written', p)


if __name__ == '__main__':
    main()
