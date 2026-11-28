# -*- coding: utf-8 -*-
"""三大期刊论文入库 · 本地验证脚本（外包自验用）

用法（与本清单、pdf/ 文件夹放在同一目录）：
    python verify_papers.py papers_JF.json
    python verify_papers.py papers_JFE.json
    python verify_papers.py papers_RFS.json

只依赖 Python 标准库（3.8+），零第三方依赖，禁止修改本脚本。
全部检查通过输出末行 PASS；任何 [FAIL] 都要改到 PASS 再交付。
"""
import json, os, re, sys, io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

MIN_COUNT = {'JF': 30, 'JFE': 120, 'RFS': 25}      # 数量下限（不足只警告）
NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9]*(_[A-Za-z0-9]+)*_(JF|JFE|RFS)\.pdf$')
REQUIRED = ['title', 'authors', 'year', 'volume', 'issue', 'pages', 'tags', 'pdf_file']
HAS_CN = re.compile(r'[\u4e00-\u9fff]')

def fail(msg):
    print('  [FAIL] %s' % msg)
    return 1

def warn(msg):
    print('  [WARN] %s' % msg)
    return 0

def main():
    errors = 0
    if len(sys.argv) != 2:
        print('用法: python verify_papers.py papers_<期刊>.json')
        return 2
    path = sys.argv[1]
    base = os.path.dirname(os.path.abspath(path))

    # 1. JSON 可解析
    try:
        data = json.load(open(path, encoding='utf-8-sig'))
        print('[OK] JSON 解析成功：%s' % os.path.basename(path))
    except Exception as e:
        print('[FAIL] JSON 解析失败: %s' % e)
        return 1
    errors += fail('') if False else 0

    # 2. 顶层结构
    journal = data.get('journal')
    if journal not in ('JF', 'JFE', 'RFS'):
        errors += fail('顶层 journal 字段必须是 JF/JFE/RFS，现在是 %r' % journal)
    papers = data.get('papers')
    if not isinstance(papers, list) or not papers:
        errors += fail('顶层 papers 必须是非空数组')
        return 1
    print('[OK] 期刊=%s，条目 %d 篇' % (journal, len(papers)))
    if len(papers) < MIN_COUNT.get(journal, 0):
        errors += warn('条目数 %d 低于该刊预期下限 %d —— 确认是否漏篇（见任务说明 §5.5）'
                       % (len(papers), MIN_COUNT[journal]))

    # 3. 已有论文名单（防重名）
    exist_path = os.path.join(base, 'existing_paper_names.json')
    existing = set()
    if os.path.exists(exist_path):
        existing = set(json.load(open(exist_path, encoding='utf-8')))

    pdf_dir = os.path.join(base, 'pdf')
    if not os.path.isdir(pdf_dir):
        errors += fail('当前目录下找不到 pdf/ 文件夹')
        return 1
    disk = set(os.listdir(pdf_dir))

    seen_files, seen_titles = set(), set()
    for i, p in enumerate(papers, 1):
        tag = '第%d条' % i
        if not isinstance(p, dict):
            errors += fail('%s: 不是对象' % tag)
            continue
        # 必填字段
        for k in REQUIRED:
            if k not in p or p[k] in (None, ''):
                errors += fail('%s: 缺字段 %s' % (tag, k))
        if any(k not in p or p[k] in (None, '') for k in REQUIRED):
            continue
        # title
        if not isinstance(p['title'], str) or len(p['title']) < 5:
            errors += fail('%s: title 太短或非法: %r' % (tag, p['title']))
        tkey = re.sub(r'\s+', '', p['title'].lower())
        if tkey in seen_titles:
            errors += fail('%s: 标题与前面条目重复: %s' % (tag, p['title']))
        seen_titles.add(tkey)
        # authors / year / 卷期页
        if not isinstance(p['authors'], str) or len(p['authors']) < 3:
            errors += fail('%s: authors 非法: %r' % (tag, p['authors']))
        if not isinstance(p['year'], int) or not (2000 <= p['year'] <= 2027):
            errors += fail('%s: year 必须是 2000~2027 的整数: %r' % (tag, p['year']))
        for k in ('volume', 'issue', 'pages'):
            if not isinstance(p[k], str):
                errors += fail('%s: %s 必须是字符串（引号包起来），现在是 %r' % (tag, k, p[k]))
        # tags
        tg = p['tags']
        if not isinstance(tg, list) or not (3 <= len(tg) <= 5):
            errors += fail('%s: tags 必须 3~5 个关键词，现在是 %d 个' % (tag, len(tg) if isinstance(tg, list) else -1))
        elif not all(isinstance(x, str) and HAS_CN.search(x) for x in tg):
            errors += fail('%s: tags 必须是中文关键词: %r' % (tag, tg))
        # pdf_file
        fn = p['pdf_file']
        if not isinstance(fn, str) or ' ' in fn or not NAME_RE.match(fn):
            errors += fail('%s: pdf_file 命名不规范: %r（要 作者_年份_关键词_期刊.pdf，纯 ASCII 下划线）' % (tag, fn))
            continue
        if fn.rsplit('_', 1)[-1].split('.')[0] != journal:
            errors += fail('%s: pdf_file 期刊缩写与清单 journal(%s) 不一致: %r' % (tag, journal, fn))
        if fn in seen_files:
            errors += fail('%s: pdf_file 重复: %s' % (tag, fn))
        seen_files.add(fn)
        if fn in existing:
            errors += fail('%s: 文件名与系统已有论文重名: %s' % (tag, fn))
        # PDF 存在 + 真身
        fp = os.path.join(pdf_dir, fn)
        if not os.path.exists(fp):
            errors += fail('%s: pdf/%s 不存在（文件名逐字符核对）' % (tag, fn))
        elif os.path.getsize(fp) < 20 * 1024:
            errors += fail('%s: pdf/%s 小于 20KB，疑似不完整' % (tag, fn))
        else:
            with open(fp, 'rb') as f:
                head = f.read(5)
            if head != b'%PDF-':
                errors += fail('%s: pdf/%s 不是合法 PDF（文件头 %r）' % (tag, fn, head))
    # 反向核对：pdf/ 里有没有 json 没提到的文件
    extra = disk - seen_files - {'desktop.ini', 'Thumbs.db'}
    if extra:
        errors += warn('pdf/ 里存在 %d 个清单未引用的文件: %s%s'
                       % (len(extra), sorted(extra)[:3], ' ...' if len(extra) > 3 else ''))

    # excluded.txt 数量核对
    if os.path.exists(os.path.join(base, 'excluded.txt')):
        n_ex = sum(1 for l in open(os.path.join(base, 'excluded.txt'), encoding='utf-8-sig') if l.strip())
        print('[OK] excluded.txt 记录剔除 %d 篇（json %d + 剔除 %d，应与源 PDF 总数一致，交付时人工核对）'
              % (n_ex, len(papers), n_ex))

    print('-' * 56)
    if errors:
        print('结论: FAIL（%d 处，见上）—— 改完重跑，直到 PASS' % errors)
        return 1
    print('结论: PASS —— 全部检查通过。把本次输出存为 verify_result.txt 一并交付。')
    return 0

if __name__ == '__main__':
    sys.exit(main())
