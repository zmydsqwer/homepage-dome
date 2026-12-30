/* No framework, no CDN. All answer/evidence text is inserted with textContent. */
const $ = (id) => document.getElementById(id);
const state = {last: null};

const companyNames = ["贵州茅台","五粮液","泸州老窖","山西汾酒","洋河股份","古井贡酒","今世缘","迎驾贡酒","口子窖","舍得酒业","水井坊","老白干酒"];
const examples = [
  {q:"贵州茅台2024年营业收入和归母净利润分别是多少？", short:"茅台营收与净利"},
  {q:"泸州老窖2024年研发投入金额和占营业收入的比例是多少？", short:"泸州老窖研发"},
  {q:"洋河股份2024年营业收入下降，年报怎么解释？", short:"洋河为何下滑"},
  {q:"2024年12家白酒公司中，营业总收入最高和最低的是哪两家？", short:"全景 · 营收之最"},
  {q:"2024年12家白酒公司营业总收入合计是多少？", short:"全景 · 营收合计"},
];

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

function fillControls(payload) {
  const scope = $("scope");
  if (scope.options.length === 1 && payload.companies) {
    for (const name of payload.companies) {
      const opt = document.createElement("option");
      opt.value = name; opt.textContent = name;
      scope.appendChild(opt);
    }
  }
  if (payload.stats) {
    $("stat-docs").textContent = payload.stats.companies;
    $("stat-pages").textContent = Number(payload.stats.pdf_pages).toLocaleString("zh-CN");
    $("stat-chunks").textContent = Number(payload.stats.chunks).toLocaleString("zh-CN");
  }
}

async function apiAsk(question, retriever, scope) {
  const res = await fetch("/api/ask", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({question, retriever, company: scope || null})});
  const body = await res.json();
  if (!res.ok || body.error) throw new Error(body.error || ("HTTP " + res.status));
  return body;
}

function renderAnswer(data) {
  $("answer-text").textContent = data.answer.text || "";
  const bullets = $("answer-bullets");
  bullets.replaceChildren();
  for (const b of (data.answer.bullets || [])) {
    const div = el("div", "answer-bullet");
    div.appendChild(el("b", "", b.company + "："));
    div.appendChild(document.createTextNode(b.text));
    bullets.appendChild(div);
  }
  $("answer-caveat").textContent = data.answer.caveat || "";
  const row = $("citation-row");
  row.replaceChildren();
  for (const c of (data.citations || [])) {
    const a = el("a", "citation-chip");
    a.href = c.url; a.target = "_blank"; a.rel = "noopener";
    a.title = c.chunk_id;
    a.appendChild(document.createTextNode(c.label));
    a.appendChild(el("span", "", "原文 ↗"));
    row.appendChild(a);
  }
  $("answer-mode").textContent = data.answer.kind || "抽取式短答";
  $("route-summary").textContent = data.route_summary || "";
  const pipe = $("route-pipeline");
  pipe.replaceChildren();
  const parts = data.route_steps || [];
  parts.forEach((p, i) => {
    if (i) pipe.appendChild(el("span", "pipe-arrow", "→"));
    const pill = el("span", "pipe");
    pill.appendChild(el("span", "dot " + (p.cls || ""), ""));
    pill.appendChild(document.createTextNode(p.text));
    pipe.appendChild(pill);
  });
}

