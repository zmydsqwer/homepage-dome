"""Dependency-free dense vectors: signed feature hashing of TF-IDF char n-grams.

This is the portable fallback for the dense route if FastEmbed / ONNX cannot
be installed in a locked-down environment.  It is a real vector index (cosine
similarity over a stored matrix), but is lexical rather than a neural encoder.
The report states which backend produced the numbers, so the distinction is
never concealed behind the word "embedding".
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

import numpy as np

from .retrieval import tokenize

LOCAL_MODEL = "hashed-tfidf-v1"


def _key(token: str, dim: int) -> tuple[int, float]:
    h = int.from_bytes(hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest(), "little")
    return h % dim, (1.0 if (h >> 63) == 0 else -1.0)


def fit_idf(texts: list[str]) -> dict[str, Any]:
    df: Counter[str] = Counter()
    for text in texts:
        df.update(set(tokenize(text)))
    n = len(texts)
    idf = {t: math.log((n + 1) / (d + 1)) + 1.0 for t, d in df.items()}
    return {"model": LOCAL_MODEL, "dim": 768, "rows": n, "idf": idf,
            "unknown_idf": math.log(n + 1) + 1.0,
            "note": "signed feature hashing of jieba/bigram TF-IDF; lexical dense fallback, not a neural encoder"}


def embed_texts(texts: Iterable[str], vocab: dict[str, Any]) -> np.ndarray:
    dim = int(vocab["dim"])
    idf = vocab["idf"]
    unknown = float(vocab["unknown_idf"])
    rows = list(texts)
    out = np.zeros((len(rows), dim), dtype=np.float32)
    for i, text in enumerate(rows):
        counts = Counter(tokenize(text))
        for token, tf in counts.items():
            j, sign = _key(token, dim)
            out[i, j] += sign * (1.0 + math.log(tf)) * idf.get(token, unknown)
        norm = float(np.linalg.norm(out[i]))
        if norm > 0:
            out[i] /= norm
    return out


def save_vocab(vocab: dict[str, Any], path: Path) -> None:
    path.write_text(json.dumps(vocab, ensure_ascii=False), encoding="utf-8")


def load_vocab(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))
