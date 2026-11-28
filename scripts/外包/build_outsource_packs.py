# -*- coding: utf-8 -*-
"""生成三个期刊的外包任务包（zip）。
包内：源PDF/<期刊>/ + 任务说明.md + verify_papers.py + papers_<期刊>_template.json + existing_paper_names.json
"""
import json, os, shutil, zipfile, io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

ROOT = r'E:/上财项目'
SRC_TOP3 = ROOT + r'\金融学top3'
OUT = ROOT + r'\部署包\外包任务包_2026-10-24'
STAGE = r'E:\galaxy_probe\paper_pack_stage'
GUIDE = ROOT + r'\文档\外包\任务说明_三大期刊论文入库_2026-10-24.md'
VERIFY = ROOT + r'\scripts\外包\verify_papers.py'
PDFS = ROOT + r'\data\media\papers'

# 现有论文名单
existing = sorted(f for f in os.listdir(PDFS) if f.endswith('.pdf'))
json.dump(existing, open(ROOT + r'\scripts\外包\existing_paper_names.json', 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)
print('existing_paper_names.json: %d 篇' % len(existing))

# 各刊模板样例（取自现有清单的真实条目）
SAMPLES = {
    'JF': [
        {"title": "Putting the Price in Asset Pricing", "authors": "Cho, T., & Polk, C.",
         "year": 2024, "volume": "79", "issue": "6", "pages": "3943–3984", "cited": 0,
         "tags": ["资产定价", "异常价格", "现值恒等式"],
         "pdf_file": "Cho_Polk_2024_Putting_the_Price_in_Asset_Pricing_JF.pdf"},
        {"title": "The Virtue of Complexity in Return Prediction", "authors": "Kelly, B., Malamud, S., & Zhou, K.",
         "year": 2024, "volume": "79", "issue": "1", "pages": "459–503", "cited": 0,
         "tags": ["机器学习", "收益预测", "模型复杂性"],
         "pdf_file": "Kelly_Malamud_Zhou_2024_Virtue_of_Complexity_JF.pdf"},
    ],
    'JFE': [
        {"title": "Ripples into Waves: Trade Networks, Economic Activity, and Asset Prices",
         "authors": "Chang, J. (Jinfan), Du, H., Lou, D., & Polk, C.",
         "year": 2022, "volume": "145", "issue": "1", "pages": "217–238", "cited": 0,
         "tags": ["贸易网络", "主权CDS", "收益可预测性"],
         "pdf_file": "Chang_Du_Lou_Polk_2022_Ripples_into_Waves_JFE.pdf"},
        {"title": "Momentum Crashes", "authors": "Daniel, K., & Moskowitz, T.",
         "year": 2016, "volume": "122", "issue": "2", "pages": "221–254", "cited": 0,
         "tags": ["动量", "崩溃风险", " Conditional"],
         "pdf_file": "Daniel_Moskowitz_2016_Momentum_Crashes_JFE.pdf"},
    ],
    'RFS': [
        {"title": "Scale or Yield? A Present-Value Identity", "authors": "Cho, T., Kremens, L., Lee, D., & Polk, C.",
         "year": 2024, "volume": "37", "issue": "3", "pages": "950–988", "cited": 0,
         "tags": ["现值恒等式", "股息率", "资产定价"],
         "pdf_file": "Cho_Kremens_Lee_Polk_2024_Scale_or_Yield_RFS.pdf"},
        {"title": "Factor Momentum", "authors": "Arnott, R. D., Kalesnik, V., & Linnainmaa, J. T.",
         "year": 2023, "volume": "36", "issue": "8", "pages": "3034–3070", "cited": 0,
         "tags": ["因子动量", "因子 zoo", "收益预测"],
         "pdf_file": "Arnott_Kalesnik_Linnainmaa_2023_Factor_Momentum_RFS.pdf"},
    ],
}

PERIODS = {
    'JF':  [('1.February 2026', 5), ('2.April 2026', 8), ('3.June 2026', 7), ('4.August 2026', 9), ('5.October 2026', 6)],
    'JFE': [('1.January 2026', 9), ('2.February 2026', 15), ('3.March 2026', 7), ('4.April 2026', 9),
            ('5.May 2026', 6), ('6.June 2026', 10), ('7.July 2026', 9), ('8.August 2026', 7),
            ('9.September 2026', 18), ('10.October 2026', 14), ('11.November 2026', 21),
            ('12.In progress (December 2026)', 2)],
    'RFS': [('1.January', 2), ('2.February', 2), ('3.March', 3), ('4.April', 2), ('5.May', 1),
            ('6.June', 4), ('7.July', 7), ('8.August', 2), ('9.September', 4), ('10.October', 2),
            ('11.November', 2)],
}

shutil.rmtree(STAGE, ignore_errors=True)
os.makedirs(OUT, exist_ok=True)

for j in ('JF', 'JFE', 'RFS'):
    stage = os.path.join(STAGE, '任务包_%s' % j)
    os.makedirs(stage)
    # 1. 源 PDF（原样复制，保持期目录结构）
    src_dir = os.path.join(SRC_TOP3, j)
    shutil.copytree(src_dir, os.path.join(stage, '源PDF', j))
    # 2. 通用件
    shutil.copy(GUIDE, os.path.join(stage, '任务说明.md'))
    shutil.copy(VERIFY, os.path.join(stage, 'verify_papers.py'))
    shutil.copy(ROOT + r'\scripts\外包\existing_paper_names.json',
                os.path.join(stage, 'existing_paper_names.json'))
    # 3. 模板（含 _README 与两条真实样例）
    tmpl = {
        "_README": [
            "把本文件的 _README 删掉、papers 数组填满你的全部条目后，另存为 papers_%s.json。" % j,
            "字段要求详见 任务说明.md §2；填完跑 python verify_papers.py papers_%s.json" % j,
            "下面两条是系统里已有的真实条目，仅作格式示范——你的论文条目照这个样子写，",
            "但 pdf_file 千万不能与 existing_paper_names.json 里的重名。",
        ],
        "journal": j,
        "papers": SAMPLES[j],
    }
    json.dump(tmpl, open(os.path.join(stage, 'papers_%s_template.json' % j), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    # 4. 打 zip（PDF 已压缩，用 ZIP_STORED 快一些；说明/脚本用 DEFLATED）
    zpath = os.path.join(OUT, '外包任务包_%s_2026-10-24.zip' % j)
    with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_STORED) as z:
        for dirpath, dirnames, filenames in os.walk(stage):
            for f in sorted(filenames):
                fp = os.path.join(dirpath, f)
                arc = os.path.relpath(fp, stage).replace('\\', '/')
                z.write(fp, arc)
    n = sum(len(fs) for _, _, fs in os.walk(stage))
    print('%s: %d 个文件 -> %s (%.1f MB)'
          % (j, n, os.path.basename(zpath), os.path.getsize(zpath) / 1048576.0))

# 源 PDF 数量核对（与 说明 md §1 的表一致）
for j in ('JF', 'JFE', 'RFS'):
    total = 0
    for dirpath, _, files in os.walk(os.path.join(SRC_TOP3, j)):
        total += sum(1 for f in files if f.lower().endswith('.pdf'))
    print('%s 源 PDF 总数: %d' % (j, total))
shutil.rmtree(STAGE, ignore_errors=True)
print('staging 已清理')
