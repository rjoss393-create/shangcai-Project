"""给「没有封面」的教材从豆瓣抓真实封面（补缺工具，按需手动跑）

当前状态（2026-09-24）
--------------------
4 本缺封面的书**已全部补齐**，`js/main.js` 里对应的 4 处 `cover: ''` 已改成
`BOOK_COVER_DIR + 'tb-<slug>.jpg'`（书号 4 / 15 / 19 / 23）。本脚本与下面的
COVERS 字典保留：一是备查「这几张封面是从哪来的、用的哪个版次」，二是以后
再进新书、又抽不出封面时照这个套路补。

背景
----
`scripts/import_textbook_covers.py` 是从根目录「书/」里的 PDF/EPUB 里**抽**封面：
扫描件第 1 页即封面能用；排版电子书只有书名页、没有封面美术 → 抽不出来。
抽不出来的那几本在 `前端/SUFE-Knowledge-Galaxy/js/main.js` 的 BOOKS 里显式写成 `cover: ''`
（**空串表示「这本就是没有」，自动补 `NN.jpg` 的逻辑只在 `cover === undefined` 时生效**）。

本脚本给这些书补上真实封面：
    豆瓣 `subject_suggest` 接口查书 → 取封面 CDN 大图（`/view/subject/s/xxx.jpg` 换成 `/l/`）
    → 缩到 480 宽、JPEG q85（与 `import_textbook_covers.py` 的 TARGET_W / 质量一致）
    → 落成 `data/media/books/tb-<slug>.jpg`

⚠️ 两个坑
1. 豆瓣图片必须带 **UA + Referer(book.douban.com)**，否则 CDN 返回 418。
2. 豆瓣的**原版无封面图**时会返回占位 gif（`asset.doubanio.com/cuphead/.../book-default-lpic.gif`），
   脚本会识别并报错 —— 这种情况要换一个版次（例如 Freeman 1984 只有 2010 剑桥重印版有图）。

用法
----
    E:/python/python.exe scripts/fetch_book_covers.py            # 下载
    E:/python/python.exe scripts/fetch_book_covers.py --check     # 只检查封面 URL 是否可用
"""
import argparse
import io
import os
import sys
import urllib.request

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "data", "media", "books")
TARGET_W = 480
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

# slug -> (豆瓣 subject id, 封面大图 URL, 说明)
COVERS = {
    "mokyr-2002": (
        "2778013",
        "https://img2.doubanio.com/view/subject/l/public/s14315841.jpg",
        "The Gifts of Athena (Princeton, 2002) — 与 PDF 版次一致",
    ),
    "freeman-1984": (
        "6369051",
        "https://img3.doubanio.com/view/subject/l/public/s29721632.jpg",
        "Strategic Management: A Stakeholder Approach — 用 2010 剑桥重印版封面"
        "（1984 Pitman 原版在豆瓣没有封面图）",
    ),
    "depamphilis-ma": (
        "27664850",
        "https://img3.doubanio.com/view/subject/l/public/s29665263.jpg",
        "Mergers, Acquisitions, and Other Restructuring Activities 第 7 版"
        "（2013）— 与 PDF 版次一致（PDF 扉页写 SEVENTH EDITION）",
    ),
    "nagel-ml-asset-pricing": (
        "35314400",
        "https://img2.doubanio.com/view/subject/l/public/s33794561.jpg",
        "Machine Learning in Asset Pricing (Princeton, 2021) — 与 PDF 版次一致",
    ),
}

PLACEHOLDER = "book-default-lpic.gif"


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Referer": "https://book.douban.com/",
        "Accept": "image/avif,image/webp,image/jpeg,image/png,*/*",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只检查 URL 可用性，不写文件")
    args = ap.parse_args()

    if not args.check:
        os.makedirs(OUT_DIR, exist_ok=True)

    ok = fail = 0
    for slug, (sid, url, note) in COVERS.items():
        print(f"\n=== {slug}  (豆瓣 id={sid})")
        print(f"    说明：{note}")
        print(f"    URL ：{url}")
        try:
            raw = fetch(url)
        except Exception as e:
            print("    ✗ 下载失败：", e)
            fail += 1
            continue
        if PLACEHOLDER in url or len(raw) < 4096:
            print(f"    ✗ 拿到的是占位图/太小（{len(raw)} 字节），需要换版次")
            fail += 1
            continue

        img = Image.open(io.BytesIO(raw)).convert("RGB")
        w, h = img.size
        if w != TARGET_W:
            img = img.resize((TARGET_W, max(1, round(h * TARGET_W / w))), Image.LANCZOS)
        dst = os.path.join(OUT_DIR, f"tb-{slug}.jpg")
        print(f"    ✓ 原图 {w}x{h} → {img.size[0]}x{img.size[1]}  {len(raw)} 字节")
        if args.check:
            ok += 1
            continue
        img.save(dst, "JPEG", quality=85, optimize=True)
        print(f"    写出 {os.path.relpath(dst, ROOT)}  {os.path.getsize(dst)} 字节")
        ok += 1

    print(f"\n成功 {ok} / 失败 {fail}")
    if fail and not args.check:
        print("⚠️ 有失败项：要么换版次（换 URL），要么该书确实找不到可用封面。")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
