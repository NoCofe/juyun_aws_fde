#!/usr/bin/env bash
# 创建或更新 Web 堆栈（EC2 + CloudFront + 发布桶 + 日志组）：先建变更集，显示后输入 yes 才执行。
# 随后生成两个 SecureString 密钥参数（已存在则不动），并记下 CloudFront 域名。
#
# 用法：bash qimu-procurement/deploy/scripts/01-web-stack.sh
set -euo pipefail
source "$(dirname "$0")/lib.sh"

require_tools aws openssl
require_identity

prefix_list=$(aws ec2 describe-managed-prefix-lists \
  --filters Name=prefix-list-name,Values=com.amazonaws.global.cloudfront.origin-facing \
  --query 'PrefixLists[0].PrefixListId' --output text)

deploy_stack_with_changeset "$WEB_STACK" "$DEPLOY_DIR/cfn/web-stack.yaml" CAPABILITY_IAM \
  --parameters \
    "ParameterKey=CloudFrontPrefixListId,ParameterValue=$prefix_list" \
    "ParameterKey=ProjectName,ParameterValue=$PROJECT" \
    "ParameterKey=ParameterPath,ParameterValue=$PARAM_PATH"

# 密钥：随机生成，只存在 SSM SecureString，不写进模板、文件或日志。
ensure_secret_param "$PARAM_PATH/demo-password" "Qimu trial accounts initial password (B01, B02, M01, admin)"
ensure_secret_param "$PARAM_PATH/mcp-signing-key" "Qimu MCP token signing key"

domain=$(stack_output "$WEB_STACK" DistributionDomainName)
put_string_param "$PARAM_PATH/web/domain" "$domain"
put_string_param "$PARAM_PATH/agent/tool-url" "https://$domain/mcp"
log "CloudFront 域名：https://$domain"
log "MCP 地址（QM_AGENT_TOOL_URL）：https://$domain/mcp"
log "下一步：bash qimu-procurement/deploy/scripts/02-app-release.sh"
