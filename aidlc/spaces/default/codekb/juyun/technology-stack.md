# Technology Stack

版本取自 `uv.lock` 和 `package.json`（前端写的是声明版本）。依赖关系见 `dependencies.md`。

## 语言与运行时

| 项 | 版本 | 用途 |
|---|---|---|
| Python | 3.12（`>=3.12,<3.13`） | 后端、AgentCore Runtime、算例脚本 |
| TypeScript | ^5 | 前端 |
| Node.js | 推荐 24 LTS（README） | 前端构建与运行 |

## 后端（`qimu-procurement/backend`）

| 库 | 锁定版本 | 用途 |
|---|---|---|
| FastAPI | 0.165.2 | Web 框架 |
| uvicorn | 0.56.0 | ASGI 服务 |
| SQLAlchemy | 2.0.59 | ORM |
| Alembic | 1.20.1 | 迁移 |
| Pydantic | 2.14.4 | 模型与校验 |
| pydantic-settings | 2.16.4 | 环境变量配置 |
| mcp | 1.30.0 | 官方 MCP Python SDK（FastMCP，Streamable HTTP） |
| boto3 | 1.44.20 | 调用 Bedrock AgentCore |
| httpx | 0.29.0 | 测试客户端 |
| 数据库 | SQLite（本地）；MySQL（README 所述部署目标，未实现） | 持久化 |

开发：pytest 9.2.0、pytest-cov 7.1.0、ruff 0.17.6、mypy 2.4.1（strict，pydantic 插件）。

## AgentCore Runtime（`qimu-procurement/agentcore`）

| 项 | 版本 | 用途 |
|---|---|---|
| FastAPI | 0.165.2 | `/ping`、`/invocations` |
| uvicorn | 0.56.0 | 容器内服务 |
| boto3 | 1.44.20 | Bedrock Runtime `converse` |
| 基础镜像 | `python:3.12-slim`，uv 0.9.18 | linux/arm64 容器 |
| 模型 | `amazon.nova-lite-v1:0`（默认），允许 `us.amazon.nova-2-lite-v1:0` | 意图分类 |
| IaC | CloudFormation `AWS::BedrockAgentCore::Runtime` | us-east-1 |

## 前端（`qimu-procurement/frontend`）

| 库 | 版本 | 用途 |
|---|---|---|
| Next.js | 16.5.1 | App Router，`cacheComponents`、`partialPrefetching` |
| React / react-dom | 19.3.1 | UI |
| Vitest | ^5.1.2（coverage-v8 5.1.2） | 单元测试与覆盖率 |
| Testing Library | react ^16.3.3、dom ^10.4.2、jest-dom ^8 | 组件测试 |
| jsdom | ^29.1.1 | 测试环境 |
| ESLint / eslint-config-next | ^10 / 16.5.1 | 检查 |
| Prettier | ^3.10.2 | 格式化 |

`frontend/AGENTS.md` 提示该 Next.js 版本有破坏性变更，写代码前须读 `node_modules/next/dist/docs/`。

## AWS 服务（现状）

- 代码引用：Bedrock AgentCore Runtime（`InvokeAgentRuntime`）、Bedrock Runtime（`Converse`）、ECR（镜像）、CloudFormation。
- 未部署任何资源；Web 后端、前端、数据库没有 AWS 部署配置。

## 工具链

uv（Python 依赖与运行）、npm、Docker、`scripts/verify.sh`。无 CI 平台。
