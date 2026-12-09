# 部署流水线问题：二期 AI 补货凑单助手

已定的部分不再提问：Web 系统部署到一台 EC2，前面用 CloudFront；Agent 部署到 AgentCore Runtime，分 STAGING、PROD 两个端点；没有 CI（计划跳过）；部署脚本在 `qimu-procurement/deploy/scripts/`。Agent 发布门禁目前是 BLOCKED（v5：安全场景 83%、红线 2 次、验收 20/25），你已决定先部署，Agent 先发到 STAGING，做 v6 过了门禁再切 PROD。

## Q1：线上 Web 系统的助手连哪个 Agent 端点

门禁没过，PROD 端点不应该放新版本；但展示和试用需要线上能用 Agent。

A. 线上后端先连 STAGING 端点（`QM_AGENT_QUALIFIER=STAGING`），页面上标明「预发版本，未通过发布门禁」；v6 过门禁后把 PROD 切到该版本，后端改连 PROD（推荐）
B. 线上后端先用规则版（`QM_ASSISTANT_MODE=rules`），Agent 只在 STAGING 供评估和演示调用；过门禁后再切到 Agent
C. 线上后端直接连 PROD，首次部署时 PROD 和 STAGING 指向同一个版本，不等门禁
X. Other (please specify)

[Answer]: A

## Q2：PROD 发布的审批

A. 门禁 PASS 加你本人在命令行输入 `yes` 才切 PROD；门禁 BLOCKED 时脚本拒绝（现有脚本的做法，推荐）
B. 门禁 BLOCKED 时也允许你明确确认后强制切 PROD，并在发布记录里写明强制发布的原因
X. Other (please specify)

[Answer]: A

## Q3：回退方式

A. Web：每次发布前备份 SQLite（保留 5 份），保留上一个发布目录，回退时切回上一个发布并重启服务；Agent：`03-agent.sh rollback` 把端点切回上一个版本；另有开关 `QM_ASSISTANT_MODE=rules` 一步把助手退回规则版（推荐）
B. 只保留 Agent 端点回退和规则版开关，Web 出问题时重新运行发布脚本
X. Other (please specify)

[Answer]: A
