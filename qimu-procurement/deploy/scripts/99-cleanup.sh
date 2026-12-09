#!/usr/bin/env bash
# 按依赖逆序删除本项目创建的全部 AWS 资源（FR8.3）。每一步都要输入 yes。
#   0. 监控堆栈 qimu-monitoring（仪表盘、告警、巡检及其结果桶）
#   1. AgentCore 项目堆栈 AgentCore-QimuProcurementAgent-default（Runtime、两个端点）
#   2. Agent 执行角色堆栈 qimu-agent-role
#   3. 清空发布桶，删除 Web 堆栈 qimu-web（CloudFront、EC2、EIP、VPC、日志组、桶）
#   4. SSM 参数 /qimu/*（含两个 SecureString 密钥）
#   5. AgentCore Runtime 日志组 /aws/bedrock-agentcore/runtimes/QimuProcurementAgent*
#   6. 可选：REVERT_TRANSACTION_SEARCH=yes 时把轨迹目的地恢复为 X-Ray 并删除日志资源策略
# 不删除 CDK 引导堆栈 CDKToolkit（账号内其他项目共用）。
set -euo pipefail
source "$(dirname "$0")/lib.sh"

require_tools aws jq
require_identity

delete_stack() {
  local stack="$1"
  if [ "$(stack_status "$stack")" = NONE ]; then
    log "$stack 不存在，跳过"
    return 0
  fi
  confirm "删除堆栈 ${stack}？"
  aws cloudformation delete-stack --stack-name "$stack"
  aws cloudformation wait stack-delete-complete --stack-name "$stack"
  log "已删除 $stack"
}

MONITORING_STACK="${MONITORING_STACK:-qimu-monitoring}"
if [ "$(stack_status "$MONITORING_STACK")" != NONE ]; then
  canary_bucket=$(stack_output "$MONITORING_STACK" CanaryBucketName)
  if [ -n "$canary_bucket" ] && [ "$canary_bucket" != None ]; then
    confirm "清空巡检结果桶 s3://${canary_bucket}？"
    aws s3 rm "s3://$canary_bucket" --recursive --only-show-errors
  fi
fi
delete_stack "$MONITORING_STACK"
delete_stack "$AGENT_CDK_STACK"
delete_stack "$AGENT_ROLE_STACK"

if [ "$(stack_status "$WEB_STACK")" != NONE ]; then
  bucket=$(stack_output "$WEB_STACK" ReleaseBucketName)
  if [ -n "$bucket" ] && [ "$bucket" != None ]; then
    confirm "清空发布桶 s3://${bucket}（发布包，可重新生成）？"
    aws s3 rm "s3://$bucket" --recursive --only-show-errors
  fi
fi
delete_stack "$WEB_STACK"

names=$(aws ssm get-parameters-by-path --path "$PARAM_PATH" --recursive \
  --query 'Parameters[].Name' --output text)
if [ -n "$names" ]; then
  confirm "删除 SSM 参数：${names}？"
  for name in $names; do aws ssm delete-parameter --name "$name"; done
  log "已删除 SSM 参数"
fi

groups=$(aws logs describe-log-groups \
  --log-group-name-prefix "/aws/bedrock-agentcore/runtimes/${AGENT_PROJECT}" \
  --query 'logGroups[].logGroupName' --output text)
if [ -n "$groups" ]; then
  confirm "删除 Runtime 日志组：${groups}？"
  for group in $groups; do aws logs delete-log-group --log-group-name "$group"; done
fi

if [ "${REVERT_TRANSACTION_SEARCH:-}" = yes ]; then
  confirm "把轨迹目的地恢复为 X-Ray 并删除日志资源策略 qimu-transaction-search（账号级设置）？"
  aws xray update-trace-segment-destination --destination XRay --query Destination --output text
  aws logs delete-resource-policy --policy-name qimu-transaction-search || true
fi

if [ -f "$AGENT_DIR/agentcore/.cli/deployed-state.json" ]; then
  log "提示：agent/agentcore/.cli/deployed-state.json 仍记录旧部署，重新部署前可删除该文件"
fi
log "清理完成。CDKToolkit 引导堆栈保留。"
