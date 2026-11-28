# -*- coding: utf-8 -*-
"""三片合并 → 980 点完整宏观金融图谱
输入：
  frag_ch1-2.merged_ready.json (280)
  frag_ch3-4.fixed.json         (280)
  frag_ch5-7.json               (420)
  + 三份 cross 边（3-4 章 20 / 5-7 章 117 已验证 / 1-2 章 47）
输出：
  newcssSUFE-Knowledge-Galaxy/data/galaxy_v13.json
"""
import json, collections, io, sys, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

BASE = r'E:/上财项目'
OUTDIR = BASE + '/output/v13_merge_20261020'
DST = BASE + '/newcssSUFE-Knowledge-Galaxy/data/galaxy_v13.json'

FRAGS = [
    ('ch1-2', OUTDIR + '/frag_ch1-2.merged_ready.json'),
    ('ch3-4', OUTDIR + '/frag_ch3-4.fixed.json'),
    ('ch5-7', OUTDIR + '/frag_ch5-7.json'),
]

nodes, edges = [], []
for tag, p in FRAGS:
    d = json.load(open(p, encoding='utf-8'))
    nodes += d['nodes']
    for e in d['edges']:
        e = dict(e)
        e.setdefault('layer', 'micro' if e.get('relation') != '包含' else 'hier')
        edges.append(e)
    print('载入 %s: %d 节点 %d 边' % (tag, len(d['nodes']), len(d['edges'])))

id_set = {n['id'] for n in nodes}
assert len(id_set) == len(nodes), 'id 重复'

# ---------- domain 节点 + domain→macro ----------
DOMAIN_ID = 'kp_domain_001'
if DOMAIN_ID not in id_set:
    nodes.append({
        "id": DOMAIN_ID, "name": "宏观金融", "label": "宏观金融",
        "level": "domain", "type": "domain", "parent_id": None,
        "parents": [], "domain": "宏观金融"})
    id_set.add(DOMAIN_ID)
macros = [n['id'] for n in nodes if n.get('level') == 'macro']
for mid in macros:
    edges.append({"source": DOMAIN_ID, "target": mid, "relation": "包含", "layer": "hier"})
print('domain→macro 边 %d 条: %s' % (len(macros), macros))
# macro 的 parent 指向 domain
for n in nodes:
    if n.get('level') == 'macro':
        n['parent_id'] = DOMAIN_ID
        n['parents'] = [DOMAIN_ID]

# ---------- name → id（micro 层） ----------
name2id = {}
dup_name = collections.defaultdict(list)
for n in nodes:
    if n.get('level') == 'micro':
        dup_name[n['name']].append(n['id'])
for k, v in dup_name.items():
    if len(v) > 1:
        print('  !! micro 同名:', k, v)
    name2id[k] = v[0]
print('micro 名字索引 %d 个（同名 %d 组）' % (len(name2id), sum(1 for v in dup_name.values() if len(v) > 1)))

# ---------- 跨片同名知识点消歧 ----------
# 「逆周期资本缓冲 (CCyB)（宏观审慎）」：ch3-4 的 20532（巴塞尔III 条文口径）
# 与 ch5-7 的 20585（宏观审慎政策工具）是同名知识点，改 20532 加口径后缀，
# 并在两者间补一条「映射」边（同一概念的两处表述）。
RENAME = {
    'kp_micro_20532': ('逆周期资本缓冲 (CCyB)（宏观审慎）', '逆周期资本缓冲 (CCyB)（巴塞尔III 口径）'),
}
rename_pairs = []
for nid, (old, new) in RENAME.items():
    tgt = next((n for n in nodes if n['id'] == nid), None)
    if not tgt or tgt['name'] != old:
        print('  跳过改名（不存在或已改）:', nid)
        continue
    tgt['name'] = tgt['label'] = new
    for c in nodes:  # 子节点（释义/detail）同步
        if c.get('parent_id') == nid and c['name'].startswith(old):
            c['name'] = c['label'] = new + c['name'][len(old):]
    rename_pairs.append((nid, new))
    print('  改名 %s: %s → %s' % (nid, old, new))
# 重建 name→id
name2id = {}
for n in nodes:
    if n.get('level') == 'micro':
        name2id[n['name']] = n['id']

# ---------- 跨片边 ----------
cross_pairs = []   # (source_id, target_id, relation, note, 来源)
bad = []

# ⓿ 同名知识点的跨片桥接（20585 宏观审慎工具 ↔ 20532 巴塞尔条文）
cross_pairs.append(('kp_micro_20585', 'kp_micro_20532', '映射',
                    '同一工具在宏观审慎政策与巴塞尔III 监管条文两处的表述', 'dup-bridge'))

