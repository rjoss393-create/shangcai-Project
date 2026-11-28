# -*- coding: utf-8 -*-
"""校验 frag_ch3-4.cross.json：source 存在性、target_name 对位、关系合法、重复边"""
import json, collections, io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

BASE = r'E:/上财项目'
frag = json.load(open(BASE + '/frag_ch3-4.json', encoding='utf-8'))
cross = json.load(open(BASE + '/frag_ch3-4.cross.json', encoding='utf-8'))
f12 = json.load(open(BASE + '/output/v13_merge_20261020/frag_ch1-2.merged_ready.json', encoding='utf-8'))
f57 = json.load(open(BASE + '/output/v13_merge_20261020/frag_ch5-7.json', encoding='utf-8'))

# 3-4 章 micro id 集合
ids34 = {n['id'] for n in frag['nodes'] if n.get('level') == 'micro'}
# 1-2 / 5-7 章 micro 名字集合（其他分片的 target 落点）
names12 = {n['name'] for n in f12['nodes'] if n.get('level') == 'micro'}
names57 = {n['name'] for n in f57['nodes'] if n.get('level') == 'micro'}
# 3-4 章内部已有边，查重复
inner = {(e['source'], e.get('target_name') or e.get('target')) for e in frag.get('cross_edges', frag.get('edges', []))
         if e.get('relation') not in ('包含',)}
# 分片内边结构可能是 edges; cross edges 单独文件。取 edges 里非包含的 (source,target)
inner_pairs = set()
for e in frag.get('edges', []):
    if e.get('relation') != '包含':
        inner_pairs.add((e['source'], e.get('target_name', e.get('target'))))

edges = cross.get('edges', [])
print('cross edges 共', len(edges))
rels = collections.Counter()
bad_source, bad_target, ambiguous, dup_inner = [], [], [], []
name_hits = collections.Counter()
for e in edges:
    src, tn, rel = e['source'], e['target_name'], e['relation']
    rels[rel] += 1
    if src not in ids34:
        bad_source.append((src, tn))
    hits = []
    if tn in names12: hits.append('1-2')
    if tn in names57: hits.append('5-7')
    name_hits['+'.join(hits) or 'MISS'] += 1
    if not hits:
        bad_target.append((src, tn))
    elif len(hits) > 1:
        ambiguous.append((src, tn, hits))
    if (src, tn) in inner_pairs:
        dup_inner.append((src, tn))
    # note 非空检查
    if not (e.get('note') or '').strip():
        print('  空note:', src, tn)

print('关系分布', dict(rels))
print('target 落点分布', dict(name_hits))
print('source 不在 3-4 章:', bad_source)
print('target 名字对不上:', bad_target)
print('target 双分片命中(需指定):', ambiguous)
print('与 3-4 章内部边重复:', dup_inner)

# source id 是否真的跨出本片语义（抽查 note 语义合理性只列前 5 条人审）
print()
print('-- 人工抽查 note 语义（全部 20 条）--')
for e in edges:
    print('  %s --%s--> %s | %s' % (e['source'].split('_')[-1], e['relation'], e['target_name'], e['note']))
