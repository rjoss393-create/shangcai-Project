# -*- coding: utf-8 -*-
"""由分片生成可直接上线的预览版：补 domain 节点与 domain→macro 包含边。"""
import json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'output', 'v13_merge_20261020')

src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(OUT, 'frag_ch5-7.json')
dst = sys.argv[2] if len(sys.argv) > 2 else os.path.join(OUT, 'frag_ch5-7.preview.json')

d = json.load(open(src, encoding='utf-8'))
if not any(n['level'] == 'domain' for n in d['nodes']):
    d['nodes'].insert(0, {
        'id': 'kp_domain_001', 'name': '宏观金融', 'label': '宏观金融',
        'level': 'domain', 'type': 'domain', 'parent_id': None, 'parents': [],
        'domain': '宏观金融',
    })
    have = {(e['source'], e['target']) for e in d['edges']}
    ins = []
    for n in d['nodes']:
        if n['level'] == 'macro':
            n['parent_id'] = 'kp_domain_001'
            n['parents'] = ['kp_domain_001']
            if ('kp_domain_001', n['id']) not in have:
                ins.append({'source': 'kp_domain_001', 'target': n['id'],
                            'relation': '包含', 'layer': 'hier'})
    d['edges'] = ins + d['edges']
    m = d['source_metadata']
    m['domains'] = 1
    m['nodes_total'] = len(d['nodes'])
    m['edges_total'] = len(d['edges'])

json.dump(d, open(dst, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('written', dst, len(d['nodes']), 'nodes', len(d['edges']), 'edges')
