"""PPT-style 800-character / 120-overlap chunking, with exact provenance."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from .extract import rows_to_markdown

CHUNK_SIZE = 800
OVERLAP = 120
TERMINATORS = "。！？；;\n"


def split_prose(text: str, target: int = CHUNK_SIZE, overlap: int = OVERLAP) -> list[str]:
    """Sliding windows, ending at a sentence boundary whenever one exists."""
    text = re.sub(r"[ \t]+\n", "\n", text).strip()
    if not text:
        return []
    if len(text) <= target:
        return [text]
    chunks: list[str] = []
    start, n = 0, len(text)
    while start < n:
        end = min(start + target, n)
        if end < n:
            window = text[start:end]
            candidates = [i for i, ch in enumerate(window) if ch in TERMINATORS and i >= int(target * 0.55)]
            if candidates:
                end = start + candidates[-1] + 1
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= n:
            break
        start = max(end - overlap, start + 1)
    return chunks


def _table_groups(rows: list[list[str]], target: int = CHUNK_SIZE) -> list[tuple[int, int, str]]:
    """Keep the header on every table chunk; return (row_start, row_end, md)."""
    if len(rows) < 2:
        return []
    header, data = rows[0], rows[1:]
    out: list[tuple[int, int, str]] = []
    buf: list[list[str]] = []
    start = 2
    for offset, row in enumerate(data):
        trial = rows_to_markdown([header] + buf + [row])
        if buf and len(trial) > target:
            out.append((start, start + len(buf) - 1, rows_to_markdown([header] + buf)))
            buf = [row]
            start = offset + 2
            # A single very wide row may exceed target; keep it intact.
            if len(rows_to_markdown([header, row])) > target:
                out.append((start, start, rows_to_markdown([header, row])))
                buf = []
                start = offset + 3
        else:
            buf.append(row)
    if buf:
        out.append((start, start + len(buf) - 1, rows_to_markdown([header] + buf)))
    return out


def make_chunks(meta: dict[str, Any], pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Turn ordered page blocks into evidence chunks.

    Narrative is chunked only inside one (company, report, page, chapter) scope.
    Tables never cross a page; their header is repeated in every continuation.
    """
    chunks: list[dict[str, Any]] = []
    for p in pages:
        page = p["page"]
        seq = 0
        pending: list[str] = []
        pending_section = ""
        last_line = ""
        table_no = 0

        def emit(body: str, kind: str, section: str, **extra: Any) -> None:
            nonlocal seq
            seq += 1
            cid = f"{meta['code']}-p{page:03d}-{kind}{seq:02d}"
            caption = extra.pop("caption", "")
            header = (f"公司：{meta['company']}（{meta['code']}）\n"
                      f"报告：{meta['title']}\n章节：{section}\n页码：第{page}页\n")
            if caption:
                header += f"表格上文题注：{caption}\n"
            content = header + "\n" + body.strip()
            chunks.append({"id": cid, "company": meta["company"], "code": meta["code"],
                           "report_title": meta["title"], "period": meta.get("period", "2024年度"),
                           "page": page, "section": section or "未识别章节", "kind": kind,
                           "body": body.strip(), "text": content, "chars": len(body.strip()),
                           "content_sha256": meta.get("sha256", ""), **extra})

        def flush() -> None:
            nonlocal pending, pending_section, seq
            if not pending:
                return
            body = "\n".join(pending).strip()
            for piece in split_prose(body):
                emit(piece, "text", pending_section or "未识别章节")
            pending = []
            pending_section = ""

        for block in p["blocks"]:
            if block["kind"] == "text":
                sec = block.get("section") or "未识别章节"
                if pending and pending_section != sec:
                    flush()
                pending_section = sec
                pending.append(block["text"].strip())
                lines = [x.strip() for x in block["text"].splitlines() if x.strip()]
                if lines:
                    last_line = lines[-1][:120]
            else:
                flush()
                table_no += 1
                sec = block.get("section") or "未识别章节"
                groups = _table_groups(block["rows"])
                for row_start, row_end, md in groups:
                    emit(md, "table", sec, table_index=table_no, row_start=row_start,
                         row_end=row_end, caption=last_line, cols_count=block["cols_count"])
        flush()
    return chunks


def chunk_stats(chunks: list[dict[str, Any]]) -> dict[str, Any]:
    sizes = [c["chars"] for c in chunks]
    return {"chunks": len(chunks), "text_chunks": sum(c["kind"] == "text" for c in chunks),
            "table_chunks": sum(c["kind"] == "table" for c in chunks),
            "companies": len({c["code"] for c in chunks}),
            "min_chars": min(sizes) if sizes else 0, "median_chars": sorted(sizes)[len(sizes) // 2] if sizes else 0,
            "max_chars": max(sizes) if sizes else 0, "mean_chars": round(sum(sizes) / len(sizes), 1) if sizes else 0,
            "sections": Counter(c["section"] for c in chunks).most_common(20)}
