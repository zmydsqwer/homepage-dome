# 灯下读财报 · FinRAG

第三周作业 **方向 A**：把 12 家 A 股白酒公司的 2024 年年报做成一个能提问、答案带出处的本地问答知识库。

![FinRAG 问答页面静态渲染：洋河股份营收下降原因，BM25 Top-1 命中原文](deliverables/FinRAG_narrative.png)

> 同一批财报里，**数字与证据定位适合建库**；反复出现的口径与表达可以再考虑微调。
> 本次只做方向 A；不调用外部大模型或 API，也没有训练模型。

## 1. 交付物在哪里

| 交付物 | 位置 |
|---|---|
| 一页结论（PDF，A4 单页） | [`deliverables/FinRAG_summary.pdf`](deliverables/FinRAG_summary.pdf)（由 [`eval/make_conclusion.py`](eval/make_conclusion.py) 按最终评测数生成） |
| 问答页面两张图 | [`deliverables/FinRAG_narrative.png`](deliverables/FinRAG_narrative.png)（BM25 答对 Q04）；[数字问答图](deliverables/FinRAG_numeric.png)。**由真实 `/api/ask` JSON 按页面样式静态渲染**，源数据在 [`deliverables/ui_samples/`](deliverables/ui_samples/) |
| 10 道题、标注页与答案 | [`eval/questions.json`](eval/questions.json) |
| 逐题记录：召回块、对错、错因 | [`eval/question_review.md`](eval/question_review.md)（由 `eval/results.json` 生成） |
| 完整逐题结果（可机读） | [`eval/results.json`](eval/results.json) |
| 下载脚本、manifest 与年报出处 | [`src/finrag/download_reports.py`](src/finrag/download_reports.py)、[`data/reports/annual_reports_2024.json`](data/reports/annual_reports_2024.json) |
| 可运行代码 | [`src/finrag/`](src/finrag/)、[`web/`](web/) |

## 2. 结果先看

10 道题中：5 道单公司数字题、1 道单公司叙事题、4 道跨公司全景题。三条检索路线共用同一批块、同一套证据核对和短答逻辑。

| 初始检索路线 | 单公司数字（5） | 单公司叙事（1） | 跨公司全景（4） | 最终答对 | 初始 Top-5 所需证据平均召回 |
|---|---:|---:|---:|---:|---:|
| BM25 | 5/5 | 1/1 | 4/4 | **10/10** | **30.0%** |
| 混合 RRF | 5/5 | 0/1 | 4/4 | 9/10 | 20.0% |
| 哈希 TF-IDF 向量（非神经） | 5/5 | 0/1 | 4/4 | 9/10 | 20.0% |

**这里的「答对」不是「Top-5 一次召回了全部证据」。** 初始 Top-5 只统计第一次检索：

- 初始平均召回：混合 20%、BM25 30%、向量 20%。4 道全景题的初始 Top-5 都覆盖不了 12 家公司（0%）。
- 数字题答对靠「初始检索 → 证据核对 → 查不到的指标逐家补检」。Q01/Q05/Q06 的标注页没有出现在初检 Top-5，最终由核验补检找回；所以不能把数字题的 5/5 当成纯 Top-5 的功劳。
- 全景题答对靠显式的公司覆盖清单与逐家补检，再从已对页核过的结构化主要会计数据做极值/筛选/排序/求和，不是把 12 份年报塞进一个 prompt。
- 唯一翻车的是 Q04 的混合与向量路线；BM25 Top-1 找到了洋河 p.13 的原文段落，答对。

### 哪类题适合建库，哪类要谨慎

1. **精确数值、可验算的比较/排序：适合建库。** 证据是某个表行或段落；库负责定位、列出处，确定性核验负责算对。不能靠微调让模型「记住」会变的数字。
2. **需要引用原话的开放式解释：更适合检索，不是纯向量。** BM25 的精确词项救回 Q04；RRF 等权融合把泛泛的财务/审计套话排到前面（洋河 p.170/p.2/p.42），掩盖唯一的 p.13。这里只验证了词法向量基线，**不代表所有神经语义 embedding**。
3. **跨 12 家的全景统计：RAG 要加「覆盖计划」，最好上结构化字段。** 每家公司单独查，再按同一口径聚合；否则 Top-5 装不下 12 家，单次向量检索必翻车。
4. **微调适合什么：** 年报里稳定、反复出现的「董秘口径/措辞」可能适合微调；精确数字、新事实、可追责引用仍应走库。本项目没有做 B，也没有证据声称微调数字题更好。

完整错因、每题 Top-5 块 id 和失败判据都在逐题记录中。一页结论见 [`FinRAG_summary.pdf`](deliverables/FinRAG_summary.pdf)，细节在这里可复查。

