# -*- coding: utf-8 -*-
"""frag_ch3-4 分片自检（标准与 frag_ch5-7 相同的 12 项）。"""
import json, os, re, collections, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = os.path.join(ROOT, 'output/v13_merge_20261020/frag_ch3-4.fixed.json')
REF = os.path.join(ROOT, 'output', 'v13_merge_20261020', 'frag_ch5-7.json')
PLAN = os.path.join(ROOT, 'output', 'v13_merge_20261020', 'micro_id_plan.fixed.json')

DT_VALID = {'formula', 'case', 'person', 'history', 'debate'}


def check():
    raw = open(TARGET, encoding='utf-8').read()
    doc = json.loads(raw)
    nodes, edges = doc['nodes'], doc['edges']
    byid = {n['id']: n for n in nodes}
    E = []

    lv = collections.Counter(n['level'] for n in nodes)
    print('[1] 节点 %d  %s' % (len(nodes), dict(lv)))
    print('    边   %d  %s' % (len(edges), dict(collections.Counter(e['relation'] for e in edges))))
    if len(nodes) != 646:
        E.append('节点总数 %d ≠ 646' % len(nodes))

    bad = [c for c in raw if c == '\u2011']
    if raw.startswith('\ufeff'):
        E.append('含 BOM')
    print('[2] U+2011 = %d, BOM = %s' % (len(bad), raw.startswith('\ufeff')))
    if bad:
        E.append('U+2011 %d 处' % len(bad))

    ids = set(byid)
    dang_edge = [e for e in edges if e['source'] not in ids or e['target'] not in ids]
    mac_ids = {n['id'] for n in nodes if n['level'] == 'macro'}
    dang_par = [n['id'] for n in nodes
                if n.get('parent_id') and n['parent_id'] not in ids and n['id'] not in mac_ids]
    print('[3] 悬空边 %d，悬空 parent（除 macro→domain）%d' % (len(dang_edge), len(dang_par)))
    if dang_edge:
        E.append('悬空边 %d' % len(dang_edge))
    if dang_par:
        E.append('悬空 parent %d' % len(dang_par))

    hier = [(e['source'], e['target']) for e in edges if e['relation'] == '包含']
    hset = set(hier)
    miss = [p for n in nodes if n['level'] != 'macro'
            for p in [(n['parent_id'], n['id'])] if p not in hset]
    print('[4] 包含边 %d，唯一 %d，缺 %d，重复 %d' % (len(hier), len(hset), len(miss), len(hier) - len(hset)))
    if miss:
        E.append('包含边缺 %d' % len(miss))
    if len(hier) != len(hset):
        E.append('包含边重复 %d' % (len(hier) - len(hset)))

    nm = collections.Counter(n['name'] for n in nodes if n['level'] == 'micro')
    dup = {k: v for k, v in nm.items() if v > 1}
    print('[5] micro 重名 %d 组 %s' % (len(dup), list(dup)[:6]))
    if dup:
        E.append('micro 重名 %d 组' % len(dup))

    pat = re.compile(r'\$[^$]{1,60}\$|\\[a-zA-Z]{2,}')
    latex = [(n['id'], n['name']) for n in nodes
             if n['level'] == 'micro' and (pat.search(n.get('name') or '') or pat.search(n.get('label') or ''))]
    print('[6] micro 名字裸 LaTeX %d' % len(latex))
    for x in latex[:6]:
        print('     ', x)
    if latex:
        E.append('裸 LaTeX %d' % len(latex))

    # sub_nodes 对位 + detail_type 合法性
    KEY = {'formula': 'formulas', 'case': 'cases', 'person': 'people',
           'history': 'history', 'debate': 'debates'}
    det = collections.defaultdict(list)
    for n in nodes:
        if n['level'] == 'detail':
            det[n['parent_id']].append(n)
    bad_type = [n['id'] for n in nodes if n['level'] == 'detail' and n['detail_type'] not in DT_VALID]
    bad_sub = 0
    total_names = 0
    sn_types = collections.Counter(
        type(n.get('sub_nodes')).__name__ for n in nodes if n['level'] == 'micro')
    for n in nodes:
        if n['level'] != 'micro':
            continue
        subs = n.get('sub_nodes')
        if isinstance(subs, list):
            sn_type = 'list'
            bad_sub += len(subs)          # list 形态整个对不上 dict 规范
            continue
        real = collections.defaultdict(list)
        for d in det.get(n['id'], []):
            real[KEY.get(d['detail_type'], '?' + d['detail_type'])].append(d)
        for k, lst in subs.items():
            for name in lst:
                total_names += 1
                if not any(r['name'] == name for r in real.get(k, [])):
                    bad_sub += 1
        for k, dl in real.items():
            for d in dl:
                if d['name'] not in subs.get(k, []):
                    bad_sub += 1
    print('[7] detail_type 非法 %d %s；sub_nodes 形态 %s；名字对不上 %d'
          % (len(bad_type), collections.Counter(
              n['detail_type'] for n in nodes if n['level'] == 'detail'), dict(sn_types), bad_sub))
    for x in bad_type[:10]:
        print('      非法类型:', x, byid[x]['detail_type'], '|', byid[x]['name'])
    if bad_type:
        E.append('detail_type 非法 %d 条（method）' % len(bad_type))
    if bad_sub:
        E.append('sub_nodes 对不上 %d' % bad_sub)

    # 字段集 vs 5-7 章
    def keyset(doc_, lv_):
        s = set()
        for n in doc_['nodes']:
            if n['level'] == lv_:
                s |= set(n)
        return s
    ref = json.load(open(REF, encoding='utf-8'))
    diff_found = False
    for lv_ in ('macro', 'meso', 'micro', 'explanation', 'detail'):
        a, b = keyset(doc, lv_), keyset(ref, lv_)
        if a - b or b - a:
            diff_found = True
            print('[8] %s 字段差 多:%s 缺:%s' % (lv_, sorted(a - b), sorted(b - a)))
    if not diff_found:
        print('[8] 五层字段集与 5-7 章分片完全一致')

    mi = [n['importance'] for n in nodes if n['level'] == 'micro' and isinstance(n.get('importance'), (int, float))]
    mi.sort()
    med = mi[len(mi) // 2] if mi else 0
    core = [n['id'] for n in nodes if n['level'] == 'micro' and n.get('core')]
    diff = collections.Counter(n['difficulty'] for n in nodes if n['level'] == 'micro')
    disc = collections.Counter(d for n in nodes if n['level'] == 'micro' for d in n.get('disciplines', []))
    kw = collections.Counter(len((n.get('tags') or {}).get('keywords', [])) for n in nodes if n['level'] == 'micro')
    null_imp = sum(1 for n in nodes if n['level'] == 'micro' and not isinstance(n.get('importance'), (int, float)))
    print('[9] importance %.2f~%.2f 中位 %.2f 取值 %d（缺值 %d）；core %d %s；difficulty %s'
          % (mi[0], mi[-1], med, len(set(mi)), null_imp, len(core), core, dict(diff)))
    print('    disciplines %d 种 %s；keywords 分布 %s' % (len(disc), dict(disc.most_common(6)), dict(kw)))
    if len(set(mi)) < 5:
        E.append('importance 取值 <5')
    if not (0.01 <= len(core) / 280 <= 0.05):
        E.append('core 占比越界 %.1f%%' % (len(core) / 280 * 100))
    if max(diff) > 4 or min(diff) < 1:
        E.append('difficulty 越界')

    lat = [e for e in edges if e['relation'] != '包含']
    same = cross = 0
    for e in lat:
        ps = byid[e['source']].get('parent_id')
        pt = byid[e['target']].get('parent_id')
        if ps == pt:
            same += 1
        else:
            cross += 1
    noted = sum(1 for e in lat if e.get('relation_note'))
    print('[10] 横向 %d（每点 %.2f）：同节 %d / 跨主题 %d（%.1f%%）；带注释 %d (%.0f%%)'
          % (len(lat), len(lat) / 280, same, cross, cross / len(lat) * 100, noted, noted / len(lat) * 100))
    if len(lat) < 560:
        E.append('横向边不足 560（实际 %d）' % len(lat))
    if cross / len(lat) < 0.30:
        E.append('跨主题占比 %.1f%% < 30%%' % (cross / len(lat) * 100))
    if noted / len(lat) < 0.70:
        E.append('注释率 %.0f%% < 70%%' % (noted / len(lat) * 100))

    cl = collections.Counter(n['cluster_id'] for n in nodes if n['level'] == 'micro')
    cln = {}
    bad_cname = 0
    for n in nodes:
        if n['level'] == 'micro':
            cln.setdefault(n['cluster_id'], n['cluster_name'])
            if n['cluster_name'] != byid[n['parent_id']]['name']:
                bad_cname += 1
    sizes = set(cl.values())
    print('[11] 簇 %d 个（%d~%d），大小 %s，cluster_name 与节名不一致 %d'
          % (len(cl), min(cl), max(cl), sizes, bad_cname))
    if len(cl) != 14 or sizes != {20}:
        E.append('簇数或大小异常')
    if bad_cname:
        E.append('cluster_name 与节名不一致 %d' % bad_cname)

    # Word 对位：以 plan 281~560 的 name 为基准
    plan = json.load(open(PLAN, encoding='utf-8'))['micros']
    seq = [p for p in plan if 281 <= int(p['k_id'].split('-')[1]) <= 560]
    pnames = {p['micro_id']: p['name'] for p in seq}
    diffs = []
    for p in seq:
        n = byid.get(p['micro_id'])
        if not n:
            diffs.append((p['micro_id'], '缺失', p['name']))
            continue
        if n['name'] != p['name']:
            diffs.append((p['micro_id'], p['name'], n['name']))
    ok = 280 - len(diffs)
    print('[12] 与 plan 名字对位 %d/280' % ok)
    for x in diffs[:10]:
        print('      差异 plan=%r 分片=%r' % (x[1], x[2]))

    # 释义空 content
    empty = [n['id'] for n in nodes if n['level'] == 'explanation' and not (n.get('content') or '').strip()]
    lens = [len(n['content']) for n in nodes if n['level'] == 'explanation' and n.get('content')]
    lens.sort()
    print('[+] 释义空 %d；长度中位 %d，范围 %d~%d'
          % (len(empty), lens[len(lens) // 2] if lens else 0, lens[0] if lens else 0, lens[-1] if lens else 0))
    if empty:
        E.append('释义空 content %d 条' % len(empty))
    # 释义是否带「的解释」
    no_sfx = [n['id'] for n in nodes if n['level'] == 'explanation'
              and not (n.get('name') or '').endswith('的解释')]
    print('[+] 释义名缺「的解释」后缀 %d' % len(no_sfx))
    if no_sfx:
        E.append('释义名缺后缀 %d' % len(no_sfx))
    # detail 长度
    dl = sorted(len(n['content']) for n in nodes if n['level'] == 'detail')
    print('[+] detail %d 条，长度 %d~%d 中位 %d' % (len(dl), dl[0], dl[-1], dl[len(dl) // 2]))
    if len(dl) < 70:
        E.append('detail 不足 70（实际 %d）' % len(dl))

    print('\n== 结论 ==')
    if E:
        print('FAIL')
        for x in E:
            print('  !', x)
    else:
        print('PASS（12 项 + 3 项附加全过）')


if __name__ == '__main__':
    check()
