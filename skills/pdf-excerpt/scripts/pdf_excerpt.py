#!/usr/bin/env python3
"""既存の PDF からページをそのまま抜き、読む所に印を付け、表紙と目次を付けて1本にまとめる。

新しい文書は作らない。原資料のページを等比で少し縮めて収め、上下の余白に
資料名・頁・出典を書く。印（黄色）は抜粋のときに付けたもので、原資料には無い。

使い方:
    python3 pdf_excerpt.py <設定.json> --sources <原本のフォルダ> --out <出力のフォルダ>
        [--public-only] [--fetch]
    python3 pdf_excerpt.py --grid <PDF> <ページ番号> <出力.png>

    --public-only  設定で "confidential": true の資料を除いた版を作る
    --fetch        原本がフォルダに無く、設定に url があれば取得して保存する
    --grid         スキャンのページに50ptごとの目盛りを重ねた画像を作る（印の矩形の座標を読むため）

設定の書き方は1つ上のフォルダの SKILL.md。PyMuPDF（pymupdf）が要る。
"""
import argparse
import json
import os
import sys
import unicodedata
import urllib.request

import pymupdf

YELLOW = (1.0, 0.90, 0.15)
GRAY = (0.35, 0.35, 0.35)
BLACK = (0, 0, 0)
BAND = 30  # 上下の帯の高さ（pt）
HIRAGINO = [
    ("/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc", "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc"),
]


def load_fonts(cfg):
    """本文用と見出し用のフォントを返す。設定の fonts、次に macOS のヒラギノ、無ければ内蔵の CJK。"""
    pairs = []
    f = cfg.get("fonts")
    if f:
        pairs.append((f.get("regular"), f.get("bold") or f.get("regular")))
    pairs += HIRAGINO
    for reg, bold in pairs:
        if reg and os.path.exists(reg) and os.path.exists(bold):
            try:
                return pymupdf.Font(fontfile=reg), pymupdf.Font(fontfile=bold)
            except Exception:
                continue
    cjk = pymupdf.Font("cjk")
    return cjk, cjk


def wrap(text, font, size, width):
    """幅に収まるよう1文字ずつ折る。英数字の語の途中では、できるだけ折らない。"""
    lines, cur, cur_w = [], "", 0.0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\n":
            lines.append(cur)
            cur, cur_w = "", 0.0
            i += 1
            continue
        # 英数字の語はまとめて扱う
        j = i + 1
        if ch.isascii() and not ch.isspace():
            while j < len(text) and text[j].isascii() and not text[j].isspace() and text[j] not in "/-":
                j += 1
        tok = text[i:j]
        w = font.text_length(tok, fontsize=size)
        if cur and cur_w + w > width:
            lines.append(cur)
            cur, cur_w = "", 0.0
            if tok.isspace():
                i = j
                continue
        if w > width and len(tok) > 1:  # 1語が幅を超えるときは1文字ずつ
            tok = ch
            j = i + 1
            w = font.text_length(tok, fontsize=size)
        cur += tok
        cur_w += w
        i = j
    if cur:
        lines.append(cur)
    return lines or [""]


def write(page, pos, text, font, size, color=BLACK):
    tw = pymupdf.TextWriter(page.rect)
    tw.append(pos, text, font=font, fontsize=size)
    tw.write_text(page, color=color)


def norm_chars(page):
    """ページの文字を、空白を除き NFKC でそろえて並べる。戻り値は (文字列, 各文字の (bbox, 行の bbox))。"""
    out, boxes = [], []
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            lb = pymupdf.Rect(line["bbox"])
            for span in line["spans"]:
                for ch in span["chars"]:
                    for c in unicodedata.normalize("NFKC", ch["c"]):
                        if c.isspace():
                            continue
                        out.append(c)
                        boxes.append((pymupdf.Rect(ch["bbox"]), lb))
    return "".join(out), boxes


def key(s):
    return "".join(c for c in unicodedata.normalize("NFKC", s) if not c.isspace())


