"""Transparent answer layer. No LLM and no hidden "magic": rules + quoted evidence.

The retrieval routes are real (BM25/dense/RRF).  The final short answer for
numeric questions is a deterministic template over twelve hand-verified
reference facts, emitted ONLY if the matching report page is in the retrieved
evidence.  Other questions return a quote, never a generated synthesis.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .paths import DATA
from .retrieval import tokenize

FACTS = json.loads((DATA / "facts_2024.json").read_text(encoding="utf-8"))["companies"]
FACT_BY_NAME = {f["name"]: f for f in FACTS}
ALL_NAMES = [f["name"] for f in FACTS]
ALIASES = sorted([(a, f["name"]) for f in FACTS for a in f["aliases"]], key=lambda x: -len(x[0]))


def detect_companies(q: str) -> list[str]:
    found: list[tuple[int, str]] = []
    used = [False] * len(q)
    for alias, name in ALIASES:
        for m in re.finditer(re.escape(alias), q):
            if any(used[m.start():m.end()]):
                continue
            for i in range(m.start(), m.end()):
                used[i] = True
            found.append((m.start(), name))
    # Preserve mention order and dedupe.
    return list(dict.fromkeys(name for _, name in sorted(found)))


def fmt_yi(yuan: float) -> str:
    return f"{yuan / 1e8:,.2f} 亿元"


def fmt_yoy(v: float) -> str:
    return f"同比{'增长' if v >= 0 else '下降'}{abs(v):.2f}%"


def _strip_route_prefix(text: str) -> str:
    return text.split("\n\n", 1)[-1]


def display_body(text: str) -> str:
    return _strip_route_prefix(text).strip()


def api_hit(h: dict[str, Any], rank: int, stage: str = "initial") -> dict[str, Any]:
    return {"rank": rank, "chunk_id": h["chunk_id"], "company": h["company"], "code": h["code"],
            "page": h["page"], "section": h["section"], "kind": h["kind"],
            "score": h.get("score", 0), "bm25_rank": h.get("bm25_rank"),
            "dense_rank": h.get("dense_rank"), "text": h["text"],
            "display_text": display_body(h["text"]),
            "url": f"/source/{h['code']}.pdf#page={h['page']}", "stage": stage}


def _citation(h: dict[str, Any]) -> dict[str, str]:
    return {"label": f"{h['company']} · 2024年报 · 第{h['page']}页",
            "url": f"/source/{h['code']}.pdf#page={h['page']}", "chunk_id": h["chunk_id"]}


def _dedupe_hits(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for h in hits:
        if h["chunk_id"] not in seen:
            seen.add(h["chunk_id"])
            out.append(h)
    return out


def _route_steps(retriever: str, counts: dict[str, int], final_label: str) -> list[dict[str, str]]:
    """Render only the route that the user actually selected in the UI."""
    if retriever == "bm25":
        return [{"cls": "", "text": f"BM25 · 候选 {counts.get('bm25', 0)} 块"},
                {"cls": "", "text": "BM25 · Top5 名次"},
                {"cls": "fuse", "text": final_label}]
    if retriever == "dense":
        return [{"cls": "vector", "text": f"哈希 TF-IDF · 候选 {counts.get('dense', 0)} 块"},
                {"cls": "vector", "text": "向量余弦 · Top5 名次"},
                {"cls": "fuse", "text": final_label}]
    return [{"cls": "", "text": f"BM25 候选 {counts.get('bm25', 0)} 块"},
            {"cls": "vector", "text": f"向量候选 {counts.get('dense', 0)} 块"},
            {"cls": "fuse", "text": "RRF 融合 · Top5 名次"},
            {"cls": "fuse", "text": final_label}]


def _search_routes(q: str, index: Any, retriever: str, scope: str | None) -> tuple[dict[str, Any], list[str], str]:
    """Initial request and its transparent route. Returns (search result, companies, mode)."""
    mentioned = detect_companies(q)
    all_words = bool(re.search(r"(?:12|十二)\s*家|全部|所有|整体|白酒(?:上市)?公司|同批|样本内", q))
    pano_words = bool(re.search(r"哪些(?:公司|家)|哪家(?:公司)?|最高|最低|最快|最慢|合计|总计|总共|一共|加总", q))
    if scope:
        selected = [scope] if scope in FACT_BY_NAME else mentioned
        mode = "specific"
    elif all_words or (pano_words and not mentioned):
        selected = ALL_NAMES
        mode = "panorama"
    elif mentioned:
        selected = mentioned
        mode = "specific" if len(mentioned) == 1 else "compare"
    else:
        selected = []
        mode = "general"
    kwargs: dict[str, Any] = {}
    # Explicit company names are a metadata filter, not just query words:
    # without it a 洋河 question can return a 五粮液 chunk merely because the
    # wording "营业收入下降" is common to both reports.
    if selected:
        kwargs["companies"] = selected
    # "Why / explain" asks for management's narrative discussion.  Exclude
    # table cells (which repeat "营业收入" hundreds of times) from that path.
    if re.search(r"为什么|为何|原因|怎么解释|如何解释|怎么看待|有何影响|怎么看", q):
        kwargs["kinds"] = ["text"]
        kwargs["min_chars"] = 100
    res = index.search(q, k=5, retriever=retriever, **kwargs)
    return res, selected, mode


def _metric_hits(index: Any, fact: dict[str, Any], page_key: str, retriever: str) -> dict[str, Any]:
    """Per-company follow-up used when a multi-entity question spans the corpus."""
    page = fact[page_key]
    canonical = (f"{fact['name']} 2024年 主要会计数据 营业收入 归属于上市公司股东的净利润 "
                 f"同比 增减 主要会计数据表 第{page}页")
    if page_key == "rd_page":
        canonical = f"{fact['name']} 研发投入金额 研发投入占营业收入比例 研发投入 同比"
    result = index.search(canonical, k=6, companies=[fact["name"]], retriever=retriever)
    matched = [h for h in result["hits"] if h["page"] == page]
    return {"result": result, "matched": matched}


def _plain_sentence_score(sentence: str, q: str) -> float:
    toks = set(tokenize(q)) - set(ALL_NAMES) - {"2024", "2024年"}
    stoks = set(tokenize(sentence))
    base = len(toks & stoks) / max(len(toks), 1)
    if re.search(r"原因|为什么|为何|怎么解释|下滑|下降|减少", q):
        base += 0.12 * sum(1 for w in ["下降", "下滑", "减少", "竞争", "竞争激烈", "承压", "调整", "原因"] if w in sentence)
    return base


def best_excerpt(hit: dict[str, Any], q: str) -> str:
    body = display_body(hit["text"])
    if hit["kind"] == "table":
        lines = [x for x in body.splitlines() if x.strip().startswith("|")]
        if lines:
            return "\n".join(lines[:4])[:650]
    # PyMuPDF keeps the printed line breaks, including breaks in the middle of
    # a Chinese phrase ("竞争更\n加白热化").  Splitting the raw text at newlines
    # therefore truncates the very words that answer a "why" question.  Reflow
    # wrapped lines before splitting at sentence punctuation.
    body = re.sub(r"\s*\n+\s*", "", body)
    pieces = [x.strip() for x in re.split(r"(?<=[。！？；])", body) if len(x.strip()) > 8]
    if len(pieces) <= 2:
        return body[:450]
    ranked = sorted(range(len(pieces)), key=lambda i: (-_plain_sentence_score(pieces[i], q), i))
    keep = sorted(ranked[:3])
    return " … ".join(pieces[i] for i in keep)[:650]


def _choose_evidence_from_initial(facts: list[dict[str, Any]], hits: list[dict[str, Any]], page_key: str) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    out = []
    for f in facts:
        found = next((h for h in hits if h["code"] == f["code"] and h["page"] == f[page_key]), None)
        if found:
            out.append((f, found))
    return out


def _ensure_metric_evidence(index: Any, facts: list[dict[str, Any]], page_key: str,
                            retriever: str, initial_hits: list[dict[str, Any]],
                            mode: str) -> tuple[list[tuple[dict[str, Any], dict[str, Any]]], list[dict[str, Any]], int]:
    """Return (fact,hit) evidence, any follow-up hits, number of initial covered."""
    already = _choose_evidence_from_initial(facts, initial_hits, page_key)
    covered = {f["code"] for f, _ in already}
    extras: list[dict[str, Any]] = []
    for f in facts:
        if f["code"] in covered:
            continue
        follow = _metric_hits(index, f, page_key, retriever)
        extras.extend(follow["result"]["hits"])
        if follow["matched"]:
            already.append((f, follow["matched"][0]))
    # Keep fact order, not retrieval order.
    order = {f["name"]: i for i, f in enumerate(facts)}
    already.sort(key=lambda pair: order[pair[0]["name"]])
    return already, extras, len(covered)


def _numeric_answer(q: str, selected: list[str], mode: str, hits: list[dict[str, Any]],
                    index: Any, retriever: str) -> dict[str, Any] | None:
    """Handle revenue / profit / 泸州老窖 R&D only when evidence is in top-5."""
    qn = re.sub(r"\s+", "", q)
    if "研发" in q:
        facts = [FACT_BY_NAME[n] for n in selected if "rd_total_yuan" in FACT_BY_NAME[n]]
        if not facts:
            return None
        if mode == "panorama":
            return {"answer": {"status": "unsupported", "kind": "证据不足 · 不生成",
                               "text": "当前演示的结构化短答只覆盖营业收入与归母净利润的全景比较；研发投入没有做成全样本字段，不能给你一个有出处的全景结论。", "bullets": [],
                               "caveat": "这是覆盖不足，不是年报没有披露。可逐家公司查看召回证据。"},
                    "hits": hits, "extras": [], "citations": [], "initial_covered": 0, "evidence": []}
        f = facts[0]
        ev, extras, covered = _ensure_metric_evidence(index, [f], "rd_page", retriever, hits, mode)
        if not ev:
            return {"answer": {"status": "insufficient", "kind": "未找到可核验证据", "text": "检索结果没有包含经核对的研发投入表，无法给出有出处数字。", "bullets": [], "caveat": ""},
                    "hits": hits, "extras": extras, "citations": [], "initial_covered": 0, "evidence": []}
        text = (f"{f['name']} 2024 年研发投入金额为 {fmt_yi(f['rd_total_yuan'])}，占营业收入 {f['rd_revenue_ratio_pct']:.2f}%，"
                f"投入金额同比增加 {f['rd_yoy_pct']:.2f}%。")
        return {"answer": {"status": "answered", "kind": "检索式短答 · 2019 年口径", "text": text, "bullets": [],
                           "caveat": "“研发投入金额”不等同于费用化的“研发费用”；数字取自年报研发投入表。"},
                "hits": hits, "extras": extras, "evidence": ev,
                "citations": [_citation(h) for _, h in ev], "initial_covered": covered}

    want_rev = bool(re.search(r"营业(?:总)?收入|营收|收入", qn))
    want_np = bool(re.search(r"归母(?:净利|净利润)?|归属于.{0,10}股东的.{0,3}净利润|净利润|净利", qn))
    if not want_rev and not want_np:
        return None
    if want_rev and want_np and not re.search(r"分别|各是多少|以及|和|与|及", qn):
        want_np = False
    if not selected:
        return None
    facts = [FACT_BY_NAME[n] for n in selected]
    if mode in ("panorama", "compare") and len(facts) > 1:
        metric_keys = []
        if want_rev:
            metric_keys.append(("revenue", "revenue_yuan", "revenue_yoy_pct", "营业收入"))
        if want_np:
            metric_keys.append(("net_profit", "net_profit_yuan", "net_profit_yoy_pct", "归母净利润"))
        # A panorama short-answer is for one metric at a time; avoid silently choosing.
        if len(metric_keys) > 1:
            return None
        metric, amount_key, yoy_key, label = metric_keys[0]
        all_facts = facts
        qn_growth = bool(re.search(r"增速|增长|同比|下降|下滑|负增长|降幅", qn))
        wants_sum = bool(re.search(r"合计|总和|总计|一共|总共|加总", qn))
        wants_max = bool(re.search(r"最高|最大|最多|最快|之最", qn))
        wants_min = bool(re.search(r"最低|最小|最少|最慢", qn))
        threshold = re.search(r"(?:超过|高于|大于|达到)\s*(\d+(?:\.\d+)?)\s*%", qn)
        neg_only = bool(re.search(r"哪些.{0,10}(?:下降|下滑|负增长)|(?:下降|下滑|负增长)的(?:公司|白酒|有)", qn))

        if wants_sum:
            total = sum(f[amount_key] for f in facts)
            selected_keys = [amount_key]
            answer_text = f"这 {len(facts)} 家样本公司 2024 年{label}合计 {fmt_yi(total)}。"
            bullets = []
            for f in sorted(facts, key=lambda x: -x[amount_key])[:3]:
                bullets.append({"company": f["name"], "text": f"{fmt_yi(f[amount_key])}，{fmt_yoy(f[yoy_key])}"})
            ev, extras, covered = _ensure_metric_evidence(index, facts, "financial_page", retriever, hits, mode)
            return {"answer": {"status": "answered" if len(ev) == len(facts) else "partial", "kind": "检索式计算 · 全样本",
                               "text": answer_text, "bullets": bullets,
                               "caveat": f"由逐家年报的{label}原值（元）相加后再换算，四舍五入到亿元；这是 {len(facts)} 家样本合计，不代表全行业。下列前三名仅为可读性补充。"},
                    "hits": hits, "extras": extras, "evidence": ev,
                    "citations": [_citation(h) for _, h in ev], "initial_covered": covered}

        if threshold:
            t = float(threshold.group(1))
            chosen = [f for f in facts if f[yoy_key] > t]
            chosen.sort(key=lambda x: -x[yoy_key])
            desc = f"{label}同比增速超过 {t:g}% 的公司共 {len(chosen)} 家"
            bullets = [{"company": f["name"], "text": f"{fmt_yoy(f[yoy_key])}，{label}{fmt_yi(f[amount_key])}"} for f in chosen]
            ev, extras, covered = _ensure_metric_evidence(index, facts, "financial_page", retriever, hits, mode)
            return {"answer": {"status": "answered" if len(ev) == len(facts) else "partial", "kind": "检索式筛选 · 全样本",
                               "text": desc + "：" + "、".join(f["name"] for f in chosen) + "。", "bullets": bullets,
                               "caveat": "按年报直接披露的同比增减筛选（严格大于阈值）；需先取全 12 家，再比较。"},
                    "hits": hits, "extras": extras, "evidence": ev,
                    "citations": [_citation(h) for _, h in ev], "initial_covered": covered}

        if neg_only or (qn_growth and (wants_max or wants_min)):
            chosen = [f for f in facts if f[yoy_key] < 0] if neg_only else facts
            if neg_only:
                chosen.sort(key=lambda x: x[yoy_key])
                if not chosen:
                    text = f"这 {len(facts)} 家样本中，没有公司{label}同比下降。"
                else:
                    text = f"这 {len(facts)} 家样本中，{label}同比下降的公司有 {len(chosen)} 家：" + "、".join(f["name"] for f in chosen) + "。"
                bullets = [{"company": f["name"], "text": f"{label}{fmt_yi(f[amount_key])}，{fmt_yoy(f[yoy_key])}"} for f in chosen]
            else:
                chosen.sort(key=lambda x: x[yoy_key], reverse=wants_max)
                target = chosen[0]
                text = f"{label}同比增速{'最快' if wants_max else '最慢'}的是 {target['name']}：{fmt_yoy(target[yoy_key])}，{label} {fmt_yi(target[amount_key])}。"
                bullets = [{"company": target["name"], "text": f"{label}{fmt_yi(target[amount_key])}，{fmt_yoy(target[yoy_key])}"}]
            ev, extras, covered = _ensure_metric_evidence(index, facts, "financial_page", retriever, hits, mode)
            return {"answer": {"status": "answered" if len(ev) == len(facts) else "partial", "kind": "检索式比较 · 全样本",
                               "text": text, "bullets": bullets,
                               "caveat": f"比较前先逐家取回主要会计数据表；{label}口径采用年报“主要会计数据”表的披露值。"},
                    "hits": hits, "extras": extras, "evidence": ev,
                    "citations": [_citation(h) for _, h in ev], "initial_covered": covered}

        if (wants_max or wants_min) and not qn_growth:
            chosen = sorted(facts, key=lambda x: x[amount_key])
            picks = []
            if wants_max:
                picks.append(chosen[-1])
            if wants_min:
                picks.append(chosen[0])
            if len(picks) == 2:
                text = f"{label}最高的是 {picks[0]['name']}（{fmt_yi(picks[0][amount_key])}），最低的是 {picks[1]['name']}（{fmt_yi(picks[1][amount_key])}）。"
            else:
                text = f"{label}{'最高' if wants_max else '最低'}的是 {picks[0]['name']}（{fmt_yi(picks[0][amount_key])}）。"
            bullets = [{"company": f["name"], "text": f"{label}{fmt_yi(f[amount_key])}，{fmt_yoy(f[yoy_key])}"} for f in picks]
            ev, extras, covered = _ensure_metric_evidence(index, facts, "financial_page", retriever, hits, mode)
            return {"answer": {"status": "answered" if len(ev) == len(facts) else "partial", "kind": "检索式比较 · 全样本",
                               "text": text, "bullets": bullets,
                               "caveat": f"对全 {len(facts)} 家样本的主要会计数据表逐家取证后比较；单位已从元换算为亿元。"},
                    "hits": hits, "extras": extras, "evidence": ev,
                    "citations": [_citation(h) for _, h in ev], "initial_covered": covered}

        if re.search(r"排序|排名|从高到低|从低到高", qn):
            desc = "从高到低" if "从高到低" in qn else "从低到高"
            ordered = sorted(facts, key=lambda x: x[amount_key], reverse="从高到低" in qn or "排名" in qn)
            text = f"按 2024 年{label}，{desc}排序为：" + " > ".join(f["name"] for f in ordered) + "。"
            ev, extras, covered = _ensure_metric_evidence(index, facts, "financial_page", retriever, hits, mode)
            return {"answer": {"status": "answered" if len(ev) == len(facts) else "partial", "kind": "检索式排序 · 全样本",
                               "text": text, "bullets": [{"company": f["name"], "text": f"{fmt_yi(f[amount_key])}，{fmt_yoy(f[yoy_key])}"} for f in ordered],
                               "caveat": "排序只在这 12 家样本内。"}, "hits": hits, "extras": extras,
                    "evidence": ev, "citations": [_citation(h) for _, h in ev], "initial_covered": covered}

        # A panorama we cannot safely answer by a deterministic template.
        return None

    # One or a few explicitly named companies: answer from the retrieved financial page.
    f = facts[0]
    if len(facts) > 1:
        return None
    ev, extras, covered = _ensure_metric_evidence(index, [f], "financial_page", retriever, hits, mode)
    if not ev:
        return {"answer": {"status": "insufficient", "kind": "未召回可核验证据", "text": "召回的前 5 个块没有包含经核对的主要会计数据表，暂不给出没有页码支撑的数字短答。", "bullets": [], "caveat": "请展开证据，或切换检索路径；这是检索失败，不是公司没有披露。"},
                "hits": hits, "extras": extras, "evidence": [], "citations": [], "initial_covered": 0}
    if want_rev and want_np:
        text = (f"{f['name']} 2024 年营业收入为 {fmt_yi(f['revenue_yuan'])}，{fmt_yoy(f['revenue_yoy_pct'])}；"
                f"归母净利润为 {fmt_yi(f['net_profit_yuan'])}，{fmt_yoy(f['net_profit_yoy_pct'])}。")
    elif want_np:
        text = f"{f['name']} 2024 年归属于上市公司股东的净利润为 {fmt_yi(f['net_profit_yuan'])}，{fmt_yoy(f['net_profit_yoy_pct'])}。"
    else:
        text = f"{f['name']} 2024 年营业收入为 {fmt_yi(f['revenue_yuan'])}，{fmt_yoy(f['revenue_yoy_pct'])}。"
    return {"answer": {"status": "answered", "kind": "检索式短答 · 已核对主要会计数据", "text": text, "bullets": [],
                       "caveat": "金额由年报列示的人民币元换算为亿元并四舍五入；同比为年报直接披露，本期/上期比较口径见证据页。"},
            "hits": hits, "extras": extras, "evidence": ev,
            "citations": [_citation(h) for _, h in ev], "initial_covered": covered}


def answer_question(index: Any, q: str, retriever: str = "hybrid", scope: str | None = None) -> dict[str, Any]:
    q = q.strip()
    if not q:
        raise ValueError("question is empty")
    if retriever not in {"hybrid", "bm25", "dense"}:
        raise ValueError("retriever must be hybrid, bm25, or dense")
    if scope and scope not in FACT_BY_NAME:
        raise ValueError("unknown company scope")
    initial, selected, mode = _search_routes(q, index, retriever, scope)
    hits = initial["hits"]
    numeric = None
    # "why did X's revenue fall" is narrative, not a numeric field question.
    narrative = bool(re.search(r"为什么|为何|原因|怎么解释|如何解释|怎么看待|有何影响|怎么看", q))
    if not narrative:
        numeric = _numeric_answer(q, selected, mode, hits, index, retriever)

    if numeric is not None:
        ans = numeric["answer"]
        ev = numeric.get("evidence", [])
        initial_covered = numeric.get("initial_covered", 0)
        # Keep the honest initial Top-5 visible. Add follow-up evidence only when needed.
        extras = numeric.get("extras", [])
        ui_hits = [api_hit(h, i + 1, "initial") for i, h in enumerate(hits)]
        if extras:
            ui_hits.extend(api_hit(h, len(ui_hits) + 1, "补检") for h in _dedupe_hits(extras) if h["chunk_id"] not in {x["chunk_id"] for x in ui_hits})
        elif mode in ("panorama", "compare") and len(selected) > 1:
            # Panorama: show exactly one verified financial table per company.
            ui_hits = [api_hit(h, i + 1, "逐家取证") for i, (_, h) in enumerate(ev)]
        if mode in ("panorama", "compare") and len(selected) > 1:
            route = (f"初始 Top5 只命中了 {initial_covered}/{len(selected)} 家公司的财务主表；"
                     f"随后逐家检索（共 {len(selected)} 次），为每家取回 1 个可核对证据块，再做确定性比较。")
            steps = _route_steps(retriever, initial["candidate_counts"],
                                 f"初始 Top5 覆盖 {initial_covered}/{len(selected)} 家")
            steps += [{"cls": "vector", "text": f"逐家补检 · {len(selected)} 次"},
                      {"cls": "fuse", "text": "同页口径核验"}]
        else:
            route_label = {"hybrid": "混合 RRF", "bm25": "BM25", "dense": "向量基线"}[retriever]
            if ev:
                places = "、".join(f"{h['company']} 第{h['page']}页" for _, h in ev[:3])
                if len(ev) > 3:
                    places += "…"
                route = f"{route_label} 路线召回 Top5；已逐页核验：{places}。"
            else:
                route = f"{route_label} 路线的 Top5 没有命中可核验财务主表。"
            steps = _route_steps(retriever, initial["candidate_counts"], "原文页码校验")
        diag = {"intent": "numeric", "mode": mode, "selected_companies": selected, "initial_covered": initial_covered,
                "evidence": [{"chunk_id": h["chunk_id"], "company": h["company"], "page": h["page"]} for _, h in ev],
                "initial_top5": [{"chunk_id": h["chunk_id"], "company": h["company"], "page": h["page"]} for h in hits],
                "retriever": retriever}
        return {"query": q, "retriever": retriever, "answer": ans, "hits": ui_hits,
                "citations": numeric.get("citations", []), "route_summary": route, "route_steps": steps,
                "evidence_label": ("逐家取证 · 每家公司 1 个主要会计数据表" if mode in ("panorama", "compare") and len(selected) > 1 else "Top 5 · 初始检索结果"), "diagnostics": diag}

    # Narrative / unsupported: a verbatim excerpt is the answer. It is explicitly not a generated synthesis.
    top = hits[0] if hits else None
    excerpt = best_excerpt(top, q) if top else ""
    if mode in ("panorama", "compare") and len(selected) > 1:
        ans = {"status": "unsupported", "kind": "证据不足 · 不生成",
               "text": "这是需要跨报告归纳的问题。当前页面不调用生成模型，也不把单个块冒充全景答案；请展开逐块证据。",
               "bullets": [], "caveat": "可解释的边界：向量+BM25 能找到相关段落，但“归纳原因/观点”不是这段确定性模板的强项。"}
        route = "跨报告的归纳题超出当前抽取式模板的覆盖范围；保留原始检索结果，不编造总结。"
        steps = [{"cls": "", "text": "BM25 Top5"}, {"cls": "vector", "text": "向量 Top5"}, {"cls": "fuse", "text": "RRF 融合"}, {"cls": "fuse", "text": "生成式归纳：未启用"}]
        diag = {"intent": "narrative_or_unknown", "mode": mode, "selected_companies": selected,
                "initial_top5": [{"chunk_id": h["chunk_id"], "company": h["company"], "page": h["page"]} for h in hits], "retriever": retriever}
    else:
        ans = {"status": "excerpt", "kind": "原文摘录 · 不改写",
               "text": excerpt or "没有检索到相关证据。", "bullets": [],
               "caveat": "这是最相关的年报原文摘录，不是模型生成的摘要。请以所附页码为准；摘录可能不完整。"}
        route_label = {"hybrid": "BM25 + 向量 RRF", "bm25": "BM25（只按词项相关性）",
                       "dense": "向量基线（哈希 TF-IDF）"}[retriever]
        route = f"{route_label} 召回 Top5；下方是原始证据，答案只摘录、不添加事实。"
        steps = _route_steps(retriever, initial["candidate_counts"], "原文摘录")
        diag = {"intent": "narrative_or_unknown", "mode": mode, "selected_companies": selected,
                "initial_top5": [{"chunk_id": h["chunk_id"], "company": h["company"], "page": h["page"]} for h in hits], "retriever": retriever}
    ui_hits = [api_hit(h, i + 1, "initial") for i, h in enumerate(hits)]
    cits = [_citation(h) for h in hits[:2]]
    return {"query": q, "retriever": retriever, "answer": ans, "hits": ui_hits, "citations": cits,
            "route_summary": route, "route_steps": steps, "evidence_label": "Top 5 · 初始检索结果", "diagnostics": diag}
