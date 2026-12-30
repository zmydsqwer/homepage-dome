#!/usr/bin/env python3
"""Build the one-page conclusion PDF from the final, recorded A-run numbers.

The page is deliberately a single A4 page.  All numbers below are copied from
eval/results.json (Q04 passes under BM25 only; 10 questions x 3 routes).
"""
from __future__ import annotations

from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "deliverables" / "FinRAG_summary.pdf"
W, H = A4
LEFT = 36.0
CW = W - 2 * LEFT

PAPER = HexColor("#F4F0E7")
CARD = HexColor("#FFFDF8")
INK = HexColor("#18251F")
MUTED = HexColor("#677066")
LINE = HexColor("#D8CFBE")
GREEN = HexColor("#143E31")
GREEN_SOFT = HexColor("#EAF1E8")
RUST = HexColor("#9C4632")
GOLD = HexColor("#A57A3F")


def register_fonts() -> None:
    fonts = Path(r"C:\Windows\Fonts")
    for name, file_name in [
        ("FinYaHei", "msyh.ttc"),
        ("FinYaHei-Bold", "msyhbd.ttc"),
        ("FinKaiTi", "simkai.ttf"),
    ]:
        pdfmetrics.registerFont(TTFont(name, str(fonts / file_name)))
    pdfmetrics.registerFontFamily(
        "FinYaHei", normal="FinYaHei", bold="FinYaHei-Bold",
        italic="FinYaHei", boldItalic="FinYaHei-Bold",
    )


def y(top: float) -> float:
    """Convert a top-origin coordinate to ReportLab's bottom-origin canvas."""
    return H - top


def draw_text(c: canvas.Canvas, x: float, top: float, text: str, font: str,
              size: float, color: HexColor = INK) -> None:
    c.setFillColor(color)
    c.setFont(font, size)
    c.drawString(x, y(top) - size, text)


def add_paragraph(c: canvas.Canvas, x: float, top: float, width: float, text: str,
                  style: ParagraphStyle) -> float:
    p = Paragraph(text, style)
    _, h = p.wrap(width, 2000)
    p.drawOn(c, x, H - top - h)
    return top + h


def section(c: canvas.Canvas, number: str, title: str, top: float) -> float:
    c.setFillColor(RUST)
    c.roundRect(LEFT, y(top) - 13, 5, 14, 2, stroke=0, fill=1)
    draw_text(c, LEFT + 13, top - 1, number, "FinYaHei-Bold", 8.5, RUST)
    draw_text(c, LEFT + 35, top - 3, title, "FinYaHei-Bold", 13.7, GREEN)
    c.setStrokeColor(LINE)
    c.setLineWidth(0.6)
    c.line(LEFT, y(top + 20), W - LEFT, y(top + 20))
    return top + 30


def stat_tiles(c: canvas.Canvas, top: float) -> float:
    gap = 8.0
    tw = (CW - 3 * gap) / 4
    th = 50.0
    stats = [
        ("12 家", "白酒上市公司 · 2024 年报", True),
        ("2,235 页", "原文 PDF · 全部可定位", False),
        ("8,993 块", "文本 4,580 · 表格 4,413", False),
        ("10 题 × 3 路", "30 次固定路线评测", False),
    ]
    for i, (value, label, dark) in enumerate(stats):
        tx = LEFT + i * (tw + gap)
        c.setFillColor(GREEN if dark else CARD)
        c.setStrokeColor(GREEN if dark else LINE)
        c.setLineWidth(0.7)
        c.roundRect(tx, y(top + th), tw, th, 5, fill=1, stroke=1)
        draw_text(c, tx + 11, top + 7, value, "FinYaHei-Bold", 17.0,
                  HexColor("#FFF8E8") if dark else GREEN)
        draw_text(c, tx + 11, top + 31, label, "FinYaHei", 7.5,
                  HexColor("#C4D5C7") if dark else MUTED)
    return top + th


