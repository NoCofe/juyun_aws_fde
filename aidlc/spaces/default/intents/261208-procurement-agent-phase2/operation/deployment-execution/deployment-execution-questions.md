# 部署执行问题：二期 AI 补货凑单助手

已确认的前提（不再提问）：
- AWS 身份检查通过：配置 `juyun`，账号 `********5966`，IAM 用户 `jiangzhixuan`，区域 `us-east-1`。
- 数据库迁移：二期 0004、0005 只新增表和字段，由 `02-app-release.sh` 在实例上执行，执行前自动备份；本地 224 个后端测试覆盖了迁移后的代码。
- 依赖服务：Nova 2 Lite（`us.amazon.nova-2-lite-v1:0`）、AgentCore、CloudFront 前缀列表由 `00-check.sh` 只读检查。
- 部署时间窗：现在（2026-12-09 上午），展示前完成部署和冒烟检查，展示期间不发布（`deployment-strategy.md`）。
- Agent 只发到 STAGING（Deployment Pipeline Q1=A）。

## Q1. [开发] 发布前怎么提交代码

`02-app-release.sh` 用 `git archive` 打包当前提交，没提交的二期代码不会进发布包。现在二期代码（agent、evaluation、deploy、presentation、后端和前端改动）和本次 AI-DLC 记录都还没提交。仓库根目录多出一个 `node_modules/`，不属于项目，不提交。

A. 在当前分支 `phase2-procurement-assistant` 上提交全部二期代码和 AI-DLC 记录，并推送到 GitHub
B. 在当前分支上提交，先不推送
C. 你自己提交，完成后告诉我
X. Other (please specify)

[Answer]: A（补充：二期代码开发到当前阶段，先合并到main分支再上线吧，后续模型优化、bug修复等，我们再起新的分支吧）

## Q2. [运维] 改动 AWS 的步骤怎么确认

部署共 5 个脚本：`00-check.sh`（只读）、`01-web-stack.sh`、`03-agent.sh deploy`、`04-observability.sh`、`02-app-release.sh`。后 4 个会创建或修改 AWS 资源，脚本在执行前要求输入 `yes`；我在自己的终端里无法交互输入，只能用 `CONFIRM=yes` 跳过脚本的询问。

A. 逐步确认：每个改动步骤我先只读展示将要发生的变更（变更集、版本、参数），你在对话里回复确认后我再用 `CONFIRM=yes` 执行
B. 一次授权：你现在授权全部 4 个改动步骤，我依次用 `CONFIRM=yes` 执行，只在失败或检查不通过时停下
C. 你在自己的终端运行脚本，我给出命令，并在每步之后做检查和冒烟测试
X. Other (please specify)

[Answer]: B
