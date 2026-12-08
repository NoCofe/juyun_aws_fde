# 工作单元依赖

> 依据：`unit-of-work.md`、组件目录 `inception/domain-design/components.md`（组件依赖）、需求规格 `inception/requirements-analysis/requirements.md`。
>
> 这里只描述依赖关系（拓扑），不指定开发先后顺序。

## 依赖关系

- U3 u3-purchase-order 依赖 U1 u1-backend-core：使用表结构、主数据查询、权限判断、当前用户。
- U3 u3-purchase-order 依赖 U2 u2-replenishment-engine：调用补货计算。
- U4 u4-simulation-acceptance 依赖 U1 u1-backend-core：修改同步时间和检查日、写入 WMS 采购单行、恢复初始数据。
- U4 u4-simulation-acceptance 依赖 U3 u3-purchase-order：同步后作废草稿、刷新已入 WMS；验收测试需要采购单接口。
- U1、U2、U5 不依赖任何单元。U5 只依赖接口契约（文档），不依赖其他单元的代码。

```yaml
units:
  - name: u1-backend-core
    kind: service
    depends_on: []
  - name: u2-replenishment-engine
    kind: library
    depends_on: []
  - name: u3-purchase-order
    kind: service
    depends_on: [u1-backend-core, u2-replenishment-engine]
  - name: u4-simulation-acceptance
    kind: service
    depends_on: [u1-backend-core, u3-purchase-order]
  - name: u5-web-frontend
    kind: ui
    depends_on: []
```

```mermaid
graph TD
    U3["u3-purchase-order"] --> U1["u1-backend-core"]
    U3 --> U2["u2-replenishment-engine"]
    U4["u4-simulation-acceptance"] --> U1
    U4 --> U3
    U5["u5-web-frontend"]
```

<!-- Text fallback: u3-purchase-order 依赖 u1-backend-core 和 u2-replenishment-engine；u4-simulation-acceptance 依赖 u1-backend-core 和 u3-purchase-order；u5-web-frontend 不依赖其他单元。箭头从依赖方指向被依赖方。 -->

## 集成点

| 从 | 到 | 方式 | 内容 |
|-|-|-|-|
| U3 | U1 | 进程内调用 | ORM 模型和会话、主数据查询、权限判断、当前用户 |
| U3 | U2 | 进程内调用 | 计算输入和输出的数据结构（接口契约阶段定义） |
| U4 | U1 | 进程内调用 | 修改同步时间和检查日、写 WMS 采购单行、导入和恢复初始数据 |
| U4 | U3 | 进程内调用 + HTTP | 刷新函数；验收测试通过 HTTP 调用采购单接口 |
| U5 | 后端（U1、U3、U4） | HTTP | 登录、补货、草稿、确认、审批、审计、模拟入口接口（接口契约阶段定义） |

## 可以并行开发的单元

- 第一组：U1、U2、U5 之间没有依赖，可以同时开发；每个单元在各自的项目副本里开发，只用自己的代码和现有项目内容就能通过自己的测试。
  - U2 只用 Python 标准库，测试不依赖 U1 的数据库代码。
  - U5 按接口契约和示例数据开发页面。
- U3 需要 U1 和 U2 的代码；U4 需要 U1 和 U3 的代码。
- U5 可以和 U3、U4 同时进行。

## 目录归属（避免并行冲突）

| 单元 | 只改这些目录 |
|-|-|
| 共用骨架（并行前先合入 `main`） | `qimu-procurement/backend/pyproject.toml`、`app/__init__.py`、`tests/__init__.py`、`tests/conftest.py`、`migrations/` 框架；之后由 U1 维护 |
| U1 | `qimu-procurement/backend/` 下除 `app/engine/`、`app/purchase/`、`app/audit/`、`app/simulation/` 及其测试以外的部分；`migrations/` 下 U1 的子目录 |
| U2 | `qimu-procurement/backend/app/engine/`、`qimu-procurement/backend/tests/engine/`；在自己的副本里基于共用骨架用 `pytest tests/engine` 运行，不新建骨架文件 |
| U3 | `qimu-procurement/backend/app/purchase/`、`app/audit/`（含自己的表模型）、`migrations/` 下 U3 的子目录（只新增）、`tests/purchase/`、`tests/audit/`；需要在 `app/main.py` 挂接路由时只加挂接代码 |
| U4 | `qimu-procurement/backend/app/simulation/`、`tests/simulation/`、`tests/acceptance/`；同样只在 `app/main.py` 加挂接代码 |
| U5 | `qimu-procurement/frontend/` |
