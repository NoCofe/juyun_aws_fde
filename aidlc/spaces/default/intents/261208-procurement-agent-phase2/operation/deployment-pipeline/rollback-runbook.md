# 回退手册：二期 AI 补货凑单助手

依据：`deployment-pipeline-questions.md` Q3（A）、`cd-config.md`、`deployment-strategy.md`、`qimu-procurement/deploy/README.md`。所有命令从仓库根目录运行，`AWS_PROFILE=juyun`，区域 `us-east-1`；每个会改动的步骤都要输入 `yes`。

## 先判断回退哪一层

| 现象 | 回退 | 预计耗时 |
|-|-|-|
| 助手回答明显错误、泄露数据、反复不可用，但网站其他功能正常 | 第 1 步：助手退回规则版 | 约 10 分钟（重新发布应用） |
| 新的 Agent 版本有问题，旧版本正常 | 第 2 步：Agent 端点回退 | 1 分钟内 |
| 网站新发布后启动失败、页面报错 | 第 3 步：Web 回退到上一个发布 | 约 2 分钟 |
| 新发布的数据库迁移导致数据问题 | 第 3 步加 `RESTORE_DB=yes` | 约 3 分钟 |
| 需要整体撤下 | 第 4 步：清理全部资源 | 约 15 分钟 |

## 第 1 步：助手退回规则版（应急开关）

```bash
ASSISTANT_MODE=rules bash qimu-procurement/deploy/scripts/02-app-release.sh
```

后端改用一期验证过的规则版（v0），不再调用 Agent；聊天页的预发提示消失。只改 SSM `/qimu/assistant-mode` 再重跑不生效。恢复 Agent：`ASSISTANT_MODE=agentcore AGENT_QUALIFIER=STAGING bash qimu-procurement/deploy/scripts/02-app-release.sh`。

## 第 2 步：Agent 端点回退

```bash
bash qimu-procurement/deploy/scripts/03-agent.sh status     # 查看 STAGING、PROD 当前版本
bash qimu-procurement/deploy/scripts/03-agent.sh rollback   # 把 PROD 指回上一版本（SSM prod-previous-version）
```

当前后端连的是 STAGING。STAGING 上的新版本有问题时，用 AWS CLI 把 STAGING 指回上一版本：

```bash
aws bedrock-agentcore-control update-agent-runtime-endpoint --profile juyun --region us-east-1 \
  --agent-runtime-id <id> --endpoint-name STAGING --agent-runtime-version <上一版本>
```

版本号用 `03-agent.sh status` 或 `aws bedrock-agentcore-control list-agent-runtime-versions --agent-runtime-id <id>` 查。

## 第 3 步：Web 回退到上一个发布

```bash
bash qimu-procurement/deploy/scripts/05-web-rollback.sh              # 回到 current 的上一个发布
bash qimu-procurement/deploy/scripts/05-web-rollback.sh <发布编号>   # 回到指定发布
RESTORE_DB=yes bash qimu-procurement/deploy/scripts/05-web-rollback.sh   # 同时恢复最新的数据库备份
```

脚本先只读列出发布目录和备份，确认后才切换。`RESTORE_DB=yes` 会先停后端，把当前库另存为 `qimu.db.before-rollback-<时间>`，再恢复最新的 `qimu.db.bak-*`。回退的发布带新迁移时要加 `RESTORE_DB=yes`。回退不改 `/etc/qimu/*.env`。

## 第 4 步：清理全部资源

```bash
bash qimu-procurement/deploy/scripts/99-cleanup.sh
```

按依赖逆序删除 Web 堆栈、Agent Runtime、执行角色堆栈、发布桶和 SSM 参数；加 `REVERT_TRANSACTION_SEARCH=yes` 把轨迹目的地恢复为 X-Ray。账号里原有的 Runtime `qimu_procurement_agent` 不是本项目创建，不会删除。

## 回退后确认

按 `deployment-strategy.md`「发布后的冒烟检查」逐项检查；在 CloudWatch 日志组 `/qimu/web` 和 `/aws/bedrock-agentcore/runtimes/QimuProcurementAgent*` 查看错误；把原因和处理写进本次发布记录。

## 升级和联系人

试用期由 FDE 培训团队负责，联系人为项目负责人（本仓库提交者）；涉及账号权限问题联系 AWS 培训账号管理员。

## 已知限制

- `05-web-rollback.sh` 没有在真实实例上运行过（脚本静态检查通过）。
- 第 1 步需要重新构建前端，比端点回退慢。
