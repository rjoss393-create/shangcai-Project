# -*- coding: utf-8 -*-
"""把 v13（980 点三片合并版）并入 v12 主图：
 - v12 原「宏观金融」域下 6 个学科（金融学/国际金融/商业银行经营管理/金融风险管理/金融市场学/保险学）
   → 整体改挂到「微观金融」域（kp_domain_002）
 - 新 980 点（7 学科）→ 挂到「宏观金融」域（kp_domain_001）
输出：data/layered/v12_layered.json（先备份）+ 前端 data/galaxy_v13.json（同一份）
"""
import json, collections, io, sys, os, shutil, datetime
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

BASE = r'E:/上财项目'
V12 = BASE + '/data/layered/v12_layered.json'
V13 = BASE + '/newcssSUFE-Knowledge-Galaxy/data/galaxy_v13.json'
FE = BASE + '/newcssSUFE-Knowledge-Galaxy/data/galaxy_v13.json'

v12 = json.load(open(V12, encoding='utf-8'))
v13 = json.load(open(V13, encoding='utf-8'))
print('v12: %d 节点 %d 边' % (len(v12['nodes']), len(v12['edges'])))
print('v13: %d 节点 %d 边' % (len(v13['nodes']), len(v13['edges'])))

DOM_MACRO = 'kp_domain_001'   # 宏观金融
DOM_MICRO = 'kp_domain_002'   # 微观金融
SIX = ['kp_macro_001', 'kp_macro_002', 'kp_macro_003', 'kp_macro_004', 'kp_macro_013', 'kp_macro_014']

# ---------- 1. 6 学科改挂到微观金融 ----------
moved = 0
for n in v12['nodes']:
    if n['id'] in SIX:
        assert n['parent_id'] == DOM_MACRO, n
        n['parent_id'] = DOM_MICRO
        n['parents'] = [DOM_MICRO]
        moved += 1
edge_fixed = 0
for e in v12['edges']:
    if e.get('relation') == '包含' and e.get('source') == DOM_MACRO and e.get('target') in SIX:
        e['source'] = DOM_MICRO
        if e.get('description'):
            e['description'] = e['description'].replace('宏观金融', '微观金融')
        edge_fixed += 1
print('改挂学科 %d 个，包含边改 source %d 条' % (moved, edge_fixed))

# ---------- 2. 并入 v13（去掉其 domain 节点，复用 v12 的 kp_domain_001）----------
v12_ids = {n['id'] for n in v12['nodes']}
add_nodes, dup = [], []
for n in v13['nodes']:
    if n.get('level') == 'domain':
        continue
    if n['id'] in v12_ids:
        dup.append(n['id'])
        continue
    n = dict(n)
    # 对齐 v12 字段形态（v12 节点有 page/layer/media）
    n.setdefault('page', None)
    n.setdefault('layer', n.get('level'))
    n.setdefault('media', None)
    add_nodes.append(n)
assert not dup, 'id 冲突: %s' % dup[:10]
print('并入节点 %d（domain 节点复用 kp_domain_001）' % len(add_nodes))

exist_e = {(e.get('source'), e.get('target'), e.get('relation')) for e in v12['edges']}
add_edges = []
for e in v13['edges']:
    key = (e.get('source'), e.get('target'), e.get('relation'))
    if key in exist_e:
        continue
    e = dict(e)
    e['layer'] = 'hier' if e.get('relation') == '包含' else 'micro'
    add_edges.append(e)
    exist_e.add(key)
print('并入边 %d' % len(add_edges))

v12['nodes'] += add_nodes
v12['edges'] += add_edges

# ---------- 3. 统计 ----------
lv = collections.Counter(n.get('level') for n in v12['nodes'])
mac = collections.defaultdict(list)
for n in v12['nodes']:
    if n.get('level') == 'macro':
        mac[n.get('parent_id')].append(n['label'])
print()
print('合并后：%d 节点 %s' % (len(v12['nodes']), dict(lv)))
print('  边：%d' % len(v12['edges']))
for d in ['kp_domain_001', 'kp_domain_002', 'kp_domain_003', 'kp_domain_004', 'kp_domain_005']:
    lst = mac.get(d, [])
    print('  %s: %d 学科 %s' % (d, len(lst), lst if d in ('kp_domain_001',) else ''))

v12['title'] = '统一知识星系（v13 · 宏观金融 980 点 + 微观金融 18 学科）'
v12['version'] = 'v13'
sm = v12.setdefault('source_metadata', {})
sm.update({
    'domains': 5, 'macros': lv['macro'], 'mesos': lv['meso'], 'micros': lv['micro'],
    'explanations': lv['explanation'], 'details': lv['detail'],
    'nodes_total': len(v12['nodes']), 'edges_total': len(v12['edges']),
    'note': 'v13：原宏观金融 6 学科改挂微观金融；宏观金融域换为 980 点三片合并新图（7 学科）',
})

# ---------- 4. 备份 + 写出 ----------
bak = V12 + '.bak-20261021-v13'
if not os.path.exists(bak):
    shutil.copy2(V12, bak)
    print('\n备份:', bak, '%.1f MB' % (os.path.getsize(bak) / 1048576.0))

json.dump(v12, open(V12, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('写出后端源:', V12, '%.1f MB' % (os.path.getsize(V12) / 1048576.0))
json.dump(v12, open(FE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('写出前端 local:', FE, '%.1f MB' % (os.path.getsize(FE) / 1048576.0))
