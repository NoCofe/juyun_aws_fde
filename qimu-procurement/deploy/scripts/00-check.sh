#!/usr/bin/env bash
# 只读检查：身份、区域、工具、Nova 模型可用、CloudFront 源站前缀列表、CDK 引导和已有堆栈。
# 不创建、不修改任何 AWS 资源。
set -euo pipefail
source "$(dirname "$0")/lib.sh"

require_tools aws jq openssl git uv agentcore npm
require_identity
log "身份：$(aws sts get-caller-identity --query Arn --output text)，区域 $AWS_REGION"
log "AgentCore CLI：$(agentcore --version)"

for model in "${NOVA_MODELS[@]}"; do
  status=$(aws bedrock get-inference-profile --inference-profile-identifier "$model" \
    --query status --output text 2>/dev/null || echo "UNAVAILABLE")
  [ "$status" = ACTIVE ] || die "推理配置 ${model} 不可用（${status}）"
  log "模型 ${model}：${status}"
done

prefix_list=$(aws ec2 describe-managed-prefix-lists \
  --filters Name=prefix-list-name,Values=com.amazonaws.global.cloudfront.origin-facing \
  --query 'PrefixLists[0].PrefixListId' --output text)
[ -n "$prefix_list" ] && [ "$prefix_list" != None ] || die "找不到 CloudFront 源站前缀列表"
log "CloudFront 源站前缀列表：${prefix_list}（web-stack 参数 CloudFrontPrefixListId）"

[ "$(stack_status CDKToolkit)" != NONE ] \
  && log "CDK 已引导（CDKToolkit）" \
  || log "CDK 尚未引导：首次 03-agent.sh deploy 时 AgentCore CLI 会提示引导"

for stack in "$WEB_STACK" "$AGENT_ROLE_STACK" "$AGENT_CDK_STACK"; do
  log "堆栈 ${stack}：$(stack_status "$stack")"
done

for template in "$DEPLOY_DIR"/cfn/*.yaml; do
  aws cloudformation validate-template --template-body "file://$template" \
    --query 'Capabilities' --output text >/dev/null
  log "模板语法通过：$(basename "$template")"
done

agentcore validate -d "$AGENT_DIR" >/dev/null && log "agentcore.json 校验通过"
xray_destination=$(aws xray get-trace-segment-destination --query Destination --output text)
log "X-Ray 轨迹目的地：${xray_destination}（CloudWatchLogs 表示 Transaction Search 已开启）"
log "检查完成，没有修改任何资源"