def text_rects(page, hl):
    """from〜to、または text に当たる文字の範囲を、行ごとの矩形にして返す。"""
    s, boxes = norm_chars(page)
    if "text" in hl:
        k = key(hl["text"])
        a = s.find(k)
        b = a + len(k) if a >= 0 else -1
    else:
        a = s.find(key(hl["from"]))
        kt = key(hl["to"])
        b = s.find(kt, a) if a >= 0 else -1
        if b >= 0:
            b += len(kt)
    if a < 0 or b < 0:
        raise SystemExit(f"印を付ける文字列が見つからない: {hl}")
    rects = []
    for cb, lb in boxes[a:b]:
        r = pymupdf.Rect(cb.x0, min(cb.y0, lb.y0), cb.x1, max(cb.y1, lb.y1))
        if rects and abs(rects[-1].y0 - r.y0) < 2 and r.x0 - rects[-1].x1 < 20 and r.x0 >= rects[-1].x0 - 1:
            rects[-1] |= r
        else:
            rects.append(r)
    return rects


def mark(page, hl):
    """ページに印を描く。文字の PDF は文字の下に敷き、スキャンは上に半透明で重ねる。"""
    if "rect" in hl:
        rects = [pymupdf.Rect(hl["rect"])]
        overlay, opacity = hl.get("overlay", True), hl.get("opacity", 0.35)
    else:
        rects = text_rects(page, hl)
        overlay, opacity = hl.get("overlay", False), hl.get("opacity", 0.9 if not hl.get("overlay") else 0.35)
    for r in rects:
        page.draw_rect(r, color=None, fill=YELLOW, fill_opacity=opacity, overlay=overlay, width=0)


