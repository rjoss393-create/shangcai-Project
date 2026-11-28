# -*- coding: utf-8 -*-
"""修复第三人 frag_ch3-4.json：
1. method 9 条 → formula/case，id 后缀 _M* → _F*/_C*
2. sub_nodes list → 标准 dict（按 detail_type 分组 detail 名）
3. micro：顶层 keywords → tags.keywords；删 content
4. detail：删 7 个多余字段，补 parents/source_origin
5. 顶层补 source/source_metadata
输出: output/v13_merge_20261020/frag_ch3-4.fixed.json
"""
import json, collections, io, sys, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

BASE = r'E:/上财项目'
SRC = BASE + '/frag_ch3-4.json'
DST = BASE + '/output/v13_merge_20261020/frag_ch3-4.fixed.json'

f = json.load(open(SRC, encoding='utf-8'))

# ---------- 1. method 归类 ----------
METHOD_MAP = {  # id 后缀 -> (detail_type, 新后缀字母)
    'kp_l5_20286_M2': ('formula', 'F2'),
    'kp_l5_20352_M1': ('formula', 'F1'),
    'kp_l5_20376_M1': ('formula', 'F1'),
    'kp_l5_20381_M1': ('formula', 'F1'),
    'kp_l5_20445_M1': ('formula', 'F1'),
    'kp_l5_20455_M1': ('case', 'C1'),
    'kp_l5_20457_M1': ('case', 'C1'),
    'kp_l5_20530_M1': ('case', 'C1'),
    'kp_l5_20537_M1': ('case', 'C1'),
}
# 同 micro 下新后缀冲突检查（F1/C1 是否已被占）
det_by_parent = collections.defaultdict(list)
for n in f['nodes']:
    if n.get('level') == 'detail':
        det_by_parent[n['parent_id']].append(n)
conflicts = []
for old_id, (dt, suf) in METHOD_MAP.items():
    pid = old_id.rsplit('_', 1)[0]
    for d in det_by_parent[pid]:
        tail = d['id'].rsplit('_', 1)[-1]
        if tail == suf and d['id'] != old_id:
            conflicts.append((old_id, suf, d['id']))
print('后缀冲突:', conflicts or '无')

renamed = []
for n in f['nodes']:
    if n.get('level') == 'detail' and n.get('detail_type') == 'method':
        dt, suf = METHOD_MAP[n['id']]
        new_id = n['id'].rsplit('_', 1)[0] + '_' + suf
        renamed.append((n['id'], new_id, dt))
        n['id'] = new_id
        n['detail_type'] = dt
print('method 改型 %d 条:' % len(renamed))
for a, b, c in renamed:
    print('  %s -> %s (%s)' % (a, b, c))

# 同步边引用：source/target 里的旧 _M* id
id_map = {a: b for a, b, _ in renamed}
edge_fixed = 0
for e in f['edges']:
    if e.get('source') in id_map:
        e['source'] = id_map[e['source']]; edge_fixed += 1
    if e.get('target') in id_map:
        e['target'] = id_map[e['target']]; edge_fixed += 1
print('边引用同步 %d 处' % edge_fixed)

# ---------- 2. sub_nodes 重建 ----------
KEY = {'formula': 'formulas', 'case': 'cases', 'person': 'people',
       'history': 'history', 'debate': 'debates'}
det_group = collections.defaultdict(lambda: collections.defaultdict(list))
for n in f['nodes']:
    if n.get('level') == 'detail':
        det_group[n['parent_id']][KEY[n['detail_type']]].append(n['name'])
fixed_sn = 0
for n in f['nodes']:
    if n.get('level') != 'micro':
        continue
    g = det_group.get(n['id'], {})
    n['sub_nodes'] = {k: g.get(k, []) for k in
                      ['formulas', 'cases', 'people', 'history', 'debates']}
    fixed_sn += 1
print('sub_nodes 重建 %d 个 micro' % fixed_sn)

# ---------- 3. micro 字段清理 ----------
moved_kw = empty_kw = dropped_content = 0
for n in f['nodes']:
    if n.get('level') != 'micro':
        continue
    kw = n.pop('keywords', None)
    if kw:
        tags = n.setdefault('tags', {})
        if not tags.get('keywords'):
            tags['keywords'] = kw
            moved_kw += 1
        else:
            empty_kw += 1  # tags 已有,丢弃顶层
    else:
        empty_kw += 1
    if n.pop('content', None) is not None:
        dropped_content += 1
print('micro: keywords 搬入 tags %d / 顶层空 %d / 删 content %d' % (moved_kw, empty_kw, dropped_content))

# ---------- 4. detail 字段清理 ----------
DETAIL_EXTRA = ['cluster_id', 'core', 'difficulty', 'disciplines',
                'graph_id', 'importance', 'keywords', 'sub_nodes']
cleaned = 0
for n in f['nodes']:
    if n.get('level') != 'detail':
        continue
    for k in DETAIL_EXTRA:
        n.pop(k, None)
    n['parents'] = [n['parent_id']]
    n.setdefault('source_origin', 'extension')
    cleaned += 1
print('detail 清理补齐 %d 条' % cleaned)

# ---------- 5. 顶层 ----------
n_macro = sum(1 for n in f['nodes'] if n.get('level') == 'macro')
n_meso = sum(1 for n in f['nodes'] if n.get('level') == 'meso')
n_micro = sum(1 for n in f['nodes'] if n.get('level') == 'micro')
n_expl = sum(1 for n in f['nodes'] if n.get('level') == 'explanation')
n_det = sum(1 for n in f['nodes'] if n.get('level') == 'detail')
n_h = sum(1 for e in f['edges'] if e.get('relation') != '包含')
chapters = [n['name'] for n in f['nodes'] if n.get('level') == 'macro']
f['source'] = ['宏观金融知识点.docx']
f['source_metadata'] = {
    "chapters": chapters,
    "domains": 0, "macros": n_macro, "mesos": n_meso, "micros": n_micro,
    "explanations": n_expl, "details": n_det,
    "nodes_total": len(f['nodes']), "edges_total": len(f['edges']),
    "edges_horizontal": n_h, "note": "domain 节点 kp_domain_001 由主控统一创建，本片段不重复携带。"}

os.makedirs(os.path.dirname(DST), exist_ok=True)
json.dump(f, open(DST, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('写出:', DST, os.path.getsize(DST), 'B')
