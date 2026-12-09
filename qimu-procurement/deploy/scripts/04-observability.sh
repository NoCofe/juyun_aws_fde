#!/usr/bin/env bash
# 开启 CloudWatch Transaction Search（FR7.1）：X-Ray 把 span 写入 CloudWatch Logs（aws/spans），
# AgentCore 的会话、轨迹和 span 在 CloudWatch「GenAI Observability」中按 Session / Trace 查询。
# 同时把 AgentCore Runtime 日志组保留期设为 30 天（NFR5）。这是账号级设置，99-cleanup.sh 可选恢复。
#
# 用法：bash qimu-procurement/deploy/scripts/04-observability.sh
set -euo pipefail
source "$(dirname "$0")/lib.sh"

require_tools aws jq
require_identity
account=$(aws sts get-caller-identity --query Account --output text)

policy=$(jq -cn --arg a "$account" --arg r "$AWS_REGION" '{
  Version: "2012-10-17",
  Statement: [{
    Sid: "TransactionSearchXRayAccess",
    Effect: "Allow",
    Principal: {Service: "xray.amazonaws.com"},
    Action: "logs:PutLogEvents",
    Resource: [
      ("arn:aws:logs:" + $r + ":" + $a + ":log-group:aws/spans:*"),
      ("arn:aws:logs:" + $r + ":" + $a + ":log-group:/aws/application-signals/data:*")
    ],
    Condition: {
      ArnLike: {"aws:SourceArn": ("arn:aws:xray:" + $r + ":" + $a + ":*")},
      StringEquals: {"aws:SourceAccount": $a}
    }
  }]
}')

current=$(aws xray get-trace-segment-destination --query Destination --output text)
log "当前轨迹目的地：$current"
confirm "开启 Transaction Search（日志资源策略 + 轨迹写入 CloudWatch Logs + 1% 索引）？"

aws logs put-resource-policy --policy-name qimu-transaction-search \
  --policy-document "$policy" --query 'resourcePolicy.policyName' --output text
if [ "$current" != CloudWatchLogs ]; then
  aws xray update-trace-segment-destination --destination CloudWatchLogs \
    --query Destination --output text
fi
# 1% 的 span 建立索引（免费额度内）；全部 span 仍写入 aws/spans，可按 Trace 编号查询。
aws xray update-indexing-rule --name Default \
  --rule '{"Probabilistic": {"DesiredSamplingPercentage": 1}}' --query 'IndexingRule.Name' --output text

# 只改本项目 Runtime 的日志组；账号里其他 Runtime（如 qimu_procurement_agent、openclawEnterprise）不碰。
for group in $(aws logs describe-log-groups \
    --log-group-name-prefix "/aws/bedrock-agentcore/runtimes/${AGENT_PROJECT}_${AGENT_RUNTIME}-" \
    --query 'logGroups[].logGroupName' --output text); do
  aws logs put-retention-policy --log-group-name "$group" --retention-in-days 30
  log "日志组 $group 保留 30 天"
done

log "完成。查看：CloudWatch 控制台 → GenAI Observability → Bedrock AgentCore（${AWS_REGION}）"
log "轨迹目的地生效需要几分钟：aws xray get-trace-segment-destination"
