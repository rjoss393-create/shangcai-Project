# -*- coding: utf-8 -*-
"""
把第二个人的 frag_ch1-2.json（+ frag_ch1-2.cross.json）修成「可直接合并」的版本。
只做机械修补，不改任何一条人工写的内容（名字只做 9 处已由标准件确认的修正）。
"""
import json, re, collections, os

ROOT = r'E:\上财项目'
OUT = os.path.join(ROOT, 'output', 'v13_merge_20261020')
os.makedirs(OUT, exist_ok=True)

shard = json.load(open(os.path.join(ROOT, 'frag_ch1-2.json'), encoding='utf-8'))
cross = json.load(open(os.path.join(ROOT, 'frag_ch1-2.cross.json'), encoding='utf-8'))
plan = json.load(open(os.path.join(ROOT, 'micro_id_plan.json'), encoding='utf-8'))['micros']
std = json.load(open(os.path.join(ROOT, 'galaxy_v13.json'), encoding='utf-8'))

log = []

# ---------- 0. 9 处名字修正（标准件已确认的写法） ----------
NAME_FIX = {
    'kp_micro_20182': '自然利率 (r*)',
    'kp_micro_20346': '无套利期限结构模型（债券定价）',
    'kp_micro_20463': '外部融资溢价 (EFP)（宏观加速）',
    'kp_micro_20564': 'CoVaR 与 ΔCoVaR',
    'kp_micro_20585': '逆周期资本缓冲 (CCyB)（宏观审慎）',
    'kp_micro_20749': '资本外逃 (Capital Flight)（国际资本流动）',
    'kp_micro_20885': 'r - g 动态 (利率减去增长率)',
    'kp_micro_20886': 'r < g 时代的债务可持续性',
    'kp_micro_20887': '债务可持续性分析 (DSA)（主权债务）',
}

nodes = shard['nodes']
by = collections.defaultdict(list)
for x in nodes:
    by[x['level']].append(x)
byid = {x['id']: x for x in nodes}

# ---------- 1. 删 meso 名里的编号前缀，cluster_name 对齐 meso 名 ----------
for m in by['meso']:
    clean = re.sub(r'^\d+(\.\d+)?\s+', '', m['name']).strip()
    if clean != m['name']:
        m['name'] = clean
        m['label'] = clean
        log.append('meso 去编号前缀: %s' % m['id'])
meso_name = {m['id']: m['name'] for m in by['meso']}
for x in by['micro']:
    pn = meso_name.get(x.get('parent_id'))
    if pn and x.get('cluster_name') != pn:
        x['cluster_name'] = pn
        log.append('cluster_name 对齐节名: %s' % x['id'])

# ---------- 2. 名字修正（含释义重命名） ----------
for x in by['micro']:
    if x['id'] in NAME_FIX:
        old = x['name']
        x['name'] = NAME_FIX[x['id']]
        x['label'] = NAME_FIX[x['id']]
        log.append('改 micro 名: %s  %s -> %s' % (x['id'], old, x['name']))
for e in by['explanation']:
    p = byid.get(e.get('parent_id'))
    if p:
        want = p['name'] + '的解释'
        if e['name'] != want:
            e['name'] = want
            e['label'] = want

# ---------- 3. difficulty 5 -> 4 ----------
for x in by['micro']:
    if x.get('difficulty') == 5:
        x['difficulty'] = 4
        log.append('difficulty 5->4: %s' % x['id'])

# ---------- 4. 补齐字段 ----------
for x in by['macro'] + by['meso']:
    x.setdefault('source_origin', 'original')

for x in by['micro']:
    x.setdefault('description', '')
    x.setdefault('is_seed', False)
    x.setdefault('is_cross_cluster', False)
    if 'core' not in x:
        x['core'] = False
    if 'cluster_ids' not in x:
        x['cluster_ids'] = [x.get('cluster_id')] if x.get('cluster_id') is not None else []

for e in by['explanation']:
    p = byid.get(e.get('parent_id')) or {}
    e.setdefault('cluster_id', p.get('cluster_id'))
    e.setdefault('cluster_ids', [p.get('cluster_id')] if p.get('cluster_id') is not None else [])
    e.setdefault('source_origin', 'original')

for d in by['detail']:
    p = byid.get(d.get('parent_id')) or {}
    d.setdefault('cluster_id', p.get('cluster_id'))
    d.setdefault('cluster_ids', [p.get('cluster_id')] if p.get('cluster_id') is not None else [])
    d.setdefault('cluster_name', p.get('cluster_name'))
    d.setdefault('is_cross_cluster', False)

# ---------- 5. 重建「包含」边（全覆盖，字段对齐标准件） ----------
KEEP = [x for x in shard['edges'] if x.get('relation') != '包含']
NOTE = {'macro': 'macro 包含 meso', 'micro': 'meso 包含 micro', 'explanation': 'micro 包含 explanation'}


def hier(src, dst, note):
    e = {'source': src, 'target': dst, 'relation': '包含', 'layer': 'hier'}
    if note:
        e['relation_note'] = note
    e['confidence'] = 1.0
    e['source_origin'] = 'original'
    return e