def fetch(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        f.write(r.read())


def open_source(part, sources_dir, do_fetch):
    path = part["file"] if os.path.isabs(part["file"]) else os.path.join(sources_dir, part["file"])
    if not os.path.exists(path):
        if do_fetch and part.get("url"):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            fetch(part["url"], path)
        else:
            raise SystemExit(f"原本が無い: {path}（--fetch を付けると url から取得する）")
    return pymupdf.open(path)


def build_body(cfg, sources_dir, public_only, do_fetch):
    """抜粋のページだけを並べた PDF と、目次の元になる一覧を返す。"""
    body = pymupdf.open()
    entries = []  # 資料ごと: {source, parts:[{part, first(0始まりの本文内の頁), count}]}
    for src in cfg["sources"]:
        if public_only and src.get("confidential"):
            continue
        ent = {"source": src, "parts": []}
        for part in src["parts"]:
            sdoc = open_source(part, sources_dir, do_fetch)
            for hl in part.get("highlights", []):
                mark(sdoc[hl["page"] - 1], hl)
            first = body.page_count
            for pno in part["pages"]:
                sp = sdoc[pno - 1]
                r = sp.rect
                page = body.new_page(width=r.width, height=r.height)
                inner = pymupdf.Rect(0, BAND, r.width, r.height - BAND)
                page.show_pdf_page(inner, sdoc, pno - 1)
            ent["parts"].append({"part": part, "first": first, "count": len(part["pages"])})
            sdoc.close()
        entries.append(ent)
    return body, entries


def source_line(src):
    bits = [b for b in (src.get("publisher"), src.get("published")) if b]
    s = "、".join(bits)
    if src.get("confidential"):
        s += "　〔非公開〕" if s else "〔非公開〕"
    return s


def draw_cover(doc, cfg, entries, n_cover, fonts, dry=False):
    """表紙と目次を描く。dry=True なら必要なページ数だけ数える。戻り値はページ数。"""
    reg, bold = fonts
    W, H = pymupdf.paper_size("a4")
    L, R, T, B = 56, 56, 64, 56
    width = W - L - R
    pages = []
    state = {"page": None, "y": T}
    links = []

    def new_page():
        if dry:
            state["page"] = None
        else:
            state["page"] = doc.new_page(pno=len(pages), width=W, height=H)
        pages.append(state["page"])
        state["y"] = T

    def need(h):
        if state["y"] + h > H - B:
            new_page()

    def put(text, font, size, color=BLACK, indent=0, gap=0.0, lead=1.45, link_to=None, right=None):
        rw = reg.text_length(right, fontsize=size) if right else 0
        lines = wrap(text, font, size, width - indent - (rw + 14 if right else 0))
        for k, ln in enumerate(lines):
            need(size * lead)
            if not dry:
                write(state["page"], (L + indent, state["y"] + size), ln, font, size, color)
                if right and k == len(lines) - 1:
                    write(state["page"], (W - R - rw, state["y"] + size), right, reg, size, color)
                if link_to is not None:
                    links.append((len(pages) - 1, pymupdf.Rect(L, state["y"], W - R, state["y"] + size * lead), link_to))
            state["y"] += size * lead
        state["y"] += gap

    new_page()
    if cfg.get("kicker"):
        put(cfg["kicker"], reg, 10, GRAY, gap=10)
    put(cfg["title"], bold, 22, gap=4, lead=1.3)
    if cfg.get("subtitle"):
        put(cfg["subtitle"], reg, 12, GRAY, gap=8)
    meta = "　".join(b for b in (cfg.get("date"), cfg.get("author")) if b)
    if meta:
        put(meta, reg, 9.5, GRAY, gap=12)
    if cfg.get("lead"):
        put(cfg["lead"], reg, 10.5, gap=8, lead=1.6)
    for n in cfg.get("notes", []):
        put("・" + n, reg, 10, indent=0, gap=2)
    # 凡例（"legend": "" で出さない）
    legend = cfg.get("legend", "黄色の印は、抜粋のときに付けたもの。原資料には無い")
    if legend:
        need(22)
        if not dry:
            y = state["y"] + 6
            state["page"].draw_rect(pymupdf.Rect(L, y, L + 34, y + 11), color=None, fill=YELLOW, width=0)
            write(state["page"], (L + 42, y + 9.5), legend, reg, 9.5, GRAY)
        state["y"] += 30
    else:
        state["y"] += 14

    def rng(first, count):
        pg = first + n_cover + 1
        return f"{pg}" if count == 1 else f"{pg}–{pg + count - 1}"

    put(cfg.get("toc_title", "目次"), bold, 13, gap=6, right="頁")
    for ent in entries:
        src = ent["source"]
        first = ent["parts"][0]["first"]
        total = sum(p["count"] for p in ent["parts"])
        need(48)
        put(f"資料{src['id']}　{src['title']}", bold, 11, gap=0, link_to=first + n_cover, right=rng(first, total))
        sl = source_line(src)
        if sl:
            put(sl, reg, 9, GRAY, indent=14)
        if src.get("why"):
            put(src["why"], reg, 9.5, indent=14, gap=2)
        for p in ent["parts"]:
            part = p["part"]
            if part.get("toc") is False:
                continue
            put(part["label"], reg, 10, indent=14, link_to=p["first"] + n_cover, right=rng(p["first"], p["count"]))
            if part.get("read"):
                put(part["read"], reg, 9, GRAY, indent=28)
        state["y"] += 7
    if not dry:
        for pno, rect, target in links:
            doc[pno].insert_link({"kind": pymupdf.LINK_GOTO, "from": rect, "page": target, "to": pymupdf.Point(0, 0)})
    return len(pages)


def draw_bands(doc, entries, n_cover, fonts):
    reg, bold = fonts
    total = doc.page_count
    for ent in entries:
        src = ent["source"]
        for p in ent["parts"]:
            part = p["part"]
            for k in range(p["count"]):
                page = doc[n_cover + p["first"] + k]
                W, H = page.rect.width, page.rect.height
                left = f"資料{src['id']}　{src.get('short') or src['title']}"
                if src.get("confidential"):
                    left += "　〔非公開〕"
                write(page, (24, 19), left, bold, 8.5, GRAY)
                right = part["label"]
                if p["count"] > 1:
                    right += f"（{k + 1}/{p['count']}）"
                rw = reg.text_length(right, fontsize=8.5)
                write(page, (W - 24 - rw, 19), right, reg, 8.5, GRAY)
                where = part.get("url") or part.get("where") or src.get("where") or ""
                if where:
                    txt = "出典　" + where
                    write(page, (24, H - 11), txt, reg, 7.5, GRAY)
                    if part.get("url"):
                        tw_ = reg.text_length(txt, fontsize=7.5)
                        page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(24, H - 20, 24 + tw_, H - 6), "uri": part["url"]})
                num = f"{n_cover + p['first'] + k + 1} / {total}"
                nw = reg.text_length(num, fontsize=8.5)
                write(page, (W - 24 - nw, H - 11), num, reg, 8.5, GRAY)
                page.draw_line((24, BAND - 4), (W - 24, BAND - 4), color=(0.8, 0.8, 0.8), width=0.5)
                page.draw_line((24, H - BAND + 4), (W - 24, H - BAND + 4), color=(0.8, 0.8, 0.8), width=0.5)


