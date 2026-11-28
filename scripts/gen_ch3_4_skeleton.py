# -*- coding: utf-8 -*-
"""
从第三人自己的 micro_id_plan.json 生成第 3-4 章分片骨架（只有结构与 id，内容留空待填）。
用途：交给对方直接填内容，避免结构出错。
"""
import json, os, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'output', 'v13_merge_20261020')
PLAN = os.path.join(OUT, 'micro_id_plan.fixed.json')

CLUSTER_START = 335          # 第 1-2 章占 300~313，第 5-7 章占 314~334

d = json.load(open(PLAN, encoding='utf-8'))
seg = [m for m in d['micros'] if 281 <= int(m['k_id'].split('-')[1]) <= 560]
assert len(seg) == 280, len(seg)

# 章 / 节清单（按出现顺序）
macros, mesos = [], []
for m in seg:
    if m['macro_id'] not in [x['id'] for x in macros]:
        macros.append({'id': m['macro_id'], 'name': m['macro']})
    if m['meso_id'] not in [x['id'] for x in mesos]:
        mesos.append({'id': m['meso_id'], 'name': m['meso'], 'macro_id': m['macro_id']})
assert len(macros) == 2 and len(mesos) == 14, (len(macros), len(mesos))

cluster_of = {mm['id']: CLUSTER_START + i for i, mm in enumerate(mesos)}

nodes, edges = [], []

for mac in macros:
    nodes.append({
        'id': mac['id'], 'name': mac['name'], 'label': mac['name'],
        'level': 'macro', 'type': 'macro',
        'parent_id': 'kp_domain_001', 'parents': ['kp_domain_001'],
        'domain': '宏观金融',
    })
for me in mesos:
    nodes.append({
        'id': me['id'], 'name': me['name'], 'label': me['name'],
        'level': 'meso', 'type': 'meso',
        'parent_id': me['macro_id'], 'parents': [me['macro_id']],
        'domain': '宏观金融',
    })
    edges.append({'source': me['macro_id'], 'target': me['id'],
                  'relation': '包含', 'layer': 'hier'})

for m in seg:
    nodes.append({
        'id': m['micro_id'], 'name': m['name'], 'label': m['name'],
        'level': 'micro', 'type': 'micro',
        'parent_id': m['meso_id'], 'parents': [m['meso_id']],
        'domain': '宏观金融', 'domains': ['宏观金融'],
        'disciplines': [],                                   # TODO 待填
        'tags': {'type': '知识点', 'keywords': []},            # TODO keywords 待填
        'cluster_id': cluster_of[m['meso_id']],
        'cluster_ids': [cluster_of[m['meso_id']]],
        'cluster_name': m['meso'],
        'difficulty': 3,                                     # TODO 待改（1~4）
        'importance': 0.30,                                  # TODO 待改（0.10~0.90）
        'source_origin': 'generated',
        'core': False,                                       # TODO 每章挑 4 个改 true
        'sub_nodes': {'formulas': [], 'cases': [], 'people': [], 'history': [], 'debates': []},
    })
    nodes.append({
        'id': m['l4_id'], 'name': m['name'] + '的解释', 'label': m['name'] + '的解释',
        'level': 'explanation', 'type': 'explanation',
        'parent_id': m['micro_id'], 'parents': [m['micro_id']],
        'role': 'explanation',
        'content': '',                                       # TODO 必填，40~80 字
    })
    edges.append({'source': m['meso_id'], 'target': m['micro_id'],
                  'relation': '包含', 'layer': 'hier'})
    edges.append({'source': m['micro_id'], 'target': m['l4_id'],
                  'relation': '包含', 'layer': 'hier'})

doc = {
    'graph_id': 'v13_macro_finance',
    'title': '统一知识星系（v13 宏观金融）第 3-4 章片段',
    'schema': 'layered-knowledge-graph',
    'version': '1.0',
    'source': ['宏观金融知识点.docx'],
    '_todo': [
        'micro 的 disciplines：每点填 1 个学科（如「资产定价」「银行学」「金融风险管理」）',
        'micro 的 tags.keywords：每点填 2~4 个关键词',
        'micro 的 difficulty：按 1~4 填（1 最浅、4 最难），四个值都要有',
        'micro 的 importance：0.10~0.90，全片 5 个以上取值，中位控制在 0.30 左右',
        'micro 的 core：全部 280 个点里标 4~8 个 true（2% 左右）',
        'explanation 的 content：每条必填，40~80 字，不能为空',
        'detail：本骨架没有 detail，需自己新增 ≥70 条（见说明书第三节）',
        '横向边：本骨架只有包含边，需自己新增 ≥560 条（见说明书第四节）',
    ],
    'source_metadata': {
        'chapters': ['第三章 宏观金融资产定价', '第四章 银行与金融中介学'],
        'domains': 0, 'macros': 2, 'mesos': 14,
        'micros': 280, 'explanations': 280, 'details': 0,
        'nodes_total': len(nodes), 'edges_total': len(edges),
        'edges_horizontal': 0, 'horizontal_per_point': 0.0,
        'note': 'domain 节点 kp_domain_001 由主控统一创建，本片段不重复建',
    },
    'nodes': nodes,
    'edges': edges,
}

p = os.path.join(OUT, 'frag_ch3-4.skeleton.json')
json.dump(doc, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

print('nodes', len(nodes), collections.Counter(n['level'] for n in nodes))
print('edges', len(edges))
print('簇号', CLUSTER_START, '~', CLUSTER_START + len(mesos) - 1)
for me in mesos:
    print('  ', me['id'], me['name'], '簇', cluster_of[me['id']])
print('written', p)
