# 知域金融 RAG

[English](docs/README.en.md) · [使用与架构](docs/README.md) · [开发指南](docs/CONTRIBUTING.md) · [评测报告](tests/finance_zh/README.md) · [开发日志](docs/DEVLOG.md)

[![回归测试](https://github.com/linma922-ganla/zhiyu-finance-rag/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/linma922-ganla/zhiyu-finance-rag/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![License Apache 2.0](https://img.shields.io/badge/code-Apache--2.0-blue)](LICENSE)

用中文询问本地财经快讯，按日期、品种和指标核对答案。点击引用可以读到原文和发布时间，比较宏观数据时还能查看计算用的两个字段。缺少证据时，知域会指出缺了哪一项。

![浏览器工作台并排显示 WTI 与布伦特收盘价、价差及两条快讯原文](demo/screenshots/web-workbench.png)

## 运行演示

```sh
git clone https://github.com/linma922-ganla/zhiyu-finance-rag.git
cd zhiyu-finance-rag
docker compose up --build -d --wait
```

打开 [本地工作台](http://127.0.0.1:8000)。首次构建需要联网，启动后可离线使用。演示自带 13 条合成新闻和 CPI 事件快照，无需账号、密钥、GPU 或模型权重。用 `docker compose down` 停止服务。

也可以在仓库根目录用独立的 **Python 3.12** 环境启动，任选一种方式即可。

```sh
python -m pip install ".[web]"
zhiyu-doctor --mode demo --web
zhiyu-web
```

## 试着问

| 输入或操作 | 在合成数据中可以核对的结果 |
| --- | --- |
| 美油和布油的收盘价与涨跌幅是多少？ | 两条原文各对应一个品种。收盘价为 67.05 和 71.20 美元/桶，价差为 4.15 美元/桶。 |
| 美国11月CPI同比市场预期比前值差多少个基点？ | 市场预期 3.20% 减去前值 3.00%，高 20 个基点。实际值 3.10% 不参与这次计算。 |
| 布伦特原油日内最低价是多少？ | 快讯只给出收盘价与涨跌幅，系统说明缺少最低价记录。 |
| 打开「事件复盘」 | 查看美国 CPI 公布后 30 分钟的两个行情端点。现货黄金上涨 0.50%，美元指数下跌 0.30%，纳指期货缺少行情。 |

## 换用自己的数据

| 目标 | 入口 |
| --- | --- |
| 本地导入 CSV 或 JSONL | [生成独立 SQLite 快照](docs/import.md)，用 `snapshot` 模式只读查询 |
| 在应用中调用问答 | [FastAPI 与 SSE](docs/web.md#http-接口) 提供 `POST /api/ask`、`POST /api/ask/stream` 和 [OpenAPI 契约](http://127.0.0.1:8000/openapi.json) |
| 让模型处理开放问题 | 配置 [MiniLM 与本地 Qwen](docs/README.md#模型准备)，或接入[兼容模型服务](docs/web.md#可选的兼容模型接口) |
| 查询授权行情 | 参考[金十配置](docs/jin10-setup.md)与 [CPI 复盘](docs/README.md#cpi-事件复盘) |

Web 服务默认绑定本机回环地址，没有登录鉴权。私有数据请放在仓库之外。启用外部模型会把问题和召回的原文发送给指定服务，请先确认传输权限。

## 如何验证回答

工作台的「评测中心」展示三组已保存的逐题结果。搜索 `F024` 可以对照美油和布油的引用，检查检索到的快讯最终有没有被正确使用。

| 运行方式 | 严格通过 | 可答题引用完全匹配 | 正确拒答 |
| --- | ---: | ---: | ---: |
| 历史基线 | 58/96 | 60/84 | 6/12 |
| 只读规则 | 91/96 | 79/84 | 12/12 |
| 结构化核验与本地 Qwen | 96/96 | 84/84 | 12/12 |

**这是已知样例的回归结果。** 题库使用另一组 60 条合成快讯，开发中已查看各分区的错例。核验版有 60 题按结构化事实回答，19 题按发布规则回答，5 题调用生成模型，12 题拒答。这组结果不能推断真实市场上的准确率。演示内容不构成投资建议。

[核验规则与边界](docs/fact-verification.md) · [复算或重跑评测](tests/finance_zh/README.md) · [测试索引](tests/README.md) · [提交一道问题](https://github.com/linma922-ganla/zhiyu-finance-rag/issues/new?template=question.yml)

感谢 [@leolin6657](https://github.com/leolin6657) 贡献中文金融评测集、逐题记录与离线报告。代码及自编演示语料采用 [Apache-2.0](LICENSE)，金融词典另按 [CC BY-SA 4.0 与来源署名说明](LICENSES/NOTICE) 使用。