hier_edges = []
for m in by['meso']:
    hier_edges.append(hier(m['parent_id'], m['id'], NOTE['macro']))
for x in by['micro']:
    hier_edges.append(hier(x['parent_id'], x['id'], NOTE['micro']))
for e in by['explanation']:
    hier_edges.append(hier(e['parent_id'], e['id'], NOTE['explanation']))
for d in by['detail']:
    hier_edges.append(hier(d['parent_id'], d['id'], None))
log.append('重建包含边: %d 条（原 14，补 %d）' % (len(hier_edges), len(hier_edges) - 14))

# ---------- 6. 并入 cross.json 里的跨章边（去重） ----------
have = {(e['source'], e['target'], e['relation']) for e in KEEP + hier_edges}
added, dup_main, dup_batch = 0, 0, 0
seen = set()
for x in cross['edges']:
    k = (x['source'], x['target'], x['relation'])
    if k in have:
        dup_main += 1
        continue
    if k in seen:
        dup_batch += 1
        continue
    seen.add(k)
    ne = {'source': x['source'], 'target': x['target'], 'relation': x['relation'], 'layer': 'micro'}
    if x.get('relation_note'):
        ne['relation_note'] = x['relation_note']
    ne['confidence'] = x.get('confidence', 1.0)
    ne['source_origin'] = x.get('source_origin', 'generated')
    KEEP.append(ne)
    added += 1
log.append('并入跨章边: 新增 %d 条（与主文件重复 %d、批内重复 %d）' % (added, dup_main, dup_batch))

edges = hier_edges + KEEP

# ---------- 7. 重写元数据 ----------
hz = [e for e in edges if e.get('relation') != '包含']
par = {x['id']: x.get('parent_id') for x in nodes}
lvl = {x['id']: x.get('level') for x in nodes}


def anc(i, t):
    p = par.get(i)
    n = 0
    while p and n < 6:
        if lvl.get(p) == t:
            return p
        p = par.get(p)
        n += 1


same_meso = sum(1 for e in hz if par.get(e['source']) == par.get(e['target']))
cross_ch = sum(1 for e in hz if anc(e['source'], 'macro') != anc(e['target'], 'macro'))

out = {
    'graph_id': 'v13_macro_finance',
    'title': '统一知识星系（v13 宏观金融）第 1-2 章片段 — 可合并版',
    'schema': 'layered-knowledge-graph',
    'version': '1.1',
    'source': ['宏观金融知识点.docx', '知识星系图谱数据格式规范_v1.md', '交付补充说明_与现网效果对齐_v1.md'],
    'source_metadata': {
        'chapters': ['第一章 宏观经济学基础', '第二章 货币经济学与货币政策'],
        'domains': 0,
        'macros': len(by['macro']),
        'mesos': len(by['meso']),
        'micros': len(by['micro']),
        'explanations': len(by['explanation']),
        'details': len(by['detail']),
        'nodes_total': len(nodes),
        'edges_total': len(edges),
        'contain_edges': len(hier_edges),
        'edges_horizontal': len(hz),
        'horizontal_per_point': round(len(hz) / max(1, len(by['micro'])), 2),
        'horizontal_same_meso': same_meso,
        'horizontal_cross_meso': len(hz) - same_meso,
        'horizontal_cross_chapter': cross_ch,
        'id_authority': 'micro_id_plan.json / meso_id_map.json / macro_id_map.json（K-0001~K-0280 → kp_micro_20001~20280）',
        'note': 'domain 节点 kp_domain_001 由主控统一创建，本片段不重复建。'
                '本文件由 frag_ch1-2.json（第二人交付）+ frag_ch1-2.cross.json 机械修补而成，'
                '未改动任何人工撰写的释义 / 深层内容 / 关系理由。',
        'patched': [
            'meso 名去掉「1.1 」编号前缀，cluster_name 对齐节名（§8.2）',
            'kp_micro_20182 / kp_l4_20182 去掉裸 LaTeX：自然利率 ($r^*$) → 自然利率 (r*)',
            'difficulty=5 的 5 个点降为 4（规范 1~4）',
            '补 685 条「包含」边，层级全覆盖并补齐 confidence / source_origin / relation_note',
            '并入 cross.json 的跨章边（去重）',
            '补齐 source_origin / cluster_id / cluster_ids / cluster_name / core / description / is_seed / is_cross_cluster',
        ],
    },
    'nodes': nodes,
    'edges': edges,
}

p = os.path.join(OUT, 'frag_ch1-2.merged_ready.json')
json.dump(out, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
print('已写出:', p, os.path.getsize(p), 'B')
print('节点 %d | 边 %d | 包含 %d | 横向 %d（节内 %d / 跨主题 %d / 跨章 %d）'
      % (len(nodes), len(edges), len(hier_edges), len(hz), same_meso, len(hz) - same_meso, cross_ch))
print()
for l in log[:40]:
    print(' -', l)
print(' ... 共 %d 条修补动作' % len(log))
