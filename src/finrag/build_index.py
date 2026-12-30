"""Reproducible extraction/chunk build. Run after download_reports.py.

    python src/finrag/build_index.py --force

Outputs only derived artifacts. The PDFs and page cache stay out of git.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from finrag.paths import CACHE, CHUNKS, EXTRACTION, MANIFEST, PDFS, PROCESSED, ROOT  # noqa: E402
    from finrag.chunk import chunk_stats, make_chunks  # noqa: E402
    from finrag.extract import extract_pdf  # noqa: E402
else:
    from .paths import CACHE, CHUNKS, EXTRACTION, MANIFEST, PDFS, PROCESSED, ROOT
    from .chunk import chunk_stats, make_chunks
    from .extract import extract_pdf


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="ignore cached page extraction")
    ap.add_argument("--only", help="comma-separated stock codes; chunks are written to a separate dev file")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    PROCESSED.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    reports: list[dict[str, Any]] = json.loads(MANIFEST.read_text(encoding="utf-8"))
    only = set(args.only.split(",")) if args.only else None
    if only:
        reports = [r for r in reports if r["code"] in only]
    all_chunks: list[dict[str, Any]] = []
    doc_stats: list[dict[str, Any]] = []
    started = time.time()

    for r in reports:
        pdf = PDFS / r["filename"]
        cache = CACHE / f"{r['code']}.json.gz"
        t0 = time.time()
        if not pdf.exists():
            raise FileNotFoundError(f"run download_reports.py first: {pdf}")
        actual_sha = sha256_file(pdf)
        if actual_sha.lower() != r["sha256"].lower():
            raise ValueError(f"SHA-256 mismatch for {pdf.name}")

        if cache.exists() and not args.force:
            with gzip.open(cache, "rt", encoding="utf-8") as f:
                cached = json.load(f)
            pages, stats = cached["pages"], cached["stats"]
            cache_hit = True
        else:
            pages, stats = extract_pdf(str(pdf), r)
            stats["sha256_verified"] = True
            with gzip.open(cache, "wt", encoding="utf-8") as f:
                json.dump({"pages": pages, "stats": stats}, f, ensure_ascii=False)
            cache_hit = False
        chunks = make_chunks(r, pages)
        all_chunks.extend(chunks)
        cs = chunk_stats(chunks)
        doc_stats.append({"code": r["code"], "company": r["company"], "filename": r["filename"], **stats,
                          "chunk_count": cs["chunks"], "text_chunks": cs["text_chunks"],
                          "table_chunks": cs["table_chunks"], "cache_hit": cache_hit,
                          "seconds": round(time.time() - t0, 1)})
        r["page_count"] = stats["pages"]
        print(f"[{r['code']} {r['company']}] pages={stats['pages']} tables={stats['tables']} "
              f"chunks={cs['chunks']} hit={cache_hit} {time.time()-t0:.1f}s", flush=True)

    output = chunks_path = CHUNKS if not only else PROCESSED / "chunks_dev.jsonl"
    with output.open("w", encoding="utf-8", newline="\n") as f:
        for c in all_chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    summary = {"schema_version": 1, "created_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "selection": "12 A-share baijiu companies, FY2024 annual reports, CNINFO originals",
               "total": sum(x["chunk_count"] for x in doc_stats),
               "text_chunks": sum(x["text_chunks"] for x in doc_stats),
               "table_chunks": sum(x["table_chunks"] for x in doc_stats),
               "pdf_pages": sum(x["pages"] for x in doc_stats),
               "tables": sum(x["tables"] for x in doc_stats),
               "table_rows": sum(x["table_rows"] for x in doc_stats),
               "second_pass_s": round(time.time() - started, 1),
               "chunk_parameters": {"target_chars": 800, "overlap_chars": 120,
                                    "table_policy": "fixed 800-char budget, header repeated, rows never split"},
               "per_report": doc_stats}
    (EXTRACTION if not only else PROCESSED / "extraction_dev.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (PROCESSED / "extraction_manifest_2024.json").write_text(
        json.dumps(reports, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ["total", "text_chunks", "table_chunks", "pdf_pages", "tables", "table_rows", "second_pass_s"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
