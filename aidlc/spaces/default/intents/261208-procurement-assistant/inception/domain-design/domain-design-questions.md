# 领域设计 - 澄清问题

## Q1. [架构师] 系统拆成哪些组件？

背景：组件边界决定后面怎么拆工作单元、多个 Agent 怎么并行开发。业务能力要全部放在后端，第二期的助手、MCP、skill 复用（需求 NFR5）。

A. 7 个组件：
   - 账号与权限（登录、会话、角色、谁能看哪些供应商）
   - 主数据（只读：商品、供应商、起订额、库存快照、近 28 天销量、WMS 采购单行、数据同步记录）
   - 补货计算（纯计算：补货判断、补货量、起订额选取、凑单排序和加量、凑不够的选项、在途合并，不保存任何数据）
   - 采购单（草稿、减少数量、本人确认、经理审批、驳回、作废、已入 WMS、单号）
   - 审计（记录和查询每张单的操作）
   - 模拟入口（设置业务日期和数据同步时间、导入 WMS 采购单行、恢复初始数据）
   - Web 前端（页面，只调用后端接口）
B. 4 个组件：把补货计算并进采购单、把审计和模拟入口并进主数据
X. Other (please specify)

[Answer]: A. 7 个组件：账号与权限、主数据、补货计算、采购单、审计、模拟入口、Web 前端（用户原话：都同意）
**Mode:** chat

## Q2. [架构师] 用什么数据库？

背景：你之前问过 SQLite 还是 MySQL。第一期本地直接启动、不用 Docker，部署到 AWS 等你补充信息后再做；部署后有 3 个试用账号同时使用，第二期的助手和 MCP 也会调用。

A. 本地开发和验收用 SQLite（不用安装，恢复初始数据就是重建文件）；数据访问统一走 ORM 和迁移脚本，部署到 AWS 时换成 RDS MySQL，只改连接配置，部署后再对 MySQL 跑一遍验收
B. 本地也用 MySQL（需要在本机安装 MySQL）
C. 用 PostgreSQL（本地和部署都用）
X. Other (please specify)

[Answer]: A. 本地开发和验收用 SQLite（不用安装，恢复初始数据就是重建文件）；数据访问统一走 ORM 和迁移脚本，部署到 AWS 时换成 RDS MySQL，只改连接配置，部署后再对 MySQL 跑一遍验收
**Mode:** chat

## Q3. [架构师] WMS 在途数量怎么算？

背景：上一步的审查指出这一点没写清。业务文档 9.1 节说库存快照里的在途数量等于 WMS 采购单行中状态为 OPEN 的数量合计。如果直接用快照里的固定数字，模拟导入 WMS 采购单行后在途不会增加，安全场景 AC-18、AC-23 会失败。

A. WMS 在途按 WMS 采购单行中状态为 OPEN 的数量按商品实时合计，不用快照里的在途字段；模拟入口导入的 WMS 行带供应商、状态 OPEN，外部单号填本系统单号
B. 用快照里的在途字段，模拟导入 WMS 行时同步把快照的在途数量加上
X. Other (please specify)

[Answer]: A. WMS 在途按 WMS 采购单行中状态为 OPEN 的数量按商品实时合计，不用快照里的在途字段；模拟入口导入的 WMS 行带供应商、状态 OPEN，外部单号填本系统单号
**Mode:** chat

## Consolidated Summary Confirmation

- 组件：7 个，账号与权限、主数据、补货计算、采购单、审计、模拟入口、Web 前端；业务能力都在后端，Web 前端只调用接口
- 数据库：本地 SQLite，ORM 加迁移脚本；部署时换 RDS MySQL，只改连接配置，部署后再跑一遍验收
- WMS 在途：按 OPEN 状态的 WMS 采购单行按商品实时合计；模拟导入的 WMS 行带供应商、状态 OPEN、外部单号

Does this all look correct before I generate the artifact?

- Looks correct
- Request changes

[Answer]: Looks correct
