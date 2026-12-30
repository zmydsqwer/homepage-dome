"""Read-only diagnostics: where did the hand-checked page rank?

    python eval/diagnose_retrieval.py --qid Q04 --kinds text

Demonstrates why an initial Top-5 can miss a page even though a later,
company-scoped lookup recovers it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from finrag.retrieval import HybridIndex, load_chunks  # noqa: E402
from finrag.paths import EVAL, PROCESSED  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qid", default="Q04")
    ap.add_argument("--k", type=int, default=12)
    ap.add_argument("--kinds", default="")
    ap.add_argument("--min-chars", type=int, default=0)
    ap.add_argument("--show-body", action="store_true")
    args = ap.parse_args()
    import numpy as np
    meta = json.loads((PROCESSED / "index_meta.json").read_text(encoding="utf-8"))
    ix = HybridIndex(load_chunks(), np.load(PROCESSED / "embeddings.npy"), model_name=meta["model"])
    qs = json.loads((EVAL / "questions.json").read_text(encoding="utf-8"))["questions"]
    q = next(x for x in qs if x["id"] == args.qid)
    kinds = args.kinds.split(",") if args.kinds else None
    for route in ("bm25", "dense", "hybrid"):
        result = ix.search(q["question"], k=args.k, kinds=kinds, min_chars=args.min_chars or None,
                           retriever=route)
        print(route.upper())
        for rank, h in enumerate(result["hits"], 1):
            print(f"  {rank:2} {h['company']} p{h['page']} {h['kind']} score={h['score']} {h['section']}")
            if args.show_body:
                print("     ", repr(h["text"][:360]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
