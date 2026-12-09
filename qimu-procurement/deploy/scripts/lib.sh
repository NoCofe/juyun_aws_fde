#!/usr/bin/env bash
# 部署脚本共用的设置和函数。只被其他脚本 source，不单独执行。
# 全部 AWS 调用用 CLI 配置 juyun（账号 265389775966）、区域 us-east-1；不使用长期访问密钥文件以外的凭据。

export AWS_PROFILE="${AWS_PROFILE:-juyun}"
export AWS_REGION="${AWS_REGION:-us-east-1}"
export AWS_DEFAULT_REGION="$AWS_REGION"
export AWS_PAGER=""

EXPECTED_ACCOUNT="${EXPECTED_ACCOUNT:-265389775966}"
PROJECT="${PROJECT:-qimu}"
PARAM_PATH="/${PROJECT}"
WEB_STACK="${WEB_STACK:-qimu-web}"
AGENT_ROLE_STACK="${AGENT_ROLE_STACK:-qimu-agent-role}"
AGENT_PROJECT="QimuProcurementAgent"
AGENT_RUNTIME="QimuProcurementAgent"
AGENT_CDK_STACK="AgentCore-${AGENT_PROJECT}-default"
NOVA_MODELS=("us.amazon.nova-2-lite-v1:0" "us.amazon.nova-pro-v1:0")

SCRIPTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEPLOY_DIR="$(cd "$SCRIPTS_DIR/.." && pwd)"
QIMU_DIR="$(cd "$DEPLOY_DIR/.." && pwd)"
REPO_DIR="$(cd "$QIMU_DIR/.." && pwd)"
AGENT_DIR="$QIMU_DIR/agent"
BUILD_DIR="$DEPLOY_DIR/.build"

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*" >&2; }
die() { log "ERROR: $*"; exit 1; }

require_tools() {
  local tool
  for tool in "$@"; do
    command -v "$tool" >/dev/null 2>&1 || die "需要 ${tool}，请先安装"
  done
}

# 身份和区域必须是培训账号，否则停止（防止部署到别的账号）。
require_identity() {
  local account
  account=$(aws sts get-caller-identity --query Account --output text) \
    || die "AWS_PROFILE=$AWS_PROFILE 无法取得身份，请先登录或刷新凭据"
  [ "$account" = "$EXPECTED_ACCOUNT" ] \
    || die "当前账号 ${account} 不是预期的 ${EXPECTED_ACCOUNT}（AWS_PROFILE=${AWS_PROFILE}）"
  [ "$AWS_REGION" = "us-east-1" ] || die "区域必须是 us-east-1，当前 $AWS_REGION"
}

stack_status() {
  aws cloudformation describe-stacks --stack-name "$1" \
    --query 'Stacks[0].StackStatus' --output text 2>/dev/null || echo "NONE"
}

stack_output() {
  aws cloudformation describe-stacks --stack-name "$1" \
    --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue | [0]" --output text
}

# 让操作人输入 yes 才继续；CONFIRM=yes 时跳过（用于已经人工确认过的重跑）。
confirm() {
  local answer
  if [ "${CONFIRM:-}" = "yes" ]; then return 0; fi
  read -r -p "$1 输入 yes 继续: " answer
  [ "$answer" = "yes" ] || die "已取消"
}

param_exists() {
  aws ssm get-parameter --name "$1" --query Parameter.Name --output text >/dev/null 2>&1
}

put_string_param() {
  aws ssm put-parameter --name "$1" --type String --value "$2" --overwrite \
    --query Version --output text >/dev/null
}

# 生成随机密钥并直接从标准输入写入 SecureString；已存在时不覆盖（不轮换已发出的密码）。
ensure_secret_param() {
  local name="$1" description="$2"
  if param_exists "$name"; then
    log "已有 ${name}，保持不变"
    return 0
  fi
  openssl rand -base64 48 | tr -d '\n/+=' | cut -c1-40 | tr -d '\n' \
    | aws ssm put-parameter --name "$name" --type SecureString --description "$description" \
        --value file:///dev/stdin --query Version --output text >/dev/null
  log "已生成 ${name}（SecureString，值不显示）"
}

# 用变更集创建或更新堆栈：先显示变更，确认后执行。
deploy_stack_with_changeset() {
  local stack="$1" template="$2" capability="$3"
  shift 3
  local status change_type change_set
  status=$(stack_status "$stack")
  case "$status" in
    NONE) change_type=CREATE ;;
    *_COMPLETE) change_type=UPDATE ;;
    *) die "${stack} 当前状态 ${status}，不能创建变更集" ;;
  esac
  change_set="${stack}-$(date +%Y%m%d%H%M%S)"
  log "创建变更集 ${change_set}（${change_type}）"
  aws cloudformation create-change-set --stack-name "$stack" --change-set-name "$change_set" \
    --change-set-type "$change_type" --template-body "file://$template" \
    --capabilities "$capability" --tags Key=project,Value=qimu-procurement "$@" \
    --query Id --output text >/dev/null
  if ! aws cloudformation wait change-set-create-complete --stack-name "$stack" \
      --change-set-name "$change_set"; then
    local reason
    reason=$(aws cloudformation describe-change-set --stack-name "$stack" \
      --change-set-name "$change_set" --query StatusReason --output text)
    if printf '%s' "$reason" | grep -q "didn't contain changes"; then
      log "$stack 没有变更"
      aws cloudformation delete-change-set --stack-name "$stack" --change-set-name "$change_set"
      return 0
    fi
    die "变更集创建失败：$reason"
  fi
  aws cloudformation describe-change-set --stack-name "$stack" --change-set-name "$change_set" \
    --query 'Changes[].ResourceChange.[Action,LogicalResourceId,ResourceType,Replacement]' \
    --output table
  confirm "执行以上变更到 ${stack}？"
  aws cloudformation execute-change-set --stack-name "$stack" --change-set-name "$change_set"
  if [ "$change_type" = CREATE ]; then
    aws cloudformation wait stack-create-complete --stack-name "$stack"
  else
    aws cloudformation wait stack-update-complete --stack-name "$stack"
  fi
  log "$stack: $(stack_status "$stack")"
}
