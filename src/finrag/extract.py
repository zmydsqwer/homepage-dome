"""PDF -> ordered page blocks (text + row/column-preserving tables).

The unit of provenance is the real PDF page (1-based).  Tables are detected
with PyMuPDF's ruling-line detector and serialized as Markdown so each cell
keeps its row and column.  No OCR is used and no text is paraphrased.
"""

from __future__ import annotations

import re
from typing import Any

SECTION_RE = re.compile(r"^第\s*[一二三四五六七八九十百]+\s*节\s*[^\n。；;]{1,32}$")
PAGE_NUMBER_RE = re.compile(r"^\s*\d+\s*/\s*\d+\s*$")
# Running headers/footers are not evidence.  Left in, a block such as
# "五粮液股份有限公司2024 年年度报告" plus a company-prefixed chunk header can
# outrank the actual financial table in dense search.
BARE_PAGE_RE = re.compile(r"^\s*\d{1,4}\s*$")
PAGE_OF_RE = re.compile(r"^\s*第\s*\d+\s*页(?:\s*[/／]?\s*共\s*\d+\s*页)?\s*$")
RUNNING_HEADER_RE = re.compile(r"^\s*[^\n。；]{0,45}?20\d{2}\s*年(?:半)?年度报告(?:全文|摘要)?\s*$")


def meaningful_text_lines(text: str) -> list[str]:
    """Drop bare PDF page numbers and report running headers, line by line."""
    kept: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if (PAGE_NUMBER_RE.fullmatch(line) or BARE_PAGE_RE.fullmatch(line)
                or PAGE_OF_RE.fullmatch(line) or RUNNING_HEADER_RE.fullmatch(line)):
            continue
        kept.append(line)
    return kept


def clean_cell(value: Any) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip().replace("|", "\\|")


def rows_to_markdown(rows: list[list[Any]]) -> str:
    """Serialize rectangular rows as a pipe table (escaped cell pipes)."""
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    padded = [[clean_cell(c) for c in r] + [""] * (width - len(r)) for r in rows]
    head, sep, rest = padded[0], ["---"] * width, padded[1:]
    lines = ["| " + " | ".join(head) + " |", "| " + " | ".join(sep) + " |"]
    lines.extend("| " + " | ".join(r) + " |" for r in rest)
    return "\n".join(lines)


def _inside(block: list[float], table: list[float]) -> bool:
    """True when the block's centre lies inside the table rectangle."""
    cx, cy = (block[0] + block[2]) / 2, (block[1] + block[3]) / 2
    return table[0] - 2 <= cx <= table[2] + 2 and table[1] - 2 <= cy <= table[3] + 2


def _section_from(text: str) -> str | None:
    candidate = re.sub(r"\s+", " ", text).strip()
    return candidate if SECTION_RE.fullmatch(candidate) else None


def extract_pdf(pdf_path: str, meta: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Extract every PDF page.

    Returns (pages, stats).  `pages[i]["blocks"]` is in geometric reading
    order.  Text blocks carry their enclosing numbered chapter (carried over
    across page breaks); table blocks carry rows and a markdown rendering.
    """
    import pymupdf

    pymupdf.TOOLS.mupdf_display_errors(False)
    doc = pymupdf.open(pdf_path)
    pages: list[dict[str, Any]] = []
    section = "目录与释义"
    stats = {"pages": len(doc), "text_blocks": 0, "tables": 0, "table_rows": 0, "table_cells": 0,
             "chars_text": 0, "chars_table": 0, "tables_with_multiple_columns": 0}

    try:
        for page_no, page in enumerate(doc, start=1):
            found = page.find_tables()
            tables = []
            boxes = []
            for order, tab in enumerate(found.tables, start=1):
                raw = tab.extract()
                rows = [[clean_cell(c) for c in row] for row in raw if row and any(clean_cell(c) for c in row)]
                if len(rows) < 2 or max((len(r) for r in rows), default=0) < 2:
                    continue
                md = rows_to_markdown(rows)
                box = list(tab.bbox)
                boxes.append(box)
                tables.append({"kind": "table", "order": order, "bbox": box, "rows": rows,
                               "rows_count": len(rows), "cols_count": max(len(r) for r in rows),
                               "markdown": md, "section": "?"})

            raw_blocks = page.get_text("blocks", sort=False)
            items: list[tuple[float, float, str, Any]] = []
            for b in raw_blocks:
                # block_type 0 == text.  Images are not part of the evidence.
                if len(b) < 7 or b[6] != 0:
                    continue
                text = "\n".join(meaningful_text_lines(str(b[4])))
                # Tiny residual labels such as "（续）" only add noise chunks.
                if len(re.sub(r"\s+", "", text)) < 6:
                    continue
                if any(_inside(list(b[:4]), box) for box in boxes):
                    continue
                items.append((float(b[1]), float(b[0]), "text", text))
            for t in tables:
                items.append((float(t["bbox"][1]), float(t["bbox"][0]), "table", t))
            items.sort(key=lambda z: (round(z[0], 1), round(z[1], 1)))

            blocks: list[dict[str, Any]] = []
            for _, _, kind, value in items:
                if kind == "text":
                    hit = _section_from(value)
                    if hit:
                        section = hit
                    blocks.append({"kind": "text", "text": value, "section": section})
                    stats["text_blocks"] += 1
                    stats["chars_text"] += len(value)
                else:
                    value["section"] = section
                    blocks.append(value)
                    stats["tables"] += 1
                    stats["table_rows"] += value["rows_count"]
                    stats["table_cells"] += value["rows_count"] * value["cols_count"]
                    stats["chars_table"] += len(value["markdown"])
                    if value["cols_count"] >= 2:
                        stats["tables_with_multiple_columns"] += 1
            pages.append({"page": page_no, "blocks": blocks})
    finally:
        doc.close()
    return pages, stats


def serialize_pages(meta: dict[str, Any], pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Flatten block metadata for page-level inspection JSONL."""
    out: list[dict[str, Any]] = []
    for p in pages:
        for i, b in enumerate(p["blocks"]):
            out.append({"code": meta["code"], "company": meta["company"], "page": p["page"],
                        "block": i, "kind": b["kind"], "section": b.get("section", ""),
                        "text": b["text"] if b["kind"] == "text" else b["markdown"],
                        "rows": b.get("rows") if b["kind"] == "table" else None})
    return out