# ① 3-4 章 20 条（target_name + target_frag）
c34 = json.load(open(OUTDIR + '/frag_ch3-4.cross.fixed.json', encoding='utf-8'))
for e in c34['edges']:
    s = e['source']
    t = name2id.get(e['target_name'])
    if s not in id_set or not t:
        bad.append(('ch3-4', e['source'], e['target_name'], bool(t)))
        continue
    cross_pairs.append((s, t, e['relation'], e['note'], 'ch3-4'))

# ② 5-7 章 117 条（A 段，relation 非空；direction=in 交换）
c57 = json.load(open(OUTDIR + '/frag_ch5-7.cross.json', encoding='utf-8'))
n57 = 0
for e in c57['edges']:
    if not e.get('relation'):
        continue
    s, t = e['source'], name2id.get(e['target_name'])
    if s not in id_set or not t:
        bad.append(('ch5-7', e['source'], e['target_name'], bool(t)))
        continue
    if e.get('direction') == 'in':
        s, t = t, s
    cross_pairs.append((s, t, e['relation'], e.get('relation_note') or e.get('note') or '', 'ch5-7'))
    n57 += 1
print('5-7 章跨片边载入 %d 条（relation 空的 %d 条候选已跳过）'
      % (n57, sum(1 for e in c57['edges'] if not e.get('relation'))))

# ③ 1-2 章 47 条（带 target id）
c12 = json.load(open(BASE + '/frag_ch1-2.cross.json', encoding='utf-8'))
for e in c12['edges']:
    s, t = e['source'], e.get('target')
    if s not in id_set or t not in id_set:
        bad.append(('ch1-2', s, t, t in id_set))
        continue
    cross_pairs.append((s, t, e['relation'], e.get('relation_note') or '', 'ch1-2'))
print('1-2 章跨片边载入 %d 条' % len(c12['edges']))

# 去重（含与片内已有边重复）
exist = {(e['source'], e['target'], e.get('relation')) for e in edges}
added = dedup = selfloop = 0
for s, t, rel, note, src in cross_pairs:
    if s == t:
        selfloop += 1
        continue
    if (s, t, rel) in exist or (t, s, rel) in exist:
        dedup += 1
        continue
    edges.append({"source": s, "target": t, "relation": rel, "layer": "micro",
                  "relation_note": note, "confidence": 1.0,
                  "source_origin": "cross_" + src})
    exist.add((s, t, rel))
    added += 1
print('跨片边：候选 %d，新增 %d，去重 %d，自环 %d，异常 %d'
      % (len(cross_pairs), added, dedup, selfloop, len(bad)))
for b in bad[:15]:
    print('   异常:', b)

# ---------- 统计 ----------
lv = collections.Counter(n.get('level') for n in nodes)
rel = collections.Counter(e.get('relation') for e in edges)
horiz = sum(v for k, v in rel.items() if k != '包含')
n_micro = lv['micro']
print()
print('节点 %d %s' % (len(nodes), dict(lv)))
print('边   %d %s' % (len(edges), dict(rel)))
print('横向边 %d，每点 %.2f' % (horiz, horiz / float(n_micro)))
# 跨主题边
parent_of = {n['id']: n.get('parent_id') for n in nodes}
cross_topic = 0
for e in edges:
    if e.get('relation') == '包含':
        continue
    ps = parent_of.get(e['source']); pt = parent_of.get(e['target'])
    if ps and pt and ps != pt:
        cross_topic += 1
print('跨主题边 %d (%.1f%%)' % (cross_topic, 100.0 * cross_topic / horiz))

out = {
    "graph_id": "v13",
    "title": "统一知识星系 · 宏观金融（980 点三片合并版）",
    "version": "v13",
    "schema": "layered-v6",
    "source": ["宏观金融知识点.docx"],
    "source_metadata": {
        "chapters": ["第一章 宏观经济学基础", "第二章 货币经济学与货币政策",
                     "第三章 宏观金融资产定价", "第四章 银行与金融中介学",
                     "第五章 宏观审慎与金融稳定", "第六章 开放经济宏观金融",
                     "第七章 财政政策与公共债务"],
        "domains": 1, "macros": lv['macro'], "mesos": lv['meso'],
        "micros": lv['micro'], "explanations": lv['explanation'], "details": lv['detail'],
        "nodes_total": len(nodes), "edges_total": len(edges),
        "edges_horizontal": horiz, "horizontal_per_point": round(horiz / float(n_micro), 2),
        "cross_fragment_edges": added,
        "note": "三片合并：1-2 章 280 + 3-4 章 280 + 5-7 章 420"
    },
    "nodes": nodes,
    "edges": edges,
}
os.makedirs(os.path.dirname(DST), exist_ok=True)
json.dump(out, open(DST, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('\n写出:', DST, '%.1f MB' % (os.path.getsize(DST) / 1048576.0))
