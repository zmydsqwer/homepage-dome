"""Pure-Python BM25 + FastEmbed dense search + reciprocal-rank fusion."""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

from .paths import CHUNKS, PROCESSED

STOPWORDS = set("的 了 和 与 及 在 是 为 对 中 有 也 都 而 及其 以及 公司 年度 报告 请 问 一下 怎么 如何 吗 呢 呀 哪家 哪个".split())
SPLIT_RE = re.compile(r"[A-Za-z0-9_.%+\-]+|[\u4e00-\u9fff]+")


def tokenize(text: str, search_mode: bool = True) -> list[str]:
    """Chinese search-mode segmentation, falling back to character bigrams.

    jieba is optional.  The bigram fallback keeps Chinese retrieval good
    without a 19 MB dictionary dependency, and numbers are never split.
    """
    try:
        import jieba
        jieba.setLogLevel(60)
    except Exception:
        jieba = None
    text = unicodedata.normalize("NFKC", text).lower()
    out: list[str] = []
    for piece in SPLIT_RE.findall(text):
        if re.fullmatch(r"[a-z0-9_.%+\-]+", piece):
            if piece not in STOPWORDS and len(piece) > 1:
                out.append(piece)
        else:
            if jieba is not None:
                words = jieba.lcut_for_search(piece) if search_mode else jieba.lcut(piece)
            else:
                # Overlapping bigrams for recall; every bigram is a BM25 term.
                words = [piece[i:i + 2] for i in range(len(piece) - 1)]
            out.extend(w.strip() for w in words if w.strip() and w.strip() not in STOPWORDS and len(w.strip()) > 1)
    return out


