"""Render eval/results.json as a readable, per-question audit trail."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROUTES = [("hybrid", "混合 RRF"), ("bm25", "BM25"), ("dense", "哈希 TF-IDF 向量")]


def page_label(hit: dict) -> str:
    page = hit.get("page")
    return f'{hit.get("company", "?")} p.{page if page is not None else "—"}'


def main() -> None:
    spec = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    result = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
    questions = spec["questions"]
    by_qr = {(r["qid"], r["route"]): r for r in result["records"]}
    out = [
        "# 逐题评测记录（可复查）",
        "",
        "由 `python eval/make_review.py` 从 `eval/results.json` 生成。",
        "每条记录保留**初始检索 Top-5**（切块 id、公司、页）、初检所需的证据覆盖、"
        "最终是否正确、判决失败原因，以及数字题的核验补检证据。",
        "",
        "> 初始召回只数首次进入 Top-5 的块。数字题的核验补检、全景题的逐家补检不计入初检召回；"
        "因此「答对率」不等于「一次 Top-5 就找全」。",
        "",
        f"本次运行：`{result['model']}` / `{result['backend']}`，{result['seconds']} 秒。",
        "",
        "## 汇总",
        "",
        "| 路线 | 正确 | 初始 Top-5 所需证据平均召回 |",
        "|---|---:|---:|",
    ]
    for route, title in ROUTES:
        rows = [r for r in result["records"] if r["route"] == route]
        correct = sum(bool(r["correct"]) for r in rows)
        recall = sum(r["initial_required_recall_pct"] for r in rows) / len(rows)
        out.append(f"| {title} | {correct}/{len(rows)} | {recall:.1f}% |")
    for q in questions:
        qid = q["id"]
        gold = "、".join(
            f'{g["company"]} p.{g["page"]}' if g.get("page") is not None else f'{g["company"]}（12家）'
            for g in q["gold_pages"]
        )
        out += [
            "",
            f"## {qid} · {q['type']}",
            "",
            f"**问：** {q['question']}",
            "",
            f"**参考答案：** {q['expected_answer']}",
            "",
            f"**标注证据页：** {gold}",
            "",
            "| 路线 | 正确 | 状态 | 初始 Top-5（公司 页 · 块 id） | 初始所需证据 | 失败原因 |",
            "|---|---|---|---|---:|---|",
        ]
        for route, title in ROUTES:
            r = by_qr[(qid, route)]
            hits = "<br>".join(
                f'{page_label(h)} · `{h["chunk_id"]}`' for h in r["initial_top5"]
            ) or "—"
            reasons = "；".join(r["fail_reasons"]) or "—"
            recall = f'{r["initial_required_recall_pct"]:.0f}%'
            ok = "✅" if r["correct"] else "❌"
            out.append(f"| {title} | {ok} | {r['status']} | {hits} | {recall} | {reasons} |")
        for route, title in ROUTES:
            r = by_qr[(qid, route)]
            if r["correct"]:
                continue
            out += [
                "",
                f"**{title} 为什么错：** {r['answer_text'] or '（空）'} "
                f"（{r['status']}；缺：{'；'.join(r['fail_reasons']) or '—'}）",
            ]
        for route, title in ROUTES:
            r = by_qr[(qid, route)]
            extra = r.get("final_evidence") or []
            if extra and any(
                (h.get("chunk_id"), h.get("page")) not in
                {(x.get("chunk_id"), x.get("page")) for x in r["initial_top5"]}
                for h in extra
            ):
                out.append(
                    f"- {title} 的核验/补检证据（不全在初检 Top-5）："
                    + "、".join(f'{page_label(h)} `{h["chunk_id"]}`' for h in extra)
                )
    (HERE / "question_review.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("wrote eval/question_review.md")


if __name__ == "__main__":
    main()
