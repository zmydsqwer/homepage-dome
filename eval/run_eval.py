"""Run the ten frozen questions through all three retrieval routes and save the audit trail.

    python eval/run_eval.py

This does not tune questions or grading rules per route.  Correctness is checked
against the hand-verified answer text with explicit numeric / keyword predicates.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from finrag.answer import FACTS, answer_question  # noqa: E402
from finrag.paths import EVAL, PROCESSED, ROOT as PROJECT  # noqa: E402
from finrag.retrieval import HybridIndex, load_chunks  # noqa: E402


def load_index() -> HybridIndex:
    import numpy as np
    chunks = load_chunks()
    emb = np.load(PROCESSED / "embeddings.npy")
    meta = json.loads((PROCESSED / "index_meta.json").read_text(encoding="utf-8"))
    return HybridIndex(chunks, emb, cache_dir=PROJECT / ".models", model_name=meta["model"])


def grade(q: dict[str, Any], out: dict[str, Any]) -> tuple[bool, list[str]]:
    text = out["answer"].get("text", "") + "\n" + "\n".join(
        b.get("company", "") + " " + b.get("text", "") for b in out["answer"].get("bullets", []))
    reasons = []
    for token in q.get("checks", {}).get("all", []):
        if token not in text:
            reasons.append(f"missing answer token: {token}")
    for group in q.get("checks", {}).get("groups", []):
        if not any(token in text for token in group):
            reasons.append("missing any of: " + " / ".join(group))
    for token in q.get("checks", {}).get("not_all", []):
        if token in text:
            reasons.append(f"unexpected extra company/token: {token}")
    # Unsupported / insufficient is not a correct answer, even if a repair would later succeed.
    if out["answer"]["status"] not in {"answered", "excerpt"}:
        reasons.append("answer status=" + out["answer"]["status"])
    return (len(reasons) == 0), reasons


def pages_key(p: dict[str, Any]) -> tuple[str, int]:
    return (p["company"], int(p["page"]))


def run(routes: list[str], output: Path) -> dict[str, Any]:
    questions = json.loads((EVAL / "questions.json").read_text(encoding="utf-8"))["questions"]
    index = load_index()
    all_pages = [{"company": f["name"], "page": f["financial_page"]} for f in FACTS]
    started = time.time()
    records: list[dict[str, Any]] = []
    for q in questions:
        required = all_pages if "跨公司" in q["type"] else q["gold_pages"]
        required_keys = {pages_key(p) for p in required}
        for route in routes:
            out = answer_question(index, q["question"], retriever=route)
            ok, reasons = grade(q, out)
            diag = out["diagnostics"]
            init = diag.get("initial_top5", [])
            init_keys = {pages_key(p) for p in init}
            covered = sorted(f"{c} p{p}" for c, p in (required_keys & init_keys))
            ans_text = out["answer"].get("text", "")
            bullet_text = " ".join(b.get("company", "") + " " + b.get("text", "") for b in out["answer"].get("bullets", []))
            rec = {
                "qid": q["id"], "type": q["type"], "question": q["question"], "route": route,
                "correct": ok, "fail_reasons": reasons if not ok else [],
                "status": out["answer"]["status"], "answer_text": ans_text, "bullet_text": bullet_text,
                "caveat": out["answer"].get("caveat", ""), "kind": out["answer"].get("kind", ""),
                "required_pages_count": len(required_keys), "initial_gold_pages_covered": covered,
                "initial_required_recall_pct": round(100 * len(required_keys & init_keys) / len(required_keys), 1),
                "initial_full_recall": required_keys <= init_keys,
                "initial_top5": init,
                "initial_citations": [{"chunk_id": h["chunk_id"], "company": h["company"], "page": h["page"]} for h in out["hits"] if h.get("stage") == "initial"],
                "final_evidence": diag.get("evidence", []),
                "final_hits_count": len(out["hits"]),
                "final_hits": [{"chunk_id": h["chunk_id"], "company": h["company"], "page": h["page"], "kind": h["kind"], "stage": h.get("stage", "")} for h in out["hits"]],
                "route_summary": out["route_summary"], "diagnostics": diag,
            }
            records.append(rec)
            print(f"{q['id']} {route:6} correct={ok!s:5} status={rec['status']:12} "
                  f"initialRecall={len(required_keys & init_keys)}/{len(required_keys)} "
                  f"| {reasons[:1]}", flush=True)
    meta = json.loads((PROCESSED / "index_meta.json").read_text(encoding="utf-8"))
    result = {"schema_version": 1, "run_at_unix": int(time.time()), "seconds": round(time.time() - started, 1),
              "model": meta.get("model"), "backend": meta.get("backend"), "routes": routes, "records": records}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote", output)
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--routes", default="hybrid,bm25,dense")
    ap.add_argument("--output", default=str(EVAL / "results.json"))
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    run(args.routes.split(","), Path(args.output))
