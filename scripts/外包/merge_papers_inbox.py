# -*- coding: utf-8 -*-
"""论文交付一键合入（收件箱模式）——给项目负责 人用。

用法（两种任选）：
  1. 双击项目根目录的 合入论文.bat        → 自动处理 收件箱/ 里所有交付 zip
  2. 把交付 zip 拖到 合入论文.bat 图标上  → 只处理拖进来的这一个

流程（每个 zip）：
  重跑外包的 verify_papers.py（FAIL 整包退回）
  → 幂等检查（已合入过的条目自动跳过）
  → PDF 拷入 data/media/papers/
  → main.js 论文清单追加（每次合入前自动备份）
  → zip 移入 收件箱/已合入/
完成后刷新浏览器（http://127.0.0.1:8000/index.html#paper）即可看到新论文。
"""
import json, os, re, sys, io, zipfile, shutil, tempfile, subprocess, datetime
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

ROOT = r'E:\上财项目'
INBOX = os.path.join(ROOT, '收件箱')
MAINJS = os.path.join(ROOT, '前端', 'SUFE-Knowledge-Galaxy', 'js', 'main.js')
PAPERS = os.path.join(ROOT, 'data', 'media', 'papers')
VERIFY = os.path.join(ROOT, 'scripts', '外包', 'verify_papers.py')
KEY = {'JF': 'jf', 'JFE': 'jfe', 'RFS': 'rfs'}
RE_PAPERS_JSON = re.compile(r'papers_(JF|JFE|RFS)\.json$', re.I)

def find_papers_json(base):
    for dirpath, dirnames, filenames in os.walk(base):
        for f in filenames:
            if RE_PAPERS_JSON.search(f):
                return os.path.join(dirpath, f)
    return None

def verify(base, json_name):
    r = subprocess.run([sys.executable, '-X', 'utf8', VERIFY, json_name],
                       cwd=base, capture_output=True, text=True)
    return '结论: PASS' in (r.stdout + r.stderr), r.stdout

def mainjs_has(pdf_file):
    return ("assets/papers/%s" % pdf_file) in open(MAINJS, encoding='utf-8').read()

def insert_into_mainjs(journal_key, new_entries):
    """往 main.js 对应期刊的 papers 数组尾部追加条目，返回备份路径。
    行级安全插入：先定位数组右括号，检查其前最后一个非空白字符，
    需要时补逗号——不依赖正则匹配结尾结构。"""
    s = open(MAINJS, encoding='utf-8').read()
    i = s.find(journal_key + ':')
    if i < 0:
        raise RuntimeError('main.js 里找不到期刊 %s' % journal_key)
    j = s.find('papers: [', i)
    k, depth, in_str = j + len('papers: [') - 1, 0, False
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
            elif c == ']' and (depth := depth - 1) == 0:
                break
        k += 1
    close = k  # papers 数组 ']' 的位置
    head = s[:close].rstrip()          # 数组内容（去掉 ] 前的空白）
    tail_ws = s[len(head):close]       # 被去掉的空白（保留原缩进风格）
    ind = re.search(r'\n(\s*)\]\s*$', s[:close] + ']')
    indent = ind.group(1) if ind else '        '
    if head[-1] == ',':
        s = head + '\n' + new_entries + ',\n' + indent + s[close:]
    elif head[-1] == '[':              # 空数组
        s = head + '\n' + new_entries + ',\n' + indent + s[close:]
    else:                              # 以 } 结尾：补逗号
        s = head + ',\n' + new_entries + ',\n' + indent + s[close:]
    bak = MAINJS + '.bak-' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    shutil.copy2(MAINJS, bak)
    open(MAINJS, 'w', encoding='utf-8', newline='\n').write(s)
    return bak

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

def process_zip(zpath):
    name = os.path.basename(zpath)
    print('=' * 60)
    print('处理:', name)
    work = tempfile.mkdtemp(prefix='paper_in_')
    try:
        zipfile.ZipFile(zpath).extractall(work)
        dirs = [os.path.join(work, d) for d in os.listdir(work) if os.path.isdir(os.path.join(work, d))]
        base = dirs[0] if len(dirs) == 1 else work
        jpath = find_papers_json(base)
        if not jpath:
            raise RuntimeError('包里找不到 papers_<期刊>.json')
        meta = json.load(open(jpath, encoding='utf-8-sig'))
        journal = meta['journal']
        ok, out = verify(base, os.path.basename(jpath))
        if not ok:
            raise RuntimeError('验证未通过（verify FAIL），整包退回\n' + out[-500:])
        print('  验证 PASS：%d 条' % len(meta['papers']))
        pdf_dir = os.path.join(base, 'pdf')
        copied, dup_file, already_in_list, entries = 0, [], [], []
        for p in meta['papers']:
            if mainjs_has(p['pdf_file']):
                already_in_list.append(p['pdf_file'])
                continue
            s, t = os.path.join(pdf_dir, p['pdf_file']), os.path.join(PAPERS, p['pdf_file'])
            if os.path.exists(t):
                dup_file.append(p['pdf_file'])
                continue
            if not dry_run_global:
                shutil.copy2(s, t)
            copied += 1
            entries.append(js_entry(p))
        if not entries:
            print('  全部 %d 条此前已合入，跳过' % len(already_in_list))
        else:
            print('  PDF 新拷 %d 篇；清单已在列表中跳过 %d 条；PDF 重名跳过 %d 个'
                  % (copied, len(already_in_list), len(dup_file)))
            if not dry_run_global:
                bak = insert_into_mainjs(KEY[journal], ',\n'.join(entries))
                print('  main.js 已更新（备份: %s）' % os.path.basename(bak))
        if not dry_run_global:
            dst = os.path.join(INBOX, '已合入', name)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.move(zpath, dst)
            print('  zip 已移入 收件箱/已合入/')
        return len(entries)
    except Exception as e:
        dst = os.path.join(INBOX, '被退回', name)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(zpath, dst)
        print('  ✗ 退回：%s' % str(e)[:300])
        print('  （zip 已移入 收件箱/被退回/，把退回原因转给外包同学）')
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)

dry_run_global = '--dry-run' in sys.argv
os.makedirs(INBOX, exist_ok=True)

if len(sys.argv) > 1 and sys.argv[1].lower().endswith('.zip'):
    zips = [sys.argv[1]]
else:
    zips = sorted(os.path.join(INBOX, f) for f in os.listdir(INBOX) if f.lower().endswith('.zip'))
    if not zips:
        # 兜底：收件箱为空时，直接捡项目根目录下的 交付*.zip（双击 bat 的常见场景）
        zips = sorted(os.path.join(ROOT, f) for f in os.listdir(ROOT)
                      if f.lower().endswith('.zip') and f.startswith('交付'))
        if zips:
            print('提示：收件箱为空，已在项目根目录找到 %d 个 交付*.zip，直接处理。' % len(zips))

if not zips:
    print('没找到待处理的 zip。把外包交来的 交付_*.zip 放到 E:\\上财项目\\ 根目录（或 收件箱\\）再运行。')
    sys.exit(0)

total = 0
for z in zips:
    if os.path.exists(z):
        total += process_zip(z)

print('=' * 60)
if dry_run_global:
    print('（dry-run 演练，未实际改动任何文件）')
print('本次共合入 %d 条新论文。' % total)
print('下一步：打开/刷新 http://127.0.0.1:8000/index.html#paper → 点对应期刊 → 新论文就在列表里。')
print('看不到就按 Ctrl+F5 强制刷新（清 JS 缓存）。')
