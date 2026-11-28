# -*- coding: utf-8 -*-
"""8000 页面 local 兜底数据（精简格式）同步合并：
   前端/SUFE-Knowledge-Galaxy/data/galaxy_v12.json
   — 6 学科改挂微观金融；并入 980 点（7 学科）挂宏观金融
"""
import json, collections, io, sys, os, shutil
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

BASE = r'E:/上财项目'
DST = BASE + '/前端/SUFE-Knowledge-Galaxy/data/galaxy_v12.json'
V13 = BASE + '/newcssSUFE-Knowledge-Galaxy/data/galaxy_v13.json'

d = json.load(open(DST, encoding='utf-8'))
v13 = json.load(open(V13, encoding='utf-8'))
print('前端精简 v12: %d 节点 %d 边' % (len(d['nodes']), len(d['edges'])))

DOM_MACRO, DOM_MICRO = 'kp_domain_001', 'kp_domain_002'
SIX = {'kp_macro_001', 'kp_macro_002', 'kp_macro_003', 'kp_macro_004', 'kp_macro_013', 'kp_macro_014'}

# 1. 6 学科改挂
moved = 0
for n in d['nodes']:
    if n['id'] in SIX:
        n['parent_id'] = DOM_MICRO
        n['domain'] = '微观金融' if 'domain' in n else n.get('domain')
        moved += 1
ef = 0
for e in d['edges']:
    if e.get('relation') == '包含' and e.get('source') == DOM_MACRO and e.get('target') in SIX:
        e['source'] = DOM_MICRO
        if e.get('description'):
            e['description'] = e['description'].replace('宏观金融', '微观金融')
        ef += 1
print('改挂 %d 学科 / %d 条包含边' % (moved, ef))

# 2. 并入 v13（精简格式）
ids = {n['id'] for n in d['nodes']}
add_n, add_e = [], []
for n in v13['nodes']:
    if n.get('level') == 'domain' or n['id'] in ids:
        continue
    add_n.append({'domain': n.get('domain') or '宏观金融', 'id': n['id'],
                  'level': n['level'], 'name': n.get('name') or n.get('label'),
                  'parent_id': n.get('parent_id')})
exist = {(e.get('source'), e.get('target'), e.get('relation')) for e in d['edges']}
for e in v13['edges']:
    key = (e.get('source'), e.get('target'), e.get('relation'))
    if key in exist:
        continue
    add_e.append({'source': e['source'], 'target': e['target'],
                  'relation': e['relation'],
                  'description': e.get('relation_note') or e.get('description') or '',
                  'confidence': e.get('confidence', 1.0),
                  'is_bridge': False, 'bridge_type': None,
                  'source_origin': e.get('source_origin') or 'generated'})
    exist.add(key)
print('并入 %d 节点 / %d 边' % (len(add_n), len(add_e)))
d['nodes'] += add_n
d['edges'] += add_e

# 3. metadata
lv = collections.Counter(n.get('level') for n in d['nodes'])
rel = collections.Counter(e.get('relation') for e in d['edges'])
m = d.setdefault('metadata', {})
m.update({'total_nodes': len(d['nodes']),
          'total_nodes_excluding_l4': sum(v for k, v in lv.items() if k != 'explanation'),
          'level_distribution': dict(lv),
          'total_edges': len(d['edges']),
          'edge_distribution': dict(rel),
          'version': 'v13',
          'updated_at': '2026-10-21',
          'note': 'v13：原宏观金融 6 学科改挂微观金融；宏观金融域换为 980 点三片合并新图'})
print('合并后 %d 节点 %d 边 %s' % (len(d['nodes']), len(d['edges']), dict(lv)))

bak = DST + '.bak-20261021-v13'
if not os.path.exists(bak):
    shutil.copy2(DST, bak)
    print('备份:', bak, '%.1f MB' % (os.path.getsize(bak) / 1048576.0))
json.dump(d, open(DST, 'w', encoding='utf-8'), ensure_ascii=False)
print('写出:', DST, '%.1f MB' % (os.path.getsize(DST) / 1048576.0))
