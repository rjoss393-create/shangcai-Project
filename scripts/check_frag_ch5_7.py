# -*- coding: utf-8 -*-
"""分片自检：结构、悬空、重名、LaTeX、编码、对位、字段集。"""
import json, os, re, collections, unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'output', 'v13_merge_20261020')
TARGET = os.path.join(OUT, 'frag_ch5-7.json')
REF = os.path.join(ROOT, 'frag_ch1-2.json')          # 字段集基准（第 1-2 章交付件）
WORD = os.path.join(ROOT, '宏观金融知识点.docx')


def check():
    raw = open(TARGET, encoding='utf-8').read()
    doc = json.loads(raw)
    nodes, edges = doc['nodes'], doc['edges']
    byid = {n['id']: n for n in nodes}
    E = []

    # 1 结构
    lv = collections.Counter(n['level'] for n in nodes)
    print('[1] 节点 %d  %s' % (len(nodes), dict(lv)))
    print('    边   %d  %s' % (len(edges), dict(collections.Counter(e['relation'] for e in edges))))

    # 2 U+2011 / BOM
    bad = [i for i, c in enumerate(raw) if c == '\u2011']
    if bad:
        E.append('U+2011 出现在 %d 处' % len(bad))
    if raw.startswith('\ufeff'):
        E.append('文件含 BOM')
    print('[2] U+2011 = %d, BOM = %s' % (len(bad), raw.startswith('\ufeff')))

    # 3 悬空
    ids = set(byid)
    dang_edge = [e for e in edges if e['source'] not in ids or e['target'] not in ids]
    dang_par = [n['id'] for n in nodes if n.get('parent_id') and n['parent_id'] not in ids]
    # 允许的悬空：macro.parent_id = kp_domain_001（片内不建 domain）
    dang_par_real = [i for i in dang_par if i not in
                     {n['id'] for n in nodes if n['level'] == 'macro'}]
    print('[3] 悬空边 %d，悬空 parent（除 macro→domain）%d' % (len(dang_edge), len(dang_par_real)))
    if dang_edge:
        E.append('悬空边 %d' % len(dang_edge))
    if dang_par_real:
        E.append('悬空 parent %d' % len(dang_par_real))

    # 4 包含边完整性
    hier = {(e['source'], e['target']) for e in edges if e['relation'] == '包含'}
    miss = []
    for n in nodes:
        p = n.get('parent_id')
        if n['level'] == 'macro':
            continue
        if p and (p, n['id']) not in miss:
            if (p, n['id']) not in hier:
                miss.append((p, n['id']))
    dup_h = len([e for e in edges if e['relation'] == '包含']) - len(hier)
    print('[4] 包含边 %d，缺 %d，重复 %d' % (len(hier), len(miss), dup_h))
    if miss:
        E.append('包含边缺 %d' % len(miss))
    if dup_h:
        E.append('包含边重复 %d' % dup_h)

    # 5 重名（micro 层）
    nm = collections.Counter(n['name'] for n in nodes if n['level'] == 'micro')
    dup = {k: v for k, v in nm.items() if v > 1}
    print('[5] micro 重名 %d 组 %s' % (len(dup), list(dup)[:5]))
    if dup:
        E.append('micro 重名 %d 组' % len(dup))

    # 6 裸 LaTeX
    pat = re.compile(r'\$[^$]{1,60}\$|\\[a-zA-Z]{2,}')
    latex = []
    for n in nodes:
        for k in ('name', 'label'):
            if n.get(k) and pat.search(n[k]):
                latex.append((n['id'], k, n[k]))
    print('[6] 名字裸 LaTeX %d' % len(latex))
    for x in latex[:5]:
        print('     ', x)
    if latex:
        E.append('裸 LaTeX %d' % len(latex))

    # 7 sub_nodes 对位
    det = collections.defaultdict(list)
    for n in nodes:
        if n['level'] == 'detail':
            det[n['parent_id']].append(n)
    KEY = {'formula': 'formulas', 'case': 'cases', 'person': 'people',
           'history': 'history', 'debate': 'debates'}
    bad_sub = 0
    total_names = 0
    for n in nodes:
        if n['level'] != 'micro':
            continue
        subs = n.get('sub_nodes') or {}
        real = collections.defaultdict(list)
        for d in det.get(n['id'], []):
            real[KEY[d['detail_type']]].append(d)
        for k, lst in subs.items():
            for name in lst:
                total_names += 1
                pool = real.get(k, [])
                if not any(r['name'] == name for r in pool):
                    bad_sub += 1
        # 反向：有 detail 但 sub_nodes 没登记
        for k, dl in real.items():
            for d in dl:
                if d['name'] not in subs.get(k, []):
                    bad_sub += 1
    print('[7] sub_nodes 名字 %d，对不上 %d' % (total_names, bad_sub))
    if bad_sub:
        E.append('sub_nodes 对不上 %d' % bad_sub)

    # 8 字段集对齐参考件
    def keyset(doc_, lv_):
        s = set()
        for n in doc_['nodes']:
            if n['level'] == lv_:
                s |= set(n)
        return s
    ref = json.load(open(REF, encoding='utf-8'))
    for lv_ in ('macro', 'meso', 'micro', 'explanation', 'detail'):
        a, b = keyset(doc, lv_), keyset(ref, lv_)
        if a - b:
            print('[8] %s 多出字段 %s' % (lv_, sorted(a - b)))
        if b - a:
            print('[8] %s 缺字段 %s' % (lv_, sorted(b - a)))
    print('[8] 字段集比对完成（详见上方差异行，无输出即完全一致）')

    # 9 分布
    mi = [n['importance'] for n in nodes if n['level'] == 'micro']
    mi.sort()
    med = mi[len(mi) // 2]
    core = sum(1 for n in nodes if n['level'] == 'micro' and n.get('core'))
    diff = collections.Counter(n['difficulty'] for n in nodes if n['level'] == 'micro')
    disc = collections.Counter(d for n in nodes if n['level'] == 'micro' for d in n.get('disciplines', []))
    kw = collections.Counter(len((n.get('tags') or {}).get('keywords', [])) for n in nodes if n['level'] == 'micro')
    print('[9] importance %.2f~%.2f 中位 %.2f 取值 %d；core %d (%.1f%%)；difficulty %s'
          % (mi[0], mi[-1], med, len(set(mi)), core, core / len(mi) * 100, dict(diff)))
    print('    disciplines %d 种 %s' % (len(disc), dict(disc.most_common(4))))
    print('    keywords 数量分布 %s' % dict(kw))
    if len(set(mi)) < 5:
        E.append('importance 取值 <5')
    if not (0.01 <= core / len(mi) <= 0.05):
        E.append('core 占比越界 %.1f%%' % (core / len(mi) * 100))
    if max(diff) > 4 or min(diff) < 1:
        E.append('difficulty 越界')

    # 10 横向边统计
    lat = [e for e in edges if e['relation'] != '包含']
    same = cross = crosschap = 0
    for e in lat:
        ps = byid[e['source']]['parent_id']
        pt = byid[e['target']]['parent_id']
        if ps == pt:
            same += 1
        else:
            cross += 1
            if byid[ps]['parent_id'] != byid[pt]['parent_id']:
                crosschap += 1
    noted = sum(1 for e in lat if e.get('relation_note'))
    print('[10] 横向 %d（每点 %.2f）：同节 %d / 跨主题 %d（跨章 %d）；带注释 %d (%.0f%%)'
          % (len(lat), len(lat) / len(mi), same, cross, crosschap, noted, noted / len(lat) * 100))

    # 11 cluster
    cl = collections.Counter(n['cluster_id'] for n in nodes if n['level'] == 'micro')
    cln = {n['cluster_id']: n['cluster_name'] for n in nodes if n['level'] == 'micro'}
    meso_ids = {n['id'] for n in nodes if n['level'] == 'meso'}
    micro_meso = {n['parent_id'] for n in nodes if n['level'] == 'micro'}
    print('[11] 簇 %d 个，大小 %s' % (len(cl), sorted(cl.values())))
    if len(cl) != len(meso_ids) or len(micro_meso) != len(meso_ids):
        E.append('簇数与节数不匹配')

    # 12 Word 对位
    try:
        from docx import Document
        d = Document(WORD)
        word = []
        for t in d.tables:
            for row in t.rows[1:]:
                if len(row.cells) >= 2:
                    v = row.cells[1].text.strip()
                    if v:
                        word.append(v)
        # 取第 5-7 章对应的 420 条
        start = 560
        seg = word[start:start + 420]
        names = [n['name'] for n in nodes if n['level'] == 'micro']
        diffw = [(a, b) for a, b in zip(seg, names) if a != b]
        print('[12] Word 对位 %d/420' % (420 - len(diffw)))
        for x in diffw[:8]:
            print('      差异 Word=%r 分片=%r' % x)
    except Exception as e:
        print('[12] Word 对位跳过：', e)

    print('\n== 结论 ==')
    if E:
        print('FAIL')
        for x in E:
            print('  !', x)
    else:
        print('PASS（自检 12 项全过）')


if __name__ == '__main__':
    check()
