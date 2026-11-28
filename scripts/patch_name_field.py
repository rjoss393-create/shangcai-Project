# -*- coding: utf-8 -*-
"""合并后补丁：① 所有节点补 name=label（local 模式只认 name）
               ② source_metadata 统计字段对齐实际
对象：data/layered/v12_layered.json 与 前端 data/galaxy_v13.json（同一份）
"""
import json, collections, io, sys, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

FILES = [r'E:/上财项目/data/layered/v12_layered.json',
         r'E:/上财项目/newcssSUFE-Knowledge-Galaxy/data/galaxy_v13.json']

for p in FILES:
    d = json.load(open(p, encoding='utf-8'))
    fixed = 0
    for n in d['nodes']:
        if not n.get('name'):
            n['name'] = n.get('label')
            fixed += 1
    lv = collections.Counter(n.get('level') for n in d['nodes'])
    sm = d.setdefault('source_metadata', {})
    sm['total_nodes'] = len(d['nodes'])
    sm['total_edges'] = len(d['edges'])
    sm['level_distribution'] = dict(lv)
    sm.update({'domains': lv['domain'], 'macros': lv['macro'], 'mesos': lv['meso'],
               'micros': lv['micro'], 'explanations': lv['explanation'], 'details': lv['detail'],
               'nodes_total': len(d['nodes']), 'edges_total': len(d['edges'])})
    json.dump(d, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    miss = sum(1 for n in d['nodes'] if not n.get('name'))
    print('%s\n  补 name %d 个，仍缺 %d，%.1f MB' % (p, fixed, miss, os.path.getsize(p) / 1048576.0))
