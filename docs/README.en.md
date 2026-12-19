# Zhiyu Finance RAG

[中文 README](https://github.com/linma922-ganla/zhiyu-finance-rag/blob/main/docs/README.md) · [Try the Chinese-language app on Zhihu](https://www.zhihu.com/project/detail/30901) · [Report a question that went wrong](https://github.com/linma922-ganla/zhiyu-finance-rag/issues) · [Contributing (Chinese)](https://github.com/linma922-ganla/zhiyu-finance-rag/blob/main/docs/CONTRIBUTING.md)

Zhiyu answers questions about Chinese financial news from a local archive. Ask how precious metals performed and it looks up gold, silver, platinum and palladium individually. If the archive covers only three metals, you get the facts for those three and a note identifying the missing one. Answers retain references to the underlying reports.

The interface, example questions and financial glossary are in Chinese. The English explanations below let you follow the examples and check the results.

![The workbench shows WTI and Brent side by side, with a calculated spread and links to both news items](https://raw.githubusercontent.com/linma922-ganla/zhiyu-finance-rag/main/demo/screenshots/web-workbench.png)

*The demo uses 13 synthetic reports. All prices, dates and market moves in these examples are fictional.*

## Local browser workbench

Clone the current source and start the demo with Docker Compose.

```sh
git clone https://github.com/linma922-ganla/zhiyu-finance-rag.git
cd zhiyu-finance-rag
docker compose up --build -d --wait
```

Open [the workbench](http://127.0.0.1:8000). Click a numbered citation to inspect the original report. Ask **美国11月CPI同比市场预期比前值差多少个基点？** to compare the forecast (3.20%) with the previous reading (3.00%). The difference is 20 basis points. Run `docker compose down` to stop the service.

For a Python installation, activate a Python 3.12 environment and run the following commands from the repository root. No credentials or model weights are required for the demo.

```sh
python -m pip install ".[web]"
zhiyu-doctor --mode demo --web
zhiyu-web
```

The local API accepts `POST /api/ask` and `POST /api/ask/stream`. Its schema lives at `/openapi.json`. Keep the unauthenticated server on a trusted machine. To query your own data, [import CSV or JSONL locally](https://github.com/linma922-ganla/zhiyu-finance-rag/blob/main/docs/import.md) and choose `snapshot` mode. In `compatible` mode, an explicitly enabled remote model receives questions and retrieved text. [Modes, API and privacy settings](https://github.com/linma922-ganla/zhiyu-finance-rag/blob/main/docs/web.md)

## Try a CPI event replay

How did spot gold, the US Dollar Index and Nasdaq futures move in the 30 minutes after a US inflation release? The repository includes a small replay with a release timestamp, minute bars and a news item. After installing the Python dependencies, you can run this example offline without a Jin10 account or model downloads.

For the CLI alone, install the core package from the same source checkout. Skip the installation step if you already installed the Web extra.

```bash
python -m pip install .
zhiyu-finance --demo --lightweight --cli "美油和布油的收盘价与涨跌幅是多少？"
zhiyu-finance --demo --cli "2026年11月美国CPI公布后30分钟，现货黄金、美元指数和纳指期货怎么走？"
```

The question asks about the November 2026 US CPI release. The replay calculates a **0.50% gain in spot gold** (4,180.00 to 4,200.90 USD/oz) and a **0.30% fall in the US Dollar Index** (100.00 to 99.70). It flags missing evidence for Nasdaq futures. You can check each result against the two closing prices for that instrument. [Inspect the replay fixture](https://github.com/linma922-ganla/zhiyu-finance-rag/blob/main/demo/fixtures/cpi_review.json)

## Ask the local news archive

For the full archive workflow, use a source checkout and install the local model dependencies. Download the multilingual MiniLM encoder, build the synthetic archive and index it once. The fixed date makes the examples repeatable.

```bash
python -m pip install -r config/requirements.txt
hf download sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 --local-dir models/multilingual-minilm
python demo/build_demo_db.py --anchor 2026-11-30
python -m zhiyu_finance --demo --index-only
python -m zhiyu_finance --demo --cli "贵金属最近行情怎么样"
python -m zhiyu_finance --demo --cli "2026-11-27 沪指收盘报多少点"
```

The first question asks for a precious-metals roundup. Look for gold, silver and platinum in the answer, and palladium in the list of missing evidence. The second asks for the Shanghai Composite close on November 27. The demo archive deliberately skips that date, so the answer identifies the coverage gap. Run `python -m zhiyu_finance --demo` to try the desktop interface.

For open-ended generation, also download the default Qwen model.

```bash
hf download Qwen/Qwen2.5-0.5B-Instruct --local-dir models/qwen-05b
```

## How Zhiyu finds evidence

- **Dates and instruments.** Zhiyu checks which dates the local archive covers. A Chinese financial glossary expands aliases such as 沪指 (Shanghai Composite) and maps groups such as precious metals to their members.
- **News structure.** The index preserves titles and numbered items from bulletins. This lets a question target a specific item in a multi-event report. The default ranker combines title and body embeddings with term coverage.
- **Answers and arithmetic.** Rules handle tasks such as comparing a CPI reading with the consensus. For open-ended questions, a local model drafts an answer and the system checks its references and numbers. The CPI event workflow uses Pydantic and LangGraph to validate the request, retrieve evidence per instrument and flag missing price bars.
- **Live data.** With your own authorized Jin10 MCP access, you can sync news into SQLite. The optional live CPI workflow uses the economic calendar to identify the release and minute bars to calculate price changes. News reports provide context. Historical coverage depends on the upstream service. [Jin10 setup guide (Chinese)](https://github.com/linma922-ganla/zhiyu-finance-rag/blob/main/docs/jin10-setup.md)

## Inspect a regression

Open the evaluation tab (评测中心) and search for `F024`. The question asks for two closing prices. The baseline cited the wrong articles. The current answer ties WTI (69.43 USD/barrel) and Brent (74.22 USD/barrel) to separate reports. The benchmark has its own 60 synthetic articles, so these prices differ from the interactive demo.

The historical baseline passed 58 of 96 cases. The read-only rules passed 91. The verified pipeline with local Qwen passed 96, including 60 structured answers, 19 release queries, 5 generated answers and 12 correct refusals. Developers used both splits to debug the system. These results measure regression coverage on known examples. Accuracy on unseen financial news remains unmeasured. [Reproduce the benchmark](https://github.com/linma922-ganla/zhiyu-finance-rag/blob/main/tests/finance_zh/README.md)

In an earlier, separate synthetic test, Zhiyu was asked about 美油, a common Chinese shorthand for US crude. It retrieved the WTI report in second place but quoted Brent in the final answer. The same mistake occurred with both ranking modes. This is a concrete reason to evaluate the cited instrument alongside the retrieval rank. [Inspect the per-question results](https://github.com/linma922-ganla/zhiyu-finance-rag/blob/main/tests/answers/results/legacy.json)

BM25 + reciprocal rank fusion is available as an experiment. On two small sets of 12 queries each, switching it on reduced first-place hits from 10 to 8 on synthetic data and from 9 to 7 on a one-day news snapshot. Top-three hits stayed at 12 in each comparison. The original ranker remains the default. [Evaluation notes and reproduction instructions](https://github.com/linma922-ganla/zhiyu-finance-rag/blob/main/tests/README.md)

## Contributors

- [@leolin6657](https://github.com/leolin6657) contributed the [96-question Chinese finance QA benchmark](https://github.com/linma922-ganla/zhiyu-finance-rag/tree/main/tests/finance_zh), per-question results, and offline report.
- [@ano543](https://github.com/ano543) submitted a [fix and regression tests for false refusals on production volume questions in snapshot mode](https://github.com/linma922-ganla/zhiyu-finance-rag/pull/5) and [conversational Chinese evaluation questions about WTI and Brent closing prices](https://github.com/linma922-ganla/zhiyu-finance-rag/pull/6).

## License

The source code and original demo corpus are distributed under Apache-2.0. The Chinese financial glossary has separate attribution and CC BY-SA 4.0 terms. The public demo uses synthetic data. [Apache-2.0](https://github.com/linma922-ganla/zhiyu-finance-rag/blob/main/LICENSES/Apache-2.0.txt) · [Glossary attribution and sources](https://github.com/linma922-ganla/zhiyu-finance-rag/blob/main/LICENSES/NOTICE)
