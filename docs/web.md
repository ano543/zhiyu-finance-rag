# 本地 Web 服务

在仓库根目录使用 Python 3.12，推荐独立虚拟环境。

```sh
python -m pip install ".[web]"
zhiyu-web
```

服务默认监听 [127.0.0.1:8000](http://127.0.0.1:8000)。源码开发时可以安装 `config/requirements-core.txt` 与 `config/requirements-web.txt`，执行 `python -m zhiyu_finance.web`。命令行离线体验可运行 `python -m zhiyu_finance --demo --lightweight --cli "美油和布油收盘价是多少？"`。[开发环境与测试](CONTRIBUTING.md#调试浏览器与接口)

## 数据和模型

如已有 CSV 或 JSONL 格式的资讯，可[先创建独立新闻快照](import.md)，再选用 snapshot 模式。

| ZHIYU_WEB_MODE | 数据来源 | 行为 |
| --- | --- | --- |
| demo（默认） | 进程私有的临时合成库 | 13 条手写记录，锚点 2026-11-30，退出即清理。无需密钥、模型或联网 |
| snapshot | ZHIYU_SOURCE_DB | 只读已有 SQLite 新闻库，规则和原文问答 |
| compatible | ZHIYU_SOURCE_DB | BM25 与显式配置的兼容模型服务，详见文末 |
| local | ZHIYU_SOURCE_DB | 在原有问答管线上使用向量索引与本地模型，另需安装 local-models 依赖和权重 |

非演示模式沿用桌面版的 CPI 快照配置。仅当主动设置 `ZHIYU_CPI_LIVE=1` 并配置授权后才会查询在线行情。新闻问答默认检索最近同步日向前 7 个自然日，明确的日期优先。详见[事实核验](fact-verification.md)。

服务面向单人本地使用，不含身份认证。请勿直接暴露到公网。服务端进程独占一个问答实例，串行执行检索与生成。请求中不能指定数据库路径、模型地址或密钥。默认接受 localhost 和回环地址的 Host 头。使用可信反向代理时可通过 `ZHIYU_WEB_HOSTS` 指定逗号分隔的主机名，并配置访问控制、TLS 和限流。

## HTTP 接口

```sh
curl http://127.0.0.1:8000/healthz
curl http://127.0.0.1:8000/api/status
curl -H 'Content-Type: application/json' -d '{"question":"美油和布油收盘价是多少？"}' http://127.0.0.1:8000/api/ask
curl -N -H 'Content-Type: application/json' -d '{"question":"贵金属最近行情怎么样"}' http://127.0.0.1:8000/api/ask/stream
```

- `GET /openapi.json` 提供接口契约。问题去除首尾空白后允许 1 到 512 字符，非法输入返回 422。
- `POST /api/ask` 返回原始答案、路由、证据、处理耗时、是否合成以及结构化事实或 CPI 事件。状态 `verified` 代表已逐项核对，`sourced` 代表有引用，`partial` 代表缺少部分证据，`refused` 代表拒答。拒答仍是正常结果。
- `POST /api/ask/stream` 使用 SSE。收到 `progress` 后等待一次 `result` 或 `error`，只传送经过核对的最终答案。普通请求的后端不可用错误返回 503。
- 问题和答案不会由 Web 服务持久化。返回来源采用字段白名单，不包含原始链接的查询参数。

### 宏观差值示例

在默认演示服务中询问市场预期与前值之差。

```sh
curl -H 'Content-Type: application/json' -d '{"question":"美国11月CPI同比市场预期比前值差多少个基点？"}' http://127.0.0.1:8000/api/ask
```

回答的 `route` 为 `release`，`status` 为 `sourced`。网页展示减法和原文入口。普通请求与 SSE 结果的 `comparisons` 数组均包含下列计算。

```json
{
  "left_field": "市场预期", "left_value": "3.20%",
  "right_field": "前值", "right_value": "3.00%",
  "difference": "20", "unit": "基点", "ref": 1
}
```

两侧数值保留原文精度和单位。`difference` 是左值减右值后按输出单位表示的十进制字符串，负数表示左侧较低，持平时为 `"0"`。`ref` 指向同一响应中对应的 `sources[].ref`。未计算差值或拒答时数组为空。详见[前值修正与换算](fact-verification.md#宏观发布)。

## 评测中心

网页读取随包分发的 [evaluation.json](../zhiyu_finance/web_assets/evaluation.json)。切换到个人新闻库不会改变这里展示的合成快讯，也不会自动评测个人数据。选择「只读规则」并在「基线错、本版对」中搜索 `F024`，可以对照各版的答案、引用与独立检索排序。要测量自己的代码改动，请按[本地回归步骤](CONTRIBUTING.md#本地回归)另存结果。

## 浏览器回归

使用另一个终端，在仓库根目录执行以下命令。需要先启动默认演示服务。脚本分别在 1440、1080 和 390 像素宽度下检查引用、差值算式、重新提问、日期选择、回到问答、拒答、复盘缺口以及 HTML 文本安全。可传入 --chromium 指定本机浏览器路径，或用 --screenshots 指定截图目录。

    python -m pip install playwright
    python -m playwright install chromium
    python tests/web_smoke.py

## Docker Compose

在仓库根目录运行以下命令，等待服务通过健康检查，打开 http://127.0.0.1:8000 。停止时使用最后一条命令。

    docker compose up --build -d --wait
    docker compose ps
    docker compose down

首次构建需要访问 Docker Hub 和 PyPI。运行时不需要网络、GPU、权重或授权密钥。默认只发布到宿主机回环地址。端口冲突时可在启动前设置 ZHIYU_PORT。生产镜像只安装核心依赖与 Web 依赖，进程使用 UID 10001，文件系统只读，合成数据在临时目录内生成。

GitHub Actions 为容器回归任务创建临时 `DOCKER_CONFIG`，匿名拉取公开的 Python 基础镜像，避免复用运行器上失效的登录信息。该配置仅用于当前任务，不修改开发机的登录状态。容器健康检查通过后，CI 会在容器内确认进程以非 root 用户运行且根文件系统只读，再执行浏览器测试。若日志在获取镜像令牌时出现 HTTP 429，仍可能受到 Docker Hub 的匿名请求限流。

如需使用自己的新闻库，可在本机创建以下覆盖文件，放在仓库外，替换为只读快照的绝对路径。确保快照已合并 WAL，且容器用户具有只读权限。使用 docker compose -f compose.yaml -f /path/to/override.yaml up -d --build --wait 启动。

```yaml
services:
  web:
    environment:
      ZHIYU_WEB_MODE: snapshot
      ZHIYU_SOURCE_DB: /app/news.sqlite3
    volumes:
      - type: bind
        source: /absolute/path/to/news.sqlite3
        target: /app/news.sqlite3
        read_only: true
        bind:
          create_host_path: false
```

构建上下文只包含打包必需文件。使用组织代理时，构建配置支持可选的 BuildKit secret `pip_ca`，值为组织信任的 PEM 格式 CA 包，仅在安装依赖时挂载。无需关闭 HTTPS 证书校验。

## 可选的兼容模型接口

如果本机已经运行支持 Chat Completions 的推理服务，可以用只读 SQLite、BM25 和已有模型进行开放问答。结构化查询、事件复盘等本地规则仍然优先。此模式无需安装 PyTorch 和 MiniLM。

```sh
export ZHIYU_CHAT_BASE_URL=http://127.0.0.1:11434/v1
export ZHIYU_CHAT_MODEL=your-local-model
python -m zhiyu_finance --demo --compatible --cli "WTI 原油的快讯里提到了什么行情？"
```

模型名需改为本地服务已加载的名称。Web 端另设 `ZHIYU_SOURCE_DB` 为已有新闻库的完整路径，设置 `ZHIYU_WEB_MODE=compatible` 后执行 `zhiyu-web`。演示模式、只读模式和本地 Qwen 模式均不自动启用兼容接口。容器内 127.0.0.1 指向容器自身。

- 服务地址填写到版本前缀，程序追加 `/chat/completions`。可按需设置 `ZHIYU_CHAT_API_KEY`，请勿在 URL 或仓库内写密钥。
- 使用外部地址时，**问题、召回的新闻原文和候选回答会发送到所配置的服务**。需要 HTTPS 和 `ZHIYU_ALLOW_REMOTE_MODEL=1` 同时满足。请确认具有材料传输授权，并自行确认服务费用。客户端关闭环境代理和跳转，服务出错不转发响应正文。
- 每次开放问答至多请求两次。先生成，再通过本地数字、单位、引用和可解析事实检查，最后请求审核。审核失败或输出被截断时不展示未经核对的草稿。

## 环境自检

安装后可用以下命令排查启动失败。源码目录下也可把 zhiyu-doctor 替换为 python -m zhiyu_finance.doctor 。

    zhiyu-doctor --mode demo --web
    zhiyu-doctor --mode snapshot --source personal.sqlite3 --json
    zhiyu-doctor --mode local --web
    zhiyu-doctor --mode compatible

未指定模式时读取 ZHIYU_WEB_MODE，默认为 demo。通过时退出码为 0，有未通过的检查时为 1。演示模式实际执行一次双来源查询和事件复盘。其他模式只检查数据库可读性、依赖、文件和必要配置，不下载权重、不写索引、不调用远程端点，也不验证密钥、模型推理或硬件容量。