## 3. 数据和索引

**行业：** 白酒。**期间：** 2024 年年度报告。**来源：** 巨潮资讯网（CNINFO）公开披露接口；每份文件的公告标题、公告日、URL、SHA-256 在 manifest 中。

12 家：贵州茅台、五粮液、泸州老窖、山西汾酒、洋河股份、古井贡酒、今世缘、迎驾贡酒、口子窖、舍得酒业、水井坊、老白干酒。

已构建索引的规模（`GET /api/status` 和 [`index_meta.json`](data/processed/index_meta.json)）：

| 项目 | 数量 |
|---|---:|
| 公司 / 年报 | 12 家 / 12 份 |
| PDF 页 | 2,235 |
| 表格 | 3,423；29,609 个表行（含表头行） |
| 切块总数 | 8,993 = 4,580 文字 + 4,413 表格 |
| 向量基线 | `hashed-tfidf-v1`，768 维归一化，词表在 [`dense_vocab.json`](data/processed/dense_vocab.json) |
| 向量矩阵 | [`embeddings.npy`](data/processed/embeddings.npy)（约 27.6 MB，未使用任何外部模型权重） |

### 切块如何带出处

1. `PyMuPDF` 按页取文本块，记录页、字体大小和标题行；独立 `find_tables()` 取表，表头和每行内容组回 Markdown；无法解析的复杂表退回按页文字抽取。
2. 每页识别章节标题，块元数据带 `company/report/year/period/section/page/chunk_id`。
3. 文字块目标 800 字、相邻重叠 120 字，优先在句末切；带出处的头信息与正文一起检索，但质量统计用正文长度。
4. 表格块按行组切，重复表头，保留列顺序；`table`/`row` 元数据可追到 PDF 页与表。
5. 页面可点击出处打开 PDF 的对应页（`/pdf/<code>#page=N`）。

原始年报 PDF 和逐页抽取缓存不入库，manifest 与下载脚本已入库；下载后的 manifest 记录用于校验。先看 [`extraction_report.json`](data/processed/extraction_report.json) 可核页数/表统计。

## 4. 检索与回答

- **BM25：** 纯 Python，`k1=1.5, b=0.75`。分词优先 `jieba`，不可用时退为汉字 bigram；数字/英文词保持完整。提问先识别公司，单公司题只在该公司块内检索，避免 12 家互相噪声。
- **向量：** `local_dense.py` 的 hashed TF-IDF。它对 1/2/3-gram 做哈希到 768 维并 L2 归一化；是**词法向量基线**，不是 BGE/神经网络语义向量。本机未能安装 FastEmbed，因此没有把未跑的 BGE 结果写进表里。代码保留 FastEmbed 分支，若环境可安装可换模型重跑。
- **混合：** BM25 与向量排名的 reciprocal-rank fusion（默认 `k=60`），取融合 Top-5 交回答器。结果说明等权 RRF 对 Q04 有害：Q04 的 BM25 Top1 在融合后被压掉。
- **短答器：** 无外部 LLM。数字题只对已核对的公司/指标用同一单位口径列成句子，并返回证据页；核验补检通过结构化定位获取主要会计数据。叙事题返回最相关的原文摘录（保留句子边界，不改写），没有答案时如实显示「摘录」。全景题用公司覆盖计划逐家收集同一页口径，再聚合。
- **答案边界：** 这是一个可复现的小型检索式 QA，而不是通用聊天模型。任意问题都有 Top-5 原文与出处；只有被核过的数字口径/明确证据筛句才有「短答」，其余会降级为「原文摘录」，并展示限制说明。

## 5. 五分钟本地运行

要求 Python 3.11+（本次在 Windows 上用 Python 3.12 运行）。已提交切好的 chunks、向量矩阵和词表；**不下载年报也能提问**，但要复核来源原文时需运行下载脚本。

```powershell
cd week3_homework
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe src\finrag\app.py --port 8765
# 打开 http://127.0.0.1:8765
```

`Flask` 可选：未安装时 app 用标准库 `ThreadingHTTPServer` 适配器，API 与页面一致。`PyMuPDF` 和 `numpy` 是已提交索引的查询依赖。

从零重建（需要联网下载 12 份年报，数据约 100 MB，下载时间取决于巨潮网络）：

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m finrag.download_reports
.\.venv\Scripts\python.exe src\finrag\build_index.py --force
.\.venv\Scripts\python.exe src\finrag\embed_index.py --model hashed-tfidf-v1
.\.venv\Scripts\python.exe eval\run_eval.py
.\.venv\Scripts\python.exe eval\make_review.py
```

运行环境把模型/依赖装在 `PYTHONPATH` 时同理：`set PYTHONPATH=src;...`。原始 PDF 与逐页缓存不在 git 里，重建后 manifest 中的 URL 可追溯。两张问答图和一页结论可重新生成：

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe eval\make_deliverables.py
.\.venv\Scripts\python.exe eval\make_conclusion.py
```

