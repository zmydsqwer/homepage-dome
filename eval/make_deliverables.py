#!/usr/bin/env python3
"""Render the assignment's visual deliverables from the real evaluation/API data.

The two QA PNGs are **static page renders**, not browser-window screenshots:
the sandbox in which the assignment was completed denied headless Chromium and
GUI automation.  Every visible fact, hit, rank and route comes from the saved
`/api/ask` JSON under deliverables/ui_samples/.  The layout follows web/static/
styles.css closely so the PNGs still show what the local page displays.

Run with Pillow installed:
    python eval/make_deliverables.py
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageDraw, ImageFont, PngImagePlugin

ROOT = Path(__file__).resolve().parents[1]
DELIVERABLES = ROOT / "deliverables"
SAMPLES = DELIVERABLES / "ui_samples"
FONT_DIR = Path(r"C:\Windows\Fonts")

INK = "#17211c"
MUTED = "#6d7269"
PAPER = "#f4f0e7"
CARD = "#fffdf8"
LINE = "#dcd4c4"
GREEN = "#143e31"
GREEN2 = "#1d5745"
GOLD = "#b88a44"
RUST = "#9c4632"
BLUE = "#29657b"


@lru_cache(maxsize=None)
def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    paths = {
        "regular": FONT_DIR / "msyh.ttc",
        "bold": FONT_DIR / "msyhbd.ttc",
        "kai": FONT_DIR / "simkai.ttf",
        "song": FONT_DIR / "simsun.ttc",
        "georgia": FONT_DIR / "georgia.ttf",
        "georgiab": FONT_DIR / "georgiab.ttf",
        "mono": FONT_DIR / "consola.ttf",
        "monob": FONT_DIR / "consolab.ttf",
    }
    return ImageFont.truetype(str(paths[name]), int(size))


def rgb(value: str | tuple[int, int, int]) -> tuple[int, int, int]:
    if isinstance(value, tuple):
        return value
    value = value.lstrip("#")
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def mix(a: str, b: str, t: float) -> tuple[int, int, int]:
    """Blend two palette colours; t=0 gives a, t=1 gives b."""
    ar, ag, ab = rgb(a)
    br, bg, bb = rgb(b)
    return (
        round(ar + (br - ar) * t),
        round(ag + (bg - ag) * t),
        round(ab + (bb - ab) * t),
    )


TOKEN = re.compile(r"[A-Za-z0-9]+(?:[,.%+\-/][A-Za-z0-9]+)*|[ \t]+|.", re.S)


class Canvas:
    def __init__(self, width: int, height: int, bg: str = PAPER) -> None:
        self.width = width
        self.height = height
        self.img = Image.new("RGB", (width, height), rgb(bg))
        self.d = ImageDraw.Draw(self.img)

    def text(self, xy: tuple[float, float], text: str, f: ImageFont.FreeTypeFont,
             fill: str = INK, anchor: str | None = None, **kwargs) -> None:
        self.d.text(xy, text, font=f, fill=rgb(fill), anchor=anchor, **kwargs)

    def tw(self, text: str, f: ImageFont.FreeTypeFont) -> float:
        return self.d.textlength(text, font=f)

    def wrap(self, text: str, f: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
        lines: list[str] = []
        for paragraph in str(text).splitlines():
            if not paragraph.strip():
                lines.append("")
                continue
            cur = ""
            for token in TOKEN.findall(paragraph):
                candidate = cur + token
                if not cur or self.tw(candidate, f) <= max_width:
                    cur = candidate
                elif token in "，。；：！？、）》】…％%":
                    # Closing punctuation stays on the line it belongs to.
                    cur += token
                else:
                    lines.append(cur.rstrip())
                    cur = token.lstrip()
            if cur.strip():
                lines.append(cur.rstrip())
        return lines

    def paragraph(self, x: int, y: int, text: str, f: ImageFont.FreeTypeFont,
                  width: int, line_height: int, fill: str = INK) -> int:
        lines = self.wrap(text, f, width)
        for i, line in enumerate(lines):
            self.text((x, y + i * line_height), line, f, fill)
        return y + len(lines) * line_height

    def rrect(self, box: Iterable[float], radius: int, fill: str, outline: str | None = None,
              width: int = 1) -> None:
        self.d.rounded_rectangle(tuple(round(v) for v in box), radius=radius, fill=rgb(fill),
                                 outline=rgb(outline) if outline else None, width=width)

    def line(self, x1: int, y1: int, x2: int, y2: int, fill: str, width: int = 1) -> None:
        self.d.line((x1, y1, x2, y2), fill=rgb(fill), width=width)

    def dashed(self, x1: int, y: int, x2: int, fill: str, dash: int = 3, gap: int = 3) -> None:
        x = x1
        while x < x2:
            self.line(x, y, min(x + dash, x2), y, fill)
            x += dash + gap


def circle(c: Canvas, cx: int, cy: int, radius: int, fill: str, outline: str | None = None) -> None:
    c.d.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=rgb(fill),
                outline=rgb(outline) if outline else None)


# ---------------------------------------------------------------------------
# QA page render
# ---------------------------------------------------------------------------

LEFT = 176
RIGHT = 1424


def draw_topbar(c: Canvas) -> None:
    # seal
    c.rrect((LEFT, 29, LEFT + 42, 71), 5, "#9e3f2f", "#8c2d1f", 1)
    c.rrect((LEFT + 3, 32, LEFT + 39, 68), 3, "#9e3f2f", "#b96851", 1)
    c.text((LEFT + 21, 30), "财", font("kai", 27), "#f8edda", anchor="ma")
    c.text((LEFT + 54, 29), "灯下读财报", font("kai", 24), "#17211c")
    c.text((LEFT + 54, 59), "FINRAG · 第三课作业 A", font("regular", 10), "#6d7269")

    meta = "12 家白酒公司    ·    2,235 页 PDF    ·    8,993 个证据块"
    fm = font("regular", 13)
    pill = "●  本地可复核"
    fp = font("regular", 11)
    pw = int(c.tw(pill, fp) + 22)
    px = RIGHT - pw
    c.rrect((px, 40, px + pw, 65), 13, "#f1efe4", "#c7c4ae", 1)
    c.text((px + 10, 44), pill, fp, "#446453")
    c.text((px - 16, 43), meta, fm, "#525a52", anchor="ra")


def draw_hero(c: Canvas) -> int:
    c.line(LEFT, 105, RIGHT, 105, LINE)
    c.line(LEFT, 105, LEFT + 84, 105, GREEN, 3)
    c.text((LEFT, 136), "EVIDENCE FIRST  ／  2024 白酒年报", font("bold", 11), "#89764e")

    f1 = font("kai", 58)
    c.text((LEFT, 153), "把知识放进库里，", f1, "#1c2c25")
    second_y = 222
    second = "问一句，找到那一页。"
    c.d.rectangle((LEFT, second_y + 52, LEFT + int(c.tw(second, f1)) + 2, second_y + 64),
                  fill=rgb("#ddcfa0"))
    c.text((LEFT, second_y), second, f1, GREEN)

    lede = "同一批财报，先不急着微调。\n看哪些问题单靠检索就能回答，哪些必须把证据摆到同一张桌上。"
    lede_end = c.paragraph(LEFT, 319, lede, font("regular", 15), 660, 28, "#596159")

    # Method card, bottom-aligned to the left column, as in styles.css.
    x, w, h = 937, 487, 205
    y = lede_end - h
    c.rrect((x + 5, y + 5, x + w + 5, y + h + 5), 5, "#e4dbc8")
    c.rrect((x, y, x + w, y + h), 5, "#eee8da", "#d8cfba", 1)
    c.text((x + 22, y + 19), "一条问题，两条检索路", font("bold", 13), "#615b4c")
    c.dashed(x + 22, y + 48, x + w - 22, "#cbc0a8")
    rows = [
        ("01", "BM25 · jieba", "公司名、科目名、精确数字", "keyword"),
        ("02", "向量基线", "768 维哈希 TF-IDF · 非神经嵌入", "vector"),
        ("03", "RRF 融合", "按名次合并，再逐块看原文", "rrf"),
    ]
    for i, (idx, name, small, kind) in enumerate(rows):
        ry = y + 59 + i * 44
        c.text((x + 22, ry), idx, font("georgia", 15), "#9a7a4d")
        c.text((x + 60, ry - 3), name, font("bold", 13), "#17211c")
        c.text((x + 60, ry + 15), small, font("regular", 10), "#7c7567")
        if kind == "keyword":
            for dx in range(0, 70, 6):
                c.line(x + w - 94 + dx, ry + 12, min(x + w - 94 + dx + 3, x + w - 24), ry + 12, "#b88a44", 2)
        elif kind == "vector":
            c.line(x + w - 94, ry + 12, x + w - 24, ry + 12, "#388b7c", 4)
        else:
            c.line(x + w - 94, ry + 12, x + w - 60, ry + 12, "#b88a44", 2)
            c.line(x + w - 59, ry + 12, x + w - 24, ry + 12, "#3b8a7b", 2)
        if i < 2:
            c.line(x + 22, ry + 37, x + w - 22, ry + 37, "#e5decf")
    return lede_end + 40


def draw_ask(c: Canvas, y: int, data: dict) -> int:
    x, w, h = LEFT, RIGHT - LEFT, 160
    c.rrect((x, y + 8, x + w, y + h + 8), 8, "#e4ddd0")
    c.rrect((x, y, x + w, y + h), 6, GREEN)
    qx, qy, qw, qh = x + 21, y + 19, w - 42, 56
    c.rrect((qx, qy, qx + qw, qy + qh), 4, "#fcfaf4")
    circle(c, qx + 30, qy + 28, 14, "#fcfaf4", "#caa99d")
    c.text((qx + 30, qy + 12), "问", font("kai", 17), "#9e3f2f", anchor="ma")

    q = str(data["query"])
    c.text((qx + 55, qy + 12), q, font("regular", 18), "#1e2c25")
    # Search button, right-aligned inside the question row.
    bw, bh = 114, 45
    bx, by = qx + qw - 5 - bw, qy + 6
    c.rrect((bx, by, bx + bw, by + bh), 3, "#b3573f")
    c.text((bx + bw / 2, by + 9), "查年报 ↗", font("bold", 14), "#fff9eb", anchor="ma")

    cy = qy + qh + 15
    label_f = font("regular", 12)
    sel_f = font("regular", 12)
    tx = qx + 1
    c.text((tx, cy), "检索路径", label_f, "#d5dfd4")
    tx += int(c.tw("检索路径", label_f)) + 8
    sel = {"hybrid": "混合 · RRF", "bm25": "仅 BM25", "dense": "仅向量基线"}.get(str(data["retriever"]), "混合 · RRF")
    c.text((tx, cy), sel + "  ▾", sel_f, "#f5eddb")
    tx += int(c.tw(sel + "  ▾", sel_f)) + 27
    c.text((tx, cy), "公司范围", label_f, "#d5dfd4")
    tx += int(c.tw("公司范围", label_f)) + 8
    c.text((tx, cy), "全部公司  ▾", sel_f, "#f5eddb")
    note = "原文检索 + 确定性短答 / 不调用外部生成模型 / 出处可点开 PDF"
    c.text((qx + qw - 1, cy + 2), note, font("regular", 10), "#a9c0b4", anchor="ra")

    ex_y = cy + 30
    c.text((tx := qx + 1, ex_y + 4), "试一句", font("regular", 10), "#a8bdb1")
    tx += int(c.tw("试一句", font("regular", 10))) + 10
    chips = ["茅台营收与净利", "泸州老窖研发", "洋河为何下滑", "全景 · 营收之最", "全景 · 营收合计"]
    fchip = font("regular", 11)
    for label in chips:
        cw = int(c.tw(label, fchip)) + 22
        c.rrect((tx, ex_y, tx + cw, ex_y + 25), 12, "#1c4e3e", "#577f6e", 1)
        c.text((tx + 11, ex_y + 4), label, fchip, "#dce7da")
        tx += cw + 8
    return y + h


def draw_answer_card(c: Canvas, x: int, y: int, w: int, data: dict) -> int:
    ans = data["answer"]
    body_text = str(ans.get("text") or "")
    fbody = font("song", 24)
    padding = 29
    inner_w = w - padding * 2
    body_lines = c.wrap(body_text, fbody, inner_w)
    body_line_h = 38
    caveat = str(ans.get("caveat") or "")
    fcav = font("regular", 11)
    cav_lines = c.wrap(caveat, fcav, inner_w - 24) if caveat else []
    cav_h = (len(cav_lines) * 19 + 18) if caveat else 0
    cits = data.get("citations") or []
    chip_f = font("regular", 11)
    chip_rows: list[list[tuple[dict, int]]] = []
    row: list[tuple[dict, int]] = []
    used = 0
    for cit in cits:
        cw = int(c.tw(str(cit["label"]) + "  原文 ↗", chip_f)) + 20
        if row and used + cw + 8 > inner_w:
            chip_rows.append(row)
            row, used = [], 0
        row.append((cit, cw))
        used += cw + 8
    if row:
        chip_rows.append(row)
    chip_h = len(chip_rows) * 29 + max(0, len(chip_rows) - 1) * 8
    h = 55 + len(body_lines) * body_line_h + (16 + cav_h if caveat else 0) + 18 + 14 + chip_h + 25

    c.rrect((x + 5, y + 5, x + w + 5, y + h + 5), 4, "#e9e1d0")
    c.rrect((x, y, x + w, y + h), 4, CARD, "#d9d0bd", 1)
    # top colour rule: green then gold
    split = x + int(w * 0.62)
    c.d.rectangle((x + 1, y, split, y + 3), fill=rgb("#2f775e"))
    c.d.rectangle((split + 1, y, x + w - 1, y + 3), fill=rgb("#b98a47"))

    top = y + 25
    circle(c, x + padding + 3, top + 9, 3, "#39876e")
    c.text((x + padding + 16, top - 1), "回 答", font("bold", 11), "#496154")
    kind = str(ans.get("kind") or "抽取式短答")
    fk = font("regular", 10)
    kw = int(c.tw(kind, fk)) + 22
    c.rrect((x + w - padding - kw, top - 4, x + w - padding, top + 19), 11, "#fffdf8", "#dbceb0", 1)
    c.text((x + w - padding - kw / 2, top + 1), kind, fk, "#8c7a57", anchor="ma")

    ty = y + 55
    for i, line in enumerate(body_lines):
        c.text((x + padding, ty + i * body_line_h), line, fbody, "#1c332a")
    cur = ty + len(body_lines) * body_line_h

    if caveat:
        cur += 16
        c.rrect((x + padding, cur, x + padding + inner_w, cur + cav_h), 3, "#f5eddc")
        for i, line in enumerate(cav_lines):
            c.text((x + padding + 12, cur + 9 + i * 19), line, fcav, "#8d7353")
        cur += cav_h

    cur += 18
    c.line(x + padding, cur, x + w - padding, cur, "#ebe3d4")
    cur += 14
    for row_i, chip_row in enumerate(chip_rows):
        cx = x + padding
        ry = cur + row_i * 37
        for cit, cw in chip_row:
            c.rrect((cx, ry, cx + cw, ry + 29), 3, "#eef3eb", "#cfdfd2", 1)
            label = str(cit["label"])
            c.text((cx + 10, ry + 5), label + "  原文 ↗", chip_f, "#325e4e")
            cx += cw + 8
    return y + h


def draw_route_card(c: Canvas, x: int, y: int, w: int, data: dict) -> int:
    pad = 24
    inner = w - 2 * pad
    fs = font("regular", 13)
    summary = str(data.get("route_summary") or "")
    sum_lines = c.wrap(summary, fs, inner)
    fpipe = font("regular", 10)
    steps = data.get("route_steps") or []
    # compute rows of pills with arrow separators
    rows: list[list[tuple[dict, int]]] = []
    row: list[tuple[dict, int]] = []
    used = 0
    for step in steps:
        tw = int(c.tw(str(step["text"]), fpipe)) + 16 + 5 + 5 + 5
        extra = (20 if row else 0) + tw
        if row and used + extra > inner:
            rows.append(row)
            row, used = [], 0
            extra = tw
        row.append((step, tw))
        used += extra
    if row:
        rows.append(row)
    pipe_h = len(rows) * 27
    bottom_pad = 20
    h = 19 + 15 + 13 + len(sum_lines) * 24 + 12 + pipe_h + bottom_pad
    c.rrect((x, y, x + w, y + h), 4, "#263e35")
    c.text((x + pad, y + 19), "这次是怎么查到的", font("regular", 10), "#b7c8b4")
    sy = y + 19 + 15 + 13
    for i, line in enumerate(sum_lines):
        c.text((x + pad, sy + i * 24), line, fs, "#f3f4e6")
    py = sy + len(sum_lines) * 24 + 12
    for ri, row in enumerate(rows):
        px = x + pad
        for si, (step, tw) in enumerate(row):
            if si:
                c.text((px, py + 6), "→", fpipe, "#93a99d")
                px += 20
            c.rrect((px, py + 2, px + tw, py + 23), 3, "#2f473d", "#40594e", 1)
            dot = {"": "#cf9c59", "vector": "#61b5a1", "fuse": "#e7e0b7"}.get(str(step.get("cls") or ""), "#cf9c59")
            circle(c, px + 11, py + 13, 2, dot)
            c.text((px + 19, py + 6), str(step["text"]), fpipe, "#c1d2c6")
            px += tw
        py += 27
    return y + h


def draw_hit(c: Canvas, x: int, y: int, w: int, h: dict, retriever: str) -> int:
    body = str(h.get("display_text") or "")
    fbody = font("regular", 12)
    fb = 21
    pad = 15
    lines = c.wrap(body, fbody, w - 2 * pad)
    max_body = 165
    visible = min(len(lines) * fb, max_body)
    body_h = visible + 12
    top_h = 38
    bottom_h = 30
    ch = top_h + body_h + bottom_h

    c.rrect((x, y, x + w, y + ch), 3, "#fbf8f0", "#d5cdbd", 1)
    c.rrect((x + 1, y + 1, x + w - 1, y + top_h), 2, "#f4efe3")
    c.line(x + 1, y + top_h, x + w - 1, y + top_h, "#e9e3d7")
    # header
    c.text((x + 13, y + 6), f"{int(h['rank']):02d}", font("georgia", 21), "#9e7e4f")
    fx = x + 48
    c.text((fx, y + 12), str(h["company"]), font("bold", 12), "#28493d")
    fx += int(c.tw(str(h["company"]), font("bold", 12))) + 5
    small = f"2024 年报 · 第 {h['page']} 页"
    c.text((fx, y + 13), small, font("regular", 10), "#8b806d")
    # badges, right aligned
    kind = str(h["kind"])
    badge = "表格" if kind == "table" else "文字"
    fbadge = font("regular", 10)
    bw = int(c.tw(badge, fbadge)) + 12
    open_text = "PDF 原文 ↗"
    fo = font("regular", 10)
    ow = int(c.tw(open_text, fo))
    ox = x + w - 13 - ow
    c.text((ox, y + 13), open_text, fo, "#8b6430")
    bx = ox - 8 - bw
    if kind == "table":
        c.rrect((bx, y + 10, bx + bw, y + 28), 2, "#f5e8cf", "#e4d2ae", 1)
        c.text((bx + 6, y + 13), badge, fbadge, "#86552c")
    else:
        c.rrect((bx, y + 10, bx + bw, y + 28), 2, "#eaf0e7", "#d1ddcf", 1)
        c.text((bx + 6, y + 13), badge, fbadge, "#496252")

    # body, clipped at the same 165 px as .hit-body
    by = y + top_h + 10
    n_visible = max(1, min(len(lines), max_body // fb))
    for i, line in enumerate(lines[:n_visible]):
        c.text((x + pad, by + i * fb), line, fbody, "#3c463d")
    if lines:
        # CSS fades the clipped bottom 25 px; blend an opaque paper-coloured wedge.
        if len(lines) * fb > max_body:
            fy = y + top_h + 10 + max_body - 25
            for j in range(25):
                color = mix("#fbf8f0", "#fbf8f0", 0)  # base; fade alpha by covering pixels with solid only at end is too strong
                # instead put a gradient band below the last fully visible line
            # the bottom fade is approximated by a thin solid band at the clip edge
            c.d.rectangle((x + 2, y + top_h + 10 + max_body - 8, x + w - 2, y + top_h + 10 + max_body), fill=rgb("#fbf8f0"))

    bottom_y = y + top_h + body_h
    fmeta = font("regular", 10)
    c.text((x + pad, bottom_y + 3), str(h["chunk_id"]), font("mono", 10), "#7b6a52")
    mx = x + pad + int(c.tw(str(h["chunk_id"]), font("mono", 10))) + 12
    section = str(h.get("section") or "")
    if len(section) > 33:
        section = section[:33] + "…"
    c.text((mx, bottom_y + 3), section, fmeta, "#8a806e")
    mx += int(c.tw(section, fmeta)) + 10
    c.text((mx, bottom_y + 3), "展开全文", fmeta, "#7e6b4e")
    # underline
    c.line(mx, bottom_y + 17, mx + int(c.tw("展开全文", fmeta)), bottom_y + 17, "#7e6b4e")
    bm = f"BM25 #{h['bm25_rank']}" if h.get("bm25_rank") else "BM25 —"
    dn = f"向量 #{h['dense_rank']}" if h.get("dense_rank") else "向量 —"
    c.text((x + w - pad, bottom_y + 3), bm + " · " + dn, font("regular", 10), "#6a7c6e", anchor="ra")
    return y + ch


def render_ui(sample: Path, out_path: Path, render_note: str) -> None:
    data = json.loads(sample.read_text(encoding="utf-8"))
    c = Canvas(1600, 3800)
    draw_topbar(c)
    y = draw_hero(c)
    y = draw_ask(c, y, data)
    y += 34

    # two-column result, same proportions as styles.css
    gap = 28
    left_w = round((RIGHT - LEFT - gap) * 1.1 / 2.0)
    right_w = RIGHT - LEFT - gap - left_w
    rx = LEFT + left_w + gap

    ans = data["answer"]
    ans_small = ans.get("caveat", "")
    # The card renderer uses the real payload; widths come from the page grid.
    left_y = draw_answer_card(c, LEFT, y, left_w, data)
    left_y = draw_route_card(c, LEFT, left_y + 18, left_w, data)

    retriever = str(data["retriever"])
    order = {"hybrid": "按 RRF 融合名次排序", "bm25": "按 BM25 名次排序", "dense": "按向量相似度排序"}.get(retriever, "按融合名次排序")
    extra = sum(1 for h in data["hits"] if h.get("stage") == "补检")
    label = str(data.get("evidence_label") or "")
    if extra:
        subtitle = f"初始 Top {len(data['hits']) - extra} + 补检 {extra} 条 · 点击可看原文"
    elif "逐家取证" in label:
        subtitle = label + " · 点击可看原文"
    else:
        subtitle = f"Top {len(data['hits'])} · {order} · 点击可看原文"
    c.text((rx + 4, y + 2), "RETRIEVED EVIDENCE", font("bold", 10), "#9a8057")
    c.text((rx + 4, y + 20), "召回证据", font("kai", 27), "#1c2c25")
    c.text((rx + right_w - 4, y + 38), subtitle, font("regular", 10), "#877a62", anchor="ra")
    c.line(rx + 4, y + 64, rx + right_w - 4, y + 64, "#cfc5b2")
    hy = y + 76
    for hit in data["hits"]:
        hy = draw_hit(c, rx, hy, right_w, hit, retriever) + 10

    bottom = max(left_y, hy) + 44
    c.line(LEFT, bottom, RIGHT, bottom, LINE)
    fy = bottom + 19
    ffoot = font("regular", 10)
    c.text((LEFT, fy), "灯下读财报 / FinRAG", ffoot, "#8c8574")
    c.text((600, fy), "范围：12 家 A 股白酒公司 · 2024 年年度报告 · 巨潮资讯原文", ffoot, "#8c8574")
    c.text((RIGHT, fy), "仅作课程实验，不构成投资建议", ffoot, "#8c8574", anchor="ra")
    final_h = fy + 48
    c.img = c.img.crop((0, 0, 1600, final_h))
    info = PngImagePlugin.PngInfo()
    info.add_text("Title", "FinRAG QA - static page render")
    info.add_text("Description", render_note)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    c.img.save(out_path, "PNG", optimize=True, pnginfo=info)
    print(f"wrote {out_path.relative_to(ROOT)} {c.img.size}")


if __name__ == "__main__":
    render_ui(
        SAMPLES / "q04_bm25.json",
        DELIVERABLES / "FinRAG_narrative.png",
        "Static page render from the actual /api/ask JSON (q04_bm25.json), not a browser-window capture; layout follows web/static/styles.css.",
    )
    render_ui(
        SAMPLES / "q01_hybrid.json",
        DELIVERABLES / "FinRAG_numeric.png",
        "Static page render from the actual /api/ask JSON (q01_hybrid.json), not a browser-window capture; layout follows web/static/styles.css.",
    )
