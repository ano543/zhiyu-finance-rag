# 打包与发布

在 Actions → Publish Python package 手动选择目标。默认的 `build` 只生成并检查 wheel、源码包，在源码目录外安装并运行 smoke 测试，产物保存在 Actions。可在任意分支验证，不使用索引凭据。普通推送和 PR 只跑回归测试。

## 首次配置 TestPyPI

在 [TestPyPI](https://test.pypi.org/) 登录项目维护者账号。项目已存在时进入项目的 Publishing 设置，否则在 [账户 Publishing](https://test.pypi.org/manage/account/publishing/) 新增 pending publisher，项目名填 `zhiyu-finance-rag`。选择 GitHub 并精确匹配下表。正式 PyPI 的配置不会自动同步到 TestPyPI。

| 字段 | TestPyPI | PyPI |
| --- | --- | --- |
| Owner | linma922-ganla | linma922-ganla |
| Repository | zhiyu-finance-rag | zhiyu-finance-rag |
| Workflow filename | publish.yml | publish.yml |
| Environment | testpypi | pypi |

工作流文件名只填文件名。GitHub 仓库的两个 Environments 应限制受保护的发布标签和审批人。看到 `invalid-publisher` 时逐项比对日志里的声明和上表，尤其注意环境名称及选用的索引。默认使用 OIDC，不需要长期密钥。若组织只支持令牌，可在 **testpypi 环境**设置仅限该项目的 `TESTPYPI_API_TOKEN` 作为替代，勿将密钥提交到仓库、PR 或日志中。生产发布只使用 OIDC。

## 发版

1. 使用包含新工作流的提交，确认 pyproject.toml 版本尚未发布，创建对应的 vX.Y.Z 标签。旧标签仍使用原来的工作流，请勿移动已发布标签。
2. 在该标签上选择 `testpypi`。检查 TestPyPI 上的文件、版本和 SHA-256，再用干净环境安装验证。
3. 确认需要公开发布后才选择 `pypi`。同一次运行先经过 TestPyPI 再向正式 PyPI 发布构建产物。TestPyPI 跳过同名文件，不能覆盖旧文件。若代码或产物变化，应递增版本并使用新标签。