页面 PNG 不是无头浏览器抓屏：本次运行环境限制了 GUI 与 Chromium 自动化，因此用 Pillow 读取真实 API 保存的 JSON，按 `web/static/` 的同一套配色与版式静态渲染。正文、命中块、名次和路由说明来自接口响应，没有手工改答案。

## 6. 评测怎么判、如何复现

- `eval/questions.json` 固定 10 问，每题写 `expected_answer`、`gold_pages` 和判据 `checks`。数字题检查数值与单位/同比；叙事题检查三个语义组（存量竞争/竞争更加白热化、中端/次高端承压、调整经营策略），不是只留一句万能话。全景题同时检查公司和结果数值。
- `eval/run_eval.py` 对每条路线保存：`initial_top5`（chunk_id、公司、页）、初检必要证据覆盖、`final_evidence`、最终 `answer_text`、`correct`、`fail_reasons`、`status`。判分只读回答文本；补检证据另列，不把补检伪装成初检 Top-5。
- **初始 Top-5 召回**的定义：初检前 5 块覆盖了多少个标注证据页，再对题取平均。它是检索诊断指标，不等同于最终正确率。
- 题目是自建诊断集，用于比较同一批材料下三条路线和暴露失败模式，不是通用财报 benchmark。语料也仅限于这 12 家、2024 年；换成别的行业/年份需重跑抽取、核验和标注。
- 复现评测不依赖外部 API；需要 `numpy`+`PyMuPDF`+已有 `data/processed`。`eval/diagnose_retrieval.py` 是调试检索的辅助脚本，不是判分的一部分。

## 7. 文件地图

```text
week3_homework/
├─ README.md
├─ deliverables/
│  ├─ FinRAG_summary.pdf         一页结论（A4 单页、可选文本）
│  ├─ FinRAG_narrative.png       问答页静态渲染（BM25 答 Q04）
│  ├─ FinRAG_numeric.png         问答页静态渲染（数字题）
│  └─ ui_samples/                两张图对应的真实 /api/ask JSON
├─ src/finrag/
│  ├─ download_reports.py        巨潮下载 + manifest + SHA-256
│  ├─ extract.py                 PDF 文本/表格按行列还原
│  ├─ chunk.py                   带公司/章节/页的 800 字/表格行组切块
│  ├─ build_index.py             批量抽取与 chunk 构建
│  ├─ retrieval.py               BM25 + 向量 + RRF
│  ├─ local_dense.py             hashed TF-IDF 向量基线
│  ├─ embed_index.py             嵌入矩阵和 index_meta
│  ├─ answer.py                  证据核验、短答、全景计划、引用
│  └─ app.py                     stdlib/Flask 两用 HTTP + API
├─ web/                          问答页面模板、样式、JS
├─ eval/
│  ├─ questions.json             10 题、参考答、标注页、判据
│  ├─ results.json               最新完整运行（此 README 数字的来源）
│  ├─ question_review.md         人类可读逐题表
│  ├─ make_review.py             results -> question_review
│  ├─ make_deliverables.py       真实 API JSON -> 两张问答页 PNG
│  ├─ make_conclusion.py         最终评测数 -> 一页结论 PDF
│  ├─ run_eval.py                三路评测
│  └─ diagnose_retrieval.py      调试
├─ data/reports/annual_reports_2024.json   年报 manifest（PDF 不入库）
└─ data/processed/               可重建 chunks、embedding、索引元数据、抽取清点
```

## 8. 安全与诚实边界

- 没有 API key、密码、个人账号或用户目录绝对路径被写入仓库、截图、结论、日志；项目不调用外部模型。本机旧绝对路径只可能出现在被忽略的运行日志里，不会进入 Git 或交付 zip。
- `.env`、`.env.*`、`.models`、`.deps`、`.venv`、raw PDF 和缓存目录已在 `.gitignore`。`.env.example` 只是一份空模板；本项目本身不需要任何 secret。
- 未完成的东西明确写下来：没有 B 方向的 LoRA/Colab/训练；没有用真神经 embedding 的跑分；没有把 12 家扩到全行业。本实验三路对比里 hybrid 比 BM25 差，这是保留的真实结果，不调参掩盖。

第三课的两条路，本次走的是「库」。同一批财报，**该精确回答、该追溯原文的事实走库；要沉淀的是稳定口径与表达，再考虑微调。**