def build(cfg, sources_dir, out_dir, public_only, do_fetch):
    fonts = load_fonts(cfg)
    doc, entries = build_body(cfg, sources_dir, public_only, do_fetch)
    if not entries:
        raise SystemExit("収める資料が無い")
    n_cover = draw_cover(None, cfg, entries, 1, fonts, dry=True)
    n_cover2 = draw_cover(doc, cfg, entries, n_cover, fonts)
    assert n_cover == n_cover2
    draw_bands(doc, entries, n_cover, fonts)
    toc = [[1, "表紙と目次", 1]]
    for ent in entries:
        src = ent["source"]
        toc.append([1, f"資料{src['id']} {src.get('short') or src['title']}", ent["parts"][0]["first"] + n_cover + 1])
        for p in ent["parts"]:
            toc.append([2, p["part"]["label"], p["first"] + n_cover + 1])
    doc.set_toc(toc)
    doc.set_metadata({"title": cfg["title"], "author": cfg.get("author", ""), "subject": cfg.get("subtitle", "")})
    try:
        doc.subset_fonts()
    except Exception as e:  # サブセットにできなくても出力はする
        print(f"フォントのサブセット化を飛ばした: {e}", file=sys.stderr)
    name = cfg["output_public"] if public_only else cfg["output"]
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, name)
    doc.save(out, garbage=4, deflate=True)
    print(f"{out}　{doc.page_count}頁（表紙と目次 {n_cover}頁）")
    return out


def grid(pdf, pno, out):
    """ページに50ptごとの目盛りを重ねた画像を書き出す。原本は書き換えない。"""
    doc = pymupdf.open(pdf)
    page = doc[pno - 1]
    r = page.rect
    red = (1, 0, 0)
    x = 0
    while x < r.width:
        page.draw_line((x, 0), (x, r.height), color=red, width=0.4)
        page.insert_text((x + 1, 9), str(int(x)), fontsize=7, color=red)
        x += 50
    y = 50
    while y < r.height:
        page.draw_line((0, y), (r.width, y), color=red, width=0.4)
        page.insert_text((1, y - 1), str(int(y)), fontsize=7, color=red)
        y += 50
    page.get_pixmap(dpi=100).save(out)
    print(f"{out}　ページの大きさ {r.width:.0f} x {r.height:.0f} pt")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("config", nargs="?")
    ap.add_argument("--sources", help="原本の PDF を置いたフォルダ")
    ap.add_argument("--out", help="出力先のフォルダ")
    ap.add_argument("--public-only", action="store_true")
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--grid", nargs=3, metavar=("PDF", "PAGE", "PNG"))
    a = ap.parse_args()
    if a.grid:
        grid(a.grid[0], int(a.grid[1]), a.grid[2])
        return
    if not (a.config and a.sources and a.out):
        ap.error("設定.json と --sources と --out が要る")
    with open(a.config, encoding="utf-8") as f:
        cfg = json.load(f)
    build(cfg, a.sources, a.out, a.public_only, a.fetch)


if __name__ == "__main__":
    main()
