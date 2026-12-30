"""Encode chunks once and save the dense matrix.

    python src/finrag/embed_index.py --model hashed-tfidf-v1

The hashed TF-IDF backend is dependency-free (numpy only).  The optional
FastEmbed/BGE backend is kept for environments where it can be installed.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from finrag.paths import CHUNKS, PROCESSED, ROOT  # noqa: E402
    from finrag.retrieval import Dense, load_chunks  # noqa: E402
else:
    from .paths import CHUNKS, PROCESSED, ROOT
    from .retrieval import Dense, load_chunks


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="BAAI/bge-small-zh-v1.5")
    ap.add_argument("--cache-dir", default=str(ROOT / ".models"))
    ap.add_argument("--batch", type=int, default=24)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    import numpy as np
    chunks = load_chunks(CHUNKS)
    texts = [c["text"] for c in chunks]
    if args.limit:
        texts = texts[:args.limit]
    t0 = time.time()
    print(f"encoding {len(texts)} chunks with {args.model}; first call may download model", flush=True)
    backend = "fastembed"
    if args.model == "hashed-tfidf-v1":
        from finrag.local_dense import LOCAL_MODEL, embed_texts, fit_idf, save_vocab
        backend = "hashed-tfidf"
        vocab = fit_idf(texts)
        save_vocab(vocab, PROCESSED / "dense_vocab.json")
        vectors = embed_texts(texts, vocab)
        print(f"hashed TF-IDF dense: {vectors.shape[1]} dims, vocab {len(vocab['idf'])}", flush=True)
    else:
        d = Dense(np.zeros((1, 1), dtype=np.float32), cache_dir=args.cache_dir, model_name=args.model)
        vectors = d.embed(texts, batch_size=args.batch)
    if not args.limit and len(vectors) != len(chunks):
        raise ValueError("not all chunks were encoded")
    PROCESSED.mkdir(parents=True, exist_ok=True)
    np.save(PROCESSED / "embeddings.npy", vectors.astype(np.float32))
    note = ("Dependency-free, offline hashed TF-IDF vector baseline (not a neural embedding)."
            if backend == "hashed-tfidf" else
            "Neural FastEmbed model; first use may download public weights into cache_dir.")
    meta = {"model": args.model, "backend": backend, "rows": int(vectors.shape[0]), "dim": int(vectors.shape[1]),
            "normalized": True, "seconds": round(time.time() - t0, 1),
            "chunks_file": "chunks.jsonl", "note": note}
    (PROCESSED / "index_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