function renderHits(hits, retriever, label) {
  const list = $("hits");
  list.replaceChildren();
  for (const h of hits) {
    const card = el("article", "hit");
    const top = el("div", "hit-top");
    top.appendChild(el("div", "hit-rank", String(h.rank).padStart(2,"0")));
    const title = el("div", "hit-title", h.company);
    title.appendChild(el("small", "", "2024 年报 · 第 " + h.page + " 页"));
    top.appendChild(title);
    const badges = el("div", "hit-badges");
    badges.appendChild(el("span", "badge " + h.kind, h.kind === "table" ? "表格" : "文字"));
    const a = el("a", "hit-open", "PDF 原文 ↗");
    a.href = h.url; a.target = "_blank"; a.rel = "noopener";
    badges.appendChild(a);
    top.appendChild(badges);
    card.appendChild(top);

    const body = el("div", "hit-body", h.display_text);
    card.appendChild(body);
    const bottom = el("div", "hit-bottom");
    bottom.appendChild(el("code", "", h.chunk_id));
    const section = el("span", "", h.section.length > 33 ? h.section.slice(0,33) + "…" : h.section);
    bottom.appendChild(section);
    const more = el("button", "more-btn", "展开全文");
    more.type = "button";
    more.addEventListener("click", () => {
      body.classList.toggle("expanded");
      more.textContent = body.classList.contains("expanded") ? "收起" : "展开全文";
    });
    bottom.appendChild(more);
    const ranks = el("span", "ranks", "BM25 " + (h.bm25_rank ? "#"+h.bm25_rank : "—") + " · 向量 " + (h.dense_rank ? "#"+h.dense_rank : "—"));
    bottom.appendChild(ranks);
    card.appendChild(bottom);
    list.appendChild(card);
  }
  const order = retriever === "hybrid" ? "按 RRF 融合名次排序" : (retriever === "bm25" ? "按 BM25 名次排序" : "按向量相似度排序");
  const extra = hits.filter((h) => h.stage === "补检").length;
  let subtitle;
  if (extra) {
    subtitle = "初始 Top " + (hits.length - extra) + " + 补检 " + extra + " 条 · 点击可看原文";
  } else if (label && label.includes("逐家取证")) {
    subtitle = label + " · 点击可看原文";
  } else {
    subtitle = "Top " + hits.length + " · " + order + " · 点击可看原文";
  }
  $("evidence-subtitle").textContent = subtitle;
}

async function ask(question, retriever, scope) {
  const result = $("result");
  $("empty-state").classList.add("hidden");
  result.classList.remove("hidden");
  $("answer-text").textContent = "";
  $("answer-bullets").replaceChildren();
  $("citation-row").replaceChildren();
  $("answer-caveat").textContent = "";
  $("hits").replaceChildren();
  $("route-summary").textContent = "";
  $("route-pipeline").replaceChildren();
  $("answer-mode").textContent = "检索中…";
  const loading = el("div", "loading");
  loading.appendChild(el("div", "loader"));
  loading.appendChild(document.createTextNode("正在把问题交给 BM25 和向量，再把证据摆上桌…"));
  $("hits").appendChild(loading);
  $("submit-btn").disabled = true;
  try {
    let data;
    try { data = await apiAsk(question, retriever, scope); }
    catch (err) { data = await apiAsk(question, "bm25", scope); data.answer.caveat = (data.answer.caveat || "") + "（原检索请求失败，本次已改用 BM25。）"; }
    state.last = data;
    renderAnswer(data);
    renderHits(data.hits, retriever, data.evidence_label);
    $("submit-btn").disabled = false;
    history.replaceState(null, "", "?q=" + encodeURIComponent(question) + "&mode=" + encodeURIComponent(retriever) + (scope ? "&scope=" + encodeURIComponent(scope) : ""));
  } catch (err) {
    $("answer-mode").textContent = "查询失败";
    $("hits").replaceChildren();
    const e = el("div", "error-card", "查询失败：" + err.message + "。请检查本地索引是否已构建（README 的“重新构建”）。");
    $("hits").appendChild(e);
    $("submit-btn").disabled = false;
  }
}

let boot = null;
async function main() {
  try {
    const r = await fetch("/api/status");
    boot = await r.json();
    fillControls(boot);
  } catch (e) { /* The form still works; errors show on submit. */ }
  const ex = $("examples");
  ex.appendChild(el("span", "examples-label", "试一句"));
  examples.forEach((item) => {
    const b = el("button", "example", item.short);
    b.type = "button";
    b.title = item.q;
    b.addEventListener("click", () => { $("question").value = item.q; ask(item.q, $("retriever").value, $("scope").value); });
    ex.appendChild(b);
  });
  $("ask-form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    const q = $("question").value.trim();
    if (q) ask(q, $("retriever").value, $("scope").value);
  });
  const params = new URLSearchParams(location.search);
  if (params.get("q")) {
    $("question").value = params.get("q");
    $("retriever").value = params.get("mode") || "hybrid";
    $("scope").value = params.get("scope") || "";
    ask(params.get("q"), $("retriever").value, $("scope").value);
  }
}
main();
