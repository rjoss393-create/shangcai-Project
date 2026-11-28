# -*- coding: utf-8 -*-
"""生成第 5-7 章分片的跨片边清单（只写 target_name，不写 id）。"""
import json, os, collections, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cross_spec_ch5_7 import C as CROSS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'output', 'v13_merge_20261020')
V12 = os.path.join(ROOT, 'data', 'layered', 'v12_layered.json')

plan = json.load(open(os.path.join(OUT, 'micro_id_plan.fixed.json'), encoding='utf-8'))['micros']
pinfo = {p['micro_id']: p for p in plan}

CHAP = ['第一章 宏观经济学基础', '第二章 货币经济学与货币政策', '第三章 宏观金融资产定价',
        '第四章 银行与金融中介学', '第五章 宏观审慎与金融稳定', '第六章 开放经济宏观金融',
        '第七章 财政政策与公共债务']


def chap_of(mid):
    k = int(mid.split('_')[-1]) - 20001
    return k // 140          # 0..6


def node_name(mid):
    p = pinfo.get(mid)
    return p['name'] if p else mid


edges = []

# ---------- A. 人工核对的第 5-7 章 ↔ 第 1-4 章 跨片边 ----------
for a, b, rel, note, d in CROSS:
    ia, ib = 'kp_micro_%d' % a, 'kp_micro_%d' % b
    assert ia in pinfo and ib in pinfo, (a, b)
    assert a >= 20561 and b < 20561, ('方向固定为片内在前', a, b)
    edges.append({
        'source': ia,
        'target_name': node_name(ib),
        'target_chapter': CHAP[chap_of(ib)],
        'target_scope': '本图谱第 %d 章（同图另一分片）' % (chap_of(ib) + 1),
        'relation': rel,
        'direction': {'o': 'out', 'i': 'in', 'u': 'undirected'}[d],
        'layer': 'micro',
        'relation_note': note,
        'status': 'pending_id',
        'source_origin': 'generated',
        'review': 'tested',
    })
print('A 人工核对跨片边 %d  %s' % (len(edges), dict(collections.Counter(e['direction'] for e in edges))))

# ---------- B. 与现网 v12 其他领域的候选（名称/术语匹配）----------
n_b = 0
if os.path.exists(V12):
    v12 = json.load(open(V12, encoding='utf-8'))
    vn = v12['nodes'] if isinstance(v12, dict) else v12
    vbyid = {n['id']: n for n in vn}

    def lvl(n):
        return n.get('level') or n.get('layer')

    def domain_of(n):
        cur, hop = n, 0
        while cur and hop < 8:
            if lvl(cur) == 'domain':
                return cur.get('name') or cur.get('label') or ''
            cur = vbyid.get(cur.get('parent_id'))
            hop += 1
        return ''

    vmicro = []
    for n in vn:
        if lvl(n) != 'micro':
            continue
        dom = domain_of(n)
        if not dom or dom == '宏观金融':
            continue
        nm = n.get('name') or n.get('label') or ''
        if not nm:
            continue
        vmicro.append((n['id'], nm, dom, set((n.get('tags') or {}).get('keywords') or []),
                       n.get('parent_id')))

    frag = json.load(open(os.path.join(OUT, 'frag_ch5-7.json'), encoding='utf-8'))
    srcs = [n for n in frag['nodes'] if n['level'] == 'micro']
    for s in srcs:
        skw = set((s.get('tags') or {}).get('keywords') or [])
        base = s['name'].split(' (')[0].split('（')[0].strip()
        cand = []
        for vid, nm, dom, kw, pid in vmicro:
            vbase = nm.split(' (')[0].split('（')[0].strip()
            inter = skw & kw
            score = (3 if vbase == base else 0) + len(inter)
            if score >= 2 or vbase == base:
                cand.append((score, vid, nm, dom, pid, sorted(inter)))
        cand.sort(key=lambda x: -x[0])
        for score, vid, nm, dom, pid, inter in cand[:2]:
            par = vbyid.get(pid) or {}
            edges.append({
                'source': s['id'],
                'target_name': nm,
                'target_meso': par.get('name') or par.get('label') or '',
                'target_domain': dom,
                'target_scope': '现网 v12 %s（另一张图，需按名匹配补 id）' % dom,
                'relation': '',
                'direction': 'undecided',
                'layer': 'micro',
                'relation_note': ('同名词条，需人工确认是否合并' if score >= 3
                                  else '共有术语：' + '、'.join(inter[:3])),
                'match_score': score,
                'status': 'pending_id',
                'source_origin': 'generated',
                'review': 'untested',
            })
            n_b += 1
    print('B 现网候选 %d  %s' % (n_b, dict(collections.Counter(
        e['target_domain'] for e in edges if e['direction'] == 'undecided'))))

doc = {
    'graph_id': 'v13_macro_finance',
    'title': '第 5-7 章片段待合并的跨片横向边',
    'status': 'pending_id',
    'note': ('A 段（review=tested，direction 为 out/in/undirected）是逐条核对过的跨片边，'
             'source 恒为片内节点、target_name 为片外节点的实际名称，方向语义见 direction；'
             '两端都有权威编号，主控可按名匹配后直接建边。'
             'B 段（review=untested，direction 为 undecided）是与现网 v12 其他领域的名称/术语匹配候选，'
             'relation 一律留空，须人工判定后再建边，切勿按名称直接合并。'
             '注意：标准件 galaxy_v13.json 中原本存在的 304 条跨章边已全部剔除——'
             '经逐条检查，其中 280 条是把各章知识点机械挂到第 1 章基础概念上的「应用」边，'
             '语义不成立（例如「国内生产总值 应用 责任风险」），不能作为合并依据。'),
    'count': len(edges),
    'count_tested': sum(1 for e in edges if e['review'] == 'tested'),
    'edges': edges,
}

p = os.path.join(OUT, 'frag_ch5-7.cross.json')
json.dump(doc, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('written %s  %d 条（已核对 %d）' % (p, len(edges), doc['count_tested']))
print('覆盖源点 %d/420' % len({e['source'] for e in edges}))
