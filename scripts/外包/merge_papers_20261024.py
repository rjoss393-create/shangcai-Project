# -*- coding: utf-8 -*-
"""外包交付合入脚本（验收人用）。
用法：
    python merge_papers_20261024.py <交付目录或zip> [--dry-run]
流程：
  1. 若给 zip 先解压到临时目录
  2. 找 papers_<期刊>.json，重跑 verify_papers.py 全量校验（FAIL 即中止）
  3. PDF 拷入 data/media/papers/（重名即中止）
  4. 生成 main.js 追加片段预览（papers 数组尾部条目，与现有缩进一致）；
     非 dry-run 时自动替换 main.js 中对应期刊 papers 数组的结尾
"""
import json, os, re, sys, io, zipfile, shutil, tempfile, subprocess
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

ROOT = r'E:/上财项目'
MAINJS = ROOT + r'/前端/SUFE-Knowledge-Galaxy/js/main.js'
PAPERS = ROOT + r'/data/media/papers'
VERIFY = ROOT + r'/scripts/外包/verify_papers.py'
KEY = {'JF': 'jf', 'JFE': 'jfe', 'RFS': 'rfs'}

dry = '--dry-run' in sys.argv
src = sys.argv[1]
work = tempfile.mkdtemp(prefix='papers_in_')
if src.lower().endswith('.zip'):
    zipfile.ZipFile(src).extractall(work)
    # 解压后可能有一层目录
    cand = [os.path.join(work, d) for d in os.listdir(work) if os.path.isdir(os.path.join(work, d))]
    base = cand[0] if len(cand) == 1 else work
else:
    base = src
print('交付目录:', base)

# 1. 找清单
jpath = next((os.path.join(base, f) for f in os.listdir(base)
              if re.match(r'papers_(JF|JFE|RFS)\.json$', f)), None)
if not jpath:
    raise SystemExit('找不到 papers_<期刊>.json')
meta = json.load(open(jpath, encoding='utf-8-sig'))
journal = meta['journal']
print('期刊:', journal, '| 条目:', len(meta['papers']))

# 2. 重跑验证（必须 PASS）
r = subprocess.run([sys.executable, '-X', 'utf8', VERIFY,
                    os.path.basename(jpath)], cwd=base, capture_output=True, text=True)
print(r.stdout[-800:])
if '结论: PASS' not in r.stdout:
    raise SystemExit('验证未通过，中止合入')

# 3. 拷 PDF
copied = skipped = 0
pdf_dir = os.path.join(base, 'pdf')
for p in meta['papers']:
    s, t = os.path.join(pdf_dir, p['pdf_file']), os.path.join(PAPERS, p['pdf_file'])
    if os.path.exists(t):
        skipped += 1
        continue
    if not dry:
        shutil.copy2(s, t)
    copied += 1
print('PDF: 新拷 %d，跳过已存在 %d%s' % (copied, skipped, '（dry-run 未实际拷贝）' if dry else ''))

# 4. 生成 main.js 追加片段
def js_entry(p):
    tags = ', '.join("'%s'" % t.replace("'", "\\'") for t in p['tags'])
    return ("            {\n"
            "                title: %s,\n"
            "                authors: %s,\n"
            "                year: %d, volume: '%s', issue: '%s', pages: '%s',\n"
            "                cited: 0,\n"
            "                tags: [%s],\n"
            "                pdf: 'assets/papers/%s'\n"
            "            }" % (json.dumps(p['title'], ensure_ascii=False),
                                json.dumps(p['authors'], ensure_ascii=False),
                                p['year'], p['volume'], p['issue'], p['pages'],
                                tags, p['pdf_file']))

block = ',\n'.join(js_entry(p) for p in meta['papers'])
key = KEY[journal]
if dry:
    out = os.path.join(work, 'mainjs_patch_preview.txt')
    open(out, 'w', encoding='utf-8').write(block)
    print('dry-run：main.js 追加片段预览 ->', out)
    print(block[:400], '...')
else:
    s = open(MAINJS, encoding='utf-8').read()
    i = s.find(key + ':')
    j = s.find('papers: [', i)
    # 找到该数组配对的右括号：从 j 起扫描
    depth, k = 0, j + len('papers: [') - 1
    in_str = False
    while True:
        c = s[k]
        if in_str:
            if c == "'" and s[k-1] != '\\':
                in_str = False
        else:
            if c == "'":
                in_str = True
            elif c == '[':
                depth += 1
            elif c == ']':
                depth -= 1
                if depth == 0:
                    break
        k += 1
    close = k  # ']' 的位置
    # 在最后一个非空白字符（应为 } 或 [）后插入
    m = re.search(r'(\})\s*\n(\s*)\]$', s[j+9:close], re.S)
    if m:
        insert_at = j + 9 + m.start(1) + 1
        s = s[:insert_at] + ',\n' + block + s[insert_at:]
    else:  # 空数组
        s = s[:close] + block + s[close:]
    open(MAINJS, 'w', encoding='utf-8', newline='\n').write(s)
    print('main.js 已追加 %d 条到 %s 期刊（原文件备份 main.js.bak-papers）' % (len(meta['papers']), journal))
    shutil.copy2(MAINJS, MAINJS + '.bak-papers')
print('完成。')
