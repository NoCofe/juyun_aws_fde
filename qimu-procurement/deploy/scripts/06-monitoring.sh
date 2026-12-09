#!/usr/bin/env bash
# 部署监控堆栈 qimu-monitoring（Observability Setup）：仪表盘、告警（不发通知）、每 15 分钟页面巡检、
# Logs Insights 保存查询。依赖 qimu-web 堆栈和 03-agent.sh deploy 写入的 SSM /qimu/agent/runtime-arn。
#
# 用法：bash qimu-procurement/deploy/scripts/06-monitoring.sh
#       AGENT_ENDPOINT=PROD bash ...   后端改连 PROD 后，让 Agent 指标改看 PROD 端点
set -euo pipefail
source "$(dirname "$0")/lib.sh"

MONITORING_STACK="${MONITORING_STACK:-qimu-monitoring}"
require_tools aws jq
require_identity

[ "$(stack_status "$WEB_STACK")" != NONE ] || die "先运行 01-web-stack.sh"
distribution_id=$(stack_output "$WEB_STACK" DistributionId)
domain=$(stack_output "$WEB_STACK" DistributionDomainName)
instance_id=$(stack_output "$WEB_STACK" InstanceId)
log_group=$(stack_output "$WEB_STACK" AppLogGroupName)
runtime_arn=$(aws ssm get-parameter --name "$PARAM_PATH/agent/runtime-arn" \
  --query Parameter.Value --output text 2>/dev/null || true)
[ -n "$runtime_arn" ] || die "SSM $PARAM_PATH/agent/runtime-arn 为空，先运行 03-agent.sh deploy"
runtime_id="${runtime_arn##*runtime/}"
endpoint="${AGENT_ENDPOINT:-$(aws ssm get-parameter --name "$PARAM_PATH/agent/qualifier" \
  --query Parameter.Value --output text 2>/dev/null || echo STAGING)}"
case "$endpoint" in STAGING|PROD) ;; *) die "AGENT_ENDPOINT 只能是 STAGING 或 PROD" ;; esac

aws cloudformation validate-template \
  --template-body "file://$DEPLOY_DIR/cfn/monitoring-stack.yaml" >/dev/null
log "监控对象：CloudFront ${distribution_id}，实例 ${instance_id}，Agent 端点 ${endpoint}"
deploy_stack_with_changeset "$MONITORING_STACK" "$DEPLOY_DIR/cfn/monitoring-stack.yaml" CAPABILITY_NAMED_IAM \
  --parameters \
    "ParameterKey=ProjectName,ParameterValue=$PROJECT" \
    "ParameterKey=DistributionId,ParameterValue=$distribution_id" \
    "ParameterKey=DistributionDomainName,ParameterValue=$domain" \
    "ParameterKey=InstanceId,ParameterValue=$instance_id" \
    "ParameterKey=AppLogGroupName,ParameterValue=$log_group" \
    "ParameterKey=AgentRuntimeArn,ParameterValue=$runtime_arn" \
    "ParameterKey=AgentRuntimeId,ParameterValue=$runtime_id" \
    "ParameterKey=AgentEndpoint,ParameterValue=$endpoint"

log "仪表盘：https://${AWS_REGION}.console.aws.amazon.com/cloudwatch/home?region=${AWS_REGION}#dashboards/dashboard/qimu-p2-procurement"
log "巡检：$(stack_output "$MONITORING_STACK" CanaryName)（每 15 分钟；首次结果约 1–2 分钟后出现）"