def results_table(c: canvas.Canvas, top: float) -> float:
    cell = ParagraphStyle(
        "table-cell", fontName="FinYaHei", fontSize=8.8, leading=11.2,
        textColor=INK, alignment=TA_LEFT,
    )
    cell_c = ParagraphStyle("table-cell-c", parent=cell, alignment=TA_CENTER)
    head = ParagraphStyle("table-head", parent=cell, fontName="FinYaHei-Bold",
                          textColor=HexColor("#FFF8E8"), alignment=TA_LEFT)
    head_c = ParagraphStyle("table-head-c", parent=head, alignment=TA_CENTER)

    rows = [
        ("BM25", "10 / 10", "9 / 10", "30%", "Q04 命中 p13，摘录通过"),
        ("混合 RRF", "9 / 10", "9 / 10", "20%", "Q04 首块 p170，答偏"),
        ("哈希向量基线", "9 / 10", "9 / 10", "20%", "Q04 首块 p2，答偏"),
    ]
    data = [[
        Paragraph("检索路线", head), Paragraph("答对", head_c),
        Paragraph("短答覆盖", head_c), Paragraph("初始金页召回", head_c),
        Paragraph("看点（Q04 叙事题）", head),
    ]]
    for route, correct, short, recall, note in rows:
        data.append([
            Paragraph(route, cell), Paragraph(correct, cell_c),
            Paragraph(short, cell_c), Paragraph(recall, cell_c),
            Paragraph(note, cell),
        ])
    table = Table(data, colWidths=[104, 55, 63, 85, 216.28], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), GREEN),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 6.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6.2),
        ("BACKGROUND", (0, 1), (-1, 1), HexColor("#FFF8EC")),
        ("BACKGROUND", (0, 2), (-1, 2), CARD),
        ("BACKGROUND", (0, 3), (-1, 3), HexColor("#F8F4EA")),
        ("LINEBELOW", (0, 0), (-1, -1), 0.45, LINE),
        ("BOX", (0, 0), (-1, -1), 0.6, LINE),
        ("LINEAFTER", (0, 0), (-2, -1), 0.45, LINE),
    ]))
    _, th = table.wrap(CW, 1000)
    table.drawOn(c, LEFT, H - top - th)
    return top + th


def two_cards(c: canvas.Canvas, top: float) -> float:
    gap = 12.0
    cw = (CW - gap) / 2
    body = ParagraphStyle(
        "card-body", fontName="FinYaHei", fontSize=8.8, leading=12.7,
        textColor=HexColor("#344138"), spaceAfter=0,
    )
    heading = ParagraphStyle(
        "card-heading", fontName="FinYaHei-Bold", fontSize=11.2, leading=14.6,
        textColor=GREEN,
    )
    blocks = [
        (
            "建库更强：可筛选 · 可计算 · 可溯源", GREEN, CARD, LINE,
            [
                "<b>01 单公司数字题／换问法</b><br/>三路 × 5 题全对。亿元、元、同比统一换算；<br/>换“营业收入”为“收入”也能落回主表或附注。",
                "<b>02 跨公司全景题</b><br/>极值、排序、集合筛选、求和三路全对。<br/>每题留 76–77 块证据，程序汇总后回指原页。",
                "<b>03 更新的是库，不是模型</b><br/>财报更新时重建文本、BM25 与向量索引；<br/>事实和页码始终回原文复核。",
            ],
        ),
        (
            "更适合微调：口径与开放叙事", RUST, HexColor("#F2F4EC"), HexColor("#CCD7C7"),
            [
                "<b>01 叙事题 Q04 暴露边界</b><br/>问题只问“营收为何下降”。答案要点是：<br/>存量竞争、次高端承压、调整经营策略。<br/>BM25 命中 p13；混合 RRF 与哈希向量答偏。",
                "<b>02 检索到 ≠ 会按口径说</b><br/>若目标是稳定的董秘语气、一致解释与开放叙事，<br/>拼检索块不够；SFT／LoRA 学的正是表达策略。",
                "<b>03 但微调没法替代库</b><br/>精确数字容易记错，新财年会过时。<br/>更现实的是“库管事实，适配管口径”，再用引用复核。",
            ],
        ),
    ]

    rendered: list[tuple[list[Paragraph], float]] = []
    inner_w = cw - 24
    for title, color, fill, stroke, items in blocks:
        p_title = Paragraph(title, ParagraphStyle(
            "card-title", parent=heading, textColor=color,
        ))
        ps = [p_title] + [Paragraph(item, body) for item in items]
        heights = [p.wrap(inner_w, 2000)[1] for p in ps]
        total = 12 + 15 + 4 + sum(heights) + 6.5 * (len(ps) - 2) + 12
        rendered.append((ps, total))
    ch = max(h for _, h in rendered)

    for i, ((title, color, fill, stroke, _items), (ps, _h)) in enumerate(zip(blocks, rendered)):
        x = LEFT + i * (cw + gap)
        c.setFillColor(fill)
        c.setStrokeColor(stroke)
        c.setLineWidth(0.6)
        c.roundRect(x, y(top + ch), cw, ch, 5, fill=1, stroke=1)
        yy = top + 11
        for j, p in enumerate(ps):
            _, ph = p.wrap(inner_w, 2000)
            p.drawOn(c, x + 12, y(yy + ph))
            yy += ph + (4.0 if j == 0 else 6.5)
    return top + ch