class BM25:
    def __init__(self, texts: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.doc_len = [0] * len(texts)
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.df: dict[str, int] = {}
        for i, text in enumerate(texts):
            terms = tokenize(text)
            self.doc_len[i] = len(terms)
            for term, tf in Counter(terms).items():
                self.postings[term].append((i, tf))
                self.df[term] = len(self.postings[term])
        self.N = len(texts)
        self.avgdl = (sum(self.doc_len) / self.N) if self.N else 1

    def scores(self, query: str) -> dict[int, float]:
        qterms = tokenize(query)
        scores: dict[int, float] = defaultdict(float)
        for term in dict.fromkeys(qterms):
            df = self.df.get(term, 0)
            if not df:
                continue
            idf = math.log(1 + (self.N - df + 0.5) / (df + 0.5))
            for i, tf in self.postings[term]:
                denom = tf + self.k1 * (1 - self.b + self.b * self.doc_len[i] / max(self.avgdl, 1e-9))
                scores[i] += idf * tf * (self.k1 + 1) / denom
        return dict(scores)

    def search(self, query: str, k: int = 10, allowed: set[int] | None = None) -> list[tuple[int, float]]:
        sc = self.scores(query)
        if allowed is not None:
            sc = {i: v for i, v in sc.items() if i in allowed}
        return sorted(sc.items(), key=lambda p: (-p[1], p[0]))[:k]


class Dense:
    def __init__(self, embeddings: Any, cache_dir: str | Path | None = None,
                 model_name: str = "BAAI/bge-small-zh-v1.5"):
        import numpy as np
        self.np = np
        self.matrix = np.asarray(embeddings, dtype=np.float32)
        self.model_name = model_name
        self.cache_dir = cache_dir
        self._model = None

    def _load(self) -> None:
        from fastembed import TextEmbedding
        args: dict[str, Any] = {"model_name": self.model_name}
        if self.cache_dir is not None:
            args["cache_dir"] = str(self.cache_dir)
        self._model = TextEmbedding(**args)

    def embed(self, texts: Iterable[str], batch_size: int = 24) -> Any:
        if self.model_name == "hashed-tfidf-v1":
            from .local_dense import embed_texts, load_vocab
            vocab = load_vocab(PROCESSED / "dense_vocab.json")
            return embed_texts(list(texts), vocab)
        if self._model is None:
            self._load()
        arr = self.np.asarray(list(self._model.embed(list(texts), batch_size=batch_size)), dtype=self.np.float32)
        # FastEmbed may have normalized already; do it defensively.
        norms = self.np.linalg.norm(arr, axis=1, keepdims=True)
        return arr / self.np.maximum(norms, 1e-12)

    def scores(self, query: str, allowed: set[int] | None = None) -> dict[int, float]:
        q = self.embed([query])[0]
        if allowed is None:
            s = self.matrix @ q
            return {int(i): float(v) for i, v in enumerate(s)}
        inds = sorted(allowed)
        s = self.matrix[inds] @ q
        return {i: float(v) for i, v in zip(inds, s)}

    def search(self, query: str, k: int = 10, allowed: set[int] | None = None) -> list[tuple[int, float]]:
        sc = self.scores(query, allowed)
        return sorted(sc.items(), key=lambda p: (-p[1], p[0]))[:k]


def load_chunks(path: Path = CHUNKS) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


class HybridIndex:
    """Lazy dense model, BM25 built at load. Indices always point to chunks."""

    def __init__(self, chunks: list[dict[str, Any]], embeddings: Any,
                 cache_dir: str | Path | None = None, model_name: str = "BAAI/bge-small-zh-v1.5"):
        self.chunks = chunks
        self.id_to_idx = {c["id"]: i for i, c in enumerate(chunks)}
        self.bm25 = BM25([c["text"] for c in chunks])
        self.dense = Dense(embeddings, cache_dir=cache_dir, model_name=model_name)
        if len(embeddings) != len(chunks):
            raise ValueError("embedding/chunk row count mismatch")

    def allowed(self, companies: Iterable[str] | None = None, kinds: Iterable[str] | None = None,
                min_chars: int | None = None) -> set[int] | None:
        if companies is None and kinds is None and not min_chars:
            return None
        cs = set(companies) if companies else None
        ks = set(kinds) if kinds else None
        return {i for i, c in enumerate(self.chunks)
                if (cs is None or c["company"] in cs) and (ks is None or c["kind"] in ks)
                and (not min_chars or c.get("chars", 0) >= min_chars)}

    def search(self, query: str, k: int = 5, companies: Iterable[str] | None = None,
               kinds: Iterable[str] | None = None, min_chars: int | None = None, rrf_k: int = 60,
               candidate_k: int = 60, retriever: str = "hybrid") -> dict[str, Any]:
        """Return final hits plus raw rankings for the audit trail.

        retriever: hybrid | bm25 | dense.  RRF fuses rank positions, not raw
        incomparable scores.  Companies is a metadata filter, not query text.
        """
        allowed = self.allowed(companies, kinds, min_chars=min_chars)
        bm = self.bm25.search(query, k=candidate_k, allowed=allowed)
        dn = self.dense.search(query, k=candidate_k, allowed=allowed) if retriever != "bm25" and len(self.dense.matrix) else []
        bm_all = bm if retriever in ("hybrid", "bm25") else []
        dn_all = dn if retriever in ("hybrid", "dense") else []
        fused: dict[int, float] = defaultdict(float)
        for arr in (bm_all, dn_all):
            for rank, (i, _) in enumerate(arr, start=1):
                fused[i] += 1.0 / (rrf_k + rank)
        if retriever == "bm25":
            final = bm_all
        elif retriever == "dense":
            final = dn_all
        else:
            final = sorted(fused.items(), key=lambda p: (-p[1], p[0]))

        def pack(i: int, score: float, source: str) -> dict[str, Any]:
            c = self.chunks[i]
            bmrank = next((r for r, (j, _) in enumerate(bm, 1) if j == i), None)
            dnrank = next((r for r, (j, _) in enumerate(dn, 1) if j == i), None)
            return {"index": i, "chunk_id": c["id"], "score": round(float(score), 6),
                    "company": c["company"], "code": c["code"], "page": c["page"],
                    "section": c["section"], "kind": c["kind"], "retriever": source,
                    "bm25_rank": bmrank, "dense_rank": dnrank,
                    "bm25_score": next((float(s) for j, s in bm if j == i), None),
                    "dense_score": next((float(s) for j, s in dn if j == i), None),
                    "text": c["text"]}

        hits = [pack(i, s, retriever) for i, s in final[:k]]
        raw = {"bm25": [pack(i, s, "bm25") for i, s in bm[:k]], "dense": [pack(i, s, "dense") for i, s in dn[:k]]}
        return {"query": query, "retriever": retriever, "k": k, "hits": hits, "raw": raw,
                "candidate_counts": {"bm25": len(bm), "dense": len(dn)}}
