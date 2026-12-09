#!/usr/bin/env bash
# 发布 Web 应用到 EC2：把已提交的代码（git archive，不含未提交改动）打包上传 S3，
# 经 SSM Run Command 在实例上安装依赖、迁移、首次初始化数据、写服务配置、重启 qimu-backend 和 qimu-frontend。
#
# 用法：bash qimu-procurement/deploy/scripts/02-app-release.sh [git 提交，默认 HEAD]
# 环境变量：ASSISTANT_MODE=rules|agentcore（默认：已有 Runtime ARN 时 agentcore，否则 rules）
#           AGENT_QUALIFIER=STAGING|PROD（后端连的 AgentCore 端点；默认沿用 SSM 已有值，否则 STAGING）
#           AGENT_PROMPT_VERSION（默认 v5）
set -euo pipefail
source "$(dirname "$0")/lib.sh"

require_tools aws git jq
require_identity

ref="${1:-HEAD}"
commit=$(git -C "$REPO_DIR" rev-parse --short=12 "$ref")
if [ -n "$(git -C "$REPO_DIR" status --porcelain -- qimu-procurement test-data)" ]; then
  log "注意：工作区有未提交改动，本次只发布提交 $commit 的内容"
fi

bucket=$(stack_output "$WEB_STACK" ReleaseBucketName)
instance=$(stack_output "$WEB_STACK" InstanceId)
domain=$(stack_output "$WEB_STACK" DistributionDomainName)
[ -n "$bucket" ] && [ "$bucket" != None ] || die "找不到 $WEB_STACK 的输出，请先运行 01-web-stack.sh"

release_id="$(date -u +%Y%m%dT%H%M%SZ)-$commit"
mkdir -p "$BUILD_DIR"
archive="$BUILD_DIR/$release_id.tar.gz"
git -C "$REPO_DIR" archive --format=tar.gz -o "$archive" "$commit" \
  qimu-procurement/backend qimu-procurement/frontend qimu-procurement/deploy test-data
log "打包 ${release_id}（$(du -h "$archive" | cut -f1)）"

aws s3 cp "$archive" "s3://$bucket/releases/$release_id/app.tar.gz" --only-show-errors
aws s3 cp "$DEPLOY_DIR/scripts/remote/install-release.sh" \
  "s3://$bucket/releases/$release_id/install-release.sh" --only-show-errors
rm -f "$archive"

mode="${ASSISTANT_MODE:-}"
if [ -z "$mode" ]; then
  if param_exists "$PARAM_PATH/agent/runtime-arn"; then mode=agentcore; else mode=rules; fi
fi
case "$mode" in rules|agentcore) ;; *) die "ASSISTANT_MODE 只能是 rules 或 agentcore" ;; esac
qualifier="${AGENT_QUALIFIER:-}"
if [ -z "$qualifier" ]; then
  qualifier=$(aws ssm get-parameter --name "$PARAM_PATH/agent/qualifier" \
    --query Parameter.Value --output text 2>/dev/null || true)
  qualifier="${qualifier:-STAGING}"
fi
case "$qualifier" in STAGING|PROD) ;; *) die "AGENT_QUALIFIER 只能是 STAGING 或 PROD" ;; esac
prompt_version="${AGENT_PROMPT_VERSION:-v5}"
case "$prompt_version" in v[1-5]) ;; *) die "AGENT_PROMPT_VERSION 只能是 v1 到 v5" ;; esac

put_string_param "$PARAM_PATH/assistant-mode" "$mode"
put_string_param "$PARAM_PATH/agent/qualifier" "$qualifier"
put_string_param "$PARAM_PATH/agent/prompt-version" "$prompt_version"
log "助手模式：${mode}；Agent 端点：${qualifier}；提示词版本：$prompt_version"
if [ "$mode" = agentcore ] && [ "$qualifier" = STAGING ]; then
  log "注意：后端连 STAGING（未通过发布门禁），对话页会显示预发提示"
fi

confirm "在实例 $instance 上安装发布 $release_id 并重启服务？"

commands=$(jq -cn --arg b "$bucket" --arg r "$release_id" --arg d "$domain" \
  --arg p "$PARAM_PATH" --arg g "$AWS_REGION" '{commands: [
    "set -euo pipefail",
    ("aws s3 cp --only-show-errors s3://" + $b + "/releases/" + $r + "/install-release.sh /root/install-release.sh"),
    ("bash /root/install-release.sh " + $b + " " + $r + " " + $d + " " + $p + " " + $g)
  ]}')
command_id=$(aws ssm send-command --instance-ids "$instance" --document-name AWS-RunShellScript \
  --comment "qimu release $release_id" --timeout-seconds 1800 \
  --parameters "$commands" --cloud-watch-output-config \
  "CloudWatchOutputEnabled=true,CloudWatchLogGroupName=/$PROJECT/web" \
  --query Command.CommandId --output text)
log "SSM 命令 $command_id 已发送，等待完成（最长 30 分钟）"

for _ in $(seq 1 180); do
  status=$(aws ssm get-command-invocation --command-id "$command_id" --instance-id "$instance" \
    --query Status --output text 2>/dev/null || echo Pending)
  case "$status" in
    Success) break ;;
    Failed|Cancelled|TimedOut|Cancelling) break ;;
  esac
  sleep 10
done
aws ssm get-command-invocation --command-id "$command_id" --instance-id "$instance" \
  --query StandardOutputContent --output text | tail -20
[ "$status" = Success ] || die "发布失败（${status}），完整输出见 CloudWatch 日志组 /${PROJECT}/web"
log "发布完成：https://$domain"
