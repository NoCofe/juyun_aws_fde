# 接口契约 - 澄清问题

## Q1. [架构师] 按这套接口约定来定契约吗？

背景：接口契约让 U1 到 U5 能同时开发。需要定的有：对外接口的形式、登录凭证怎么传、版本规则、错误格式，以及补货计算（U2）和采购单（U3）之间的进程内数据结构。第二期的对话助手、MCP 和 skill 也会调用同一套后端接口（需求 NFR5）。

建议：
- 后端对外一律是 HTTP 上的 JSON 接口（REST），路径前缀 `/api/v1`，后端自动生成 OpenAPI 文档。
- 登录后发一个会话令牌：Web 前端用 HttpOnly Cookie 携带；第二期的助手、MCP 等程序调用时用 `Authorization: Bearer <令牌>` 携带。两种方式校验同一个会话。
- 版本规则：第一期只增加字段和接口，不改已有字段的含义；调用方忽略不认识的字段；要做不兼容修改时升到 `/api/v2`。
- 错误格式统一为 `{ "error": { "code": "...", "message": "中文说明", "details": {...} } }`；HTTP 状态码：400 请求不合法、401 未登录、403 没有权限、404 不存在、409 状态冲突（如草稿已失效）、422 业务规则拒绝（如低于起订额、增加数量）。
- 金额在 JSON 里用字符串表示精确小数（例如 `"8060.00"`），避免精度丢失。
- 补货计算的输入输出用 Python 数据类定义，放在 `app/engine/` 里，由 U2 负责；U3 按它组织输入。
- 前后端同源部署的前提下不做跨域；本地开发时前端通过 Next.js 的代理转发到后端。

A. 按这套约定
B. 调整（请说明）
X. Other (please specify)

[Answer]: A. 按这套约定（用户原话：同意）
**Mode:** chat

## Consolidated Summary Confirmation

- 后端对外是 HTTP 上的 JSON 接口，前缀 `/api/v1`，自动生成 OpenAPI 文档
- 会话令牌：Web 用 HttpOnly Cookie，第二期程序用 `Authorization: Bearer`，校验同一个会话
- 版本：第一期只增不改，不兼容修改升 `/api/v2`；调用方忽略不认识的字段
- 错误统一格式，状态码 400、401、403、404、409、422 分别表示请求不合法、未登录、没有权限、不存在、状态冲突、业务规则拒绝
- 金额在 JSON 里用字符串表示精确小数
- 补货计算的进程内数据结构用 Python 数据类定义，放在 `app/engine/`，由 U2 负责
- 本地开发前端经 Next.js 代理访问后端，不做跨域

Does this all look correct before I generate the artifact?

- Looks correct
- Request changes

[Answer]: Looks correct