def main() -> None:
    register_fonts()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(OUT), pagesize=A4, invariant=1)
    c.setTitle("FinRAG 第三课作业 A · 一页结论")
    c.setAuthor("FinRAG 课程实验")
    c.setSubject("12 家白酒公司 2024 年报：BM25、哈希向量与混合 RRF 的 30 次评测")
    c.setFillColor(PAPER)
    c.rect(0, 0, W, H, fill=1, stroke=0)

    # Header
    c.setFillColor(RUST)
    c.roundRect(LEFT, y(31) - 15, 18, 18, 3, fill=1, stroke=0)
    draw_text(c, LEFT + 4.2, 31.2, "财", "FinKaiTi", 12, HexColor("#FFF7E8"))
    draw_text(c, LEFT + 24, 32.2, "灯下读财报 · FinRAG", "FinYaHei-Bold", 8.2, GREEN)
    draw_text(c, W - LEFT - 190, 32.4, "第三课作业 A · 一页结论", "FinYaHei", 7.8, MUTED)
    c.setStrokeColor(LINE)
    c.setLineWidth(0.6)
    c.line(LEFT, y(46), W - LEFT, y(46))

    draw_text(c, LEFT, 55, "能查到的进库，要口径的再微调", "FinKaiTi", 30.5, HexColor("#1C2C25"))
    draw_text(c, LEFT + 1, 96, "同一批 2,235 页财报：先看哪些问题适合建库，再谈微调到底该学什么。",
              "FinYaHei", 9.5, MUTED)
    top = stat_tiles(c, 122)

    top = section(c, "01", "实测结果：结构化题接近满分，叙事题分出路线高下", top + 26)
    top = results_table(c, top)
    note_style = ParagraphStyle(
        "note", fontName="FinYaHei", fontSize=8.05, leading=11.3, textColor=HexColor("#5A625A"),
    )
    note = (
        "<b>读表：</b>答对＝结构题的全部数值／实体断言通过；Q04 要同时命中 3 组原文要点，摘录也可判对。"
        "“短答覆盖”只数确定性生成的比例，Q04 虽有一路判对仍是原文摘录。"
        "初始金页召回＝每题必需原文页在最初 Top-5 中的平均覆盖；全景题要 12 家公司，单条 Top-5 结构上装不下，"
        "所以还用了逐家取证和结构化计算。"
    )
    top = add_paragraph(c, LEFT + 7, top + 7, CW - 12, note, note_style) + 20

    top = section(c, "02", "结论怎么落到题目上：事实归检索，口径归适配", top)
    top = two_cards(c, top)

    # Closing callout
    top += 18
    c.setFillColor(GREEN)
    c.roundRect(LEFT, y(top + 64), CW, 64, 6, fill=1, stroke=0)
    draw_text(c, LEFT + 17, top + 10, "一句话结论", "FinYaHei-Bold", 7.6, HexColor("#E5C58E"))
    closing = (
        "<font color='#FFF5DE'><b>数字题、全景题适合建库</b>：可按公司筛选、按行计算、回指页码；"
        "<b>口径题、开放叙事更适合检索 + 微调</b>：因为难点在一致表达，而不只是把块找回来。</font>"
    )
    add_paragraph(c, LEFT + 17, top + 23, CW - 34, closing, ParagraphStyle(
        "closing", fontName="FinYaHei", fontSize=11.0, leading=16.4, textColor=HexColor("#FFF5DE"),
    ))
    top += 64

    # Scope, honesty line and footer
    small_style = ParagraphStyle(
        "small", fontName="FinYaHei", fontSize=7.75, leading=10.8, textColor=HexColor("#6A7067"),
    )
    top = add_paragraph(c, LEFT, top + 9, CW, (
        "<b>边界先说清：</b>本次交付实测的是方向 A；未训练 LoRA，“更适合微调”来自 Q04 的失败证据，"
        "不是编造的方向 B 实验结果。所谓“向量”是 768&nbsp;维哈希 TF-IDF，不是神经语义嵌入；未调用外部 LLM。"
        "Q04 并非全库没有答案，而是三路重排后只有 BM25 把正确页放到了首块。"
    ), small_style) + 15

    c.setStrokeColor(LINE)
    c.line(LEFT, y(top + 3), W - LEFT, y(top + 3))
    draw_text(c, LEFT, top + 12, "交付：仓库代码与索引说明 · 两张由真实 API 响应渲染的页面 · 逐题记录 eval/question_review.md",
              "FinYaHei", 7.2, HexColor("#777A70"))
    draw_text(c, W - LEFT - 82, top + 12, "仅作课程实验，不构成投资建议",
              "FinYaHei", 7.2, HexColor("#777A70"))
    draw_text(c, W - 34, H - 24, "01 / 01", "FinYaHei", 7, MUTED)
    c.showPage()
    c.save()
    print(f"wrote {OUT.relative_to(ROOT)} | content ends near {top + 24:.1f}pt from top")


if __name__ == "__main__":
    main()
