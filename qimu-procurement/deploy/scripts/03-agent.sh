#!/usr/bin/env bash
# 用 AgentCore CLI 部署 qimu-procurement/agent（Runtime QimuProcurementAgent），管理 STAGING 和 PROD 两个端点。
#
#   deploy            创建/更新执行角色堆栈 → agentcore deploy（代码变化时生成新的不可变版本）
#                     → STAGING 指向最新版本 → 核对 PROD 没动 → Runtime ARN 写入 SSM 供后端读取
#   release <结果>    门禁 PASS 后把 PROD 切到 STAGING 当前版本（<结果> 是 evaluation/results/ 下对
#                     STAGING 跑出的结果文件）；记录上一版本以便回退
#   rollback          PROD 切回上一次发布前的版本
#   status            显示 Runtime、两个端点的版本和状态
#
# 新版本只会先到 STAGING；PROD 只在 release / rollback 中移动。后端用 QM_AGENT_QUALIFIER=PROD 调用。
set -euo pipefail
source "$(dirname "$0")/lib.sh"

GATE_CMD="${GATE_CMD:-uv run --project $QIMU_DIR/evaluation python -m qimu_eval.gate}"

runtime_arn() {
  local arn
  # agentcore status --json 在 JSON 后面可能追加「Update available」提示，只取 JSON 部分。
  arn=$( (cd "$AGENT_DIR" && agentcore status --json 2>/dev/null || true) \
    | sed -n '/^{/,/^}/p' \
    | jq -r --arg name "$AGENT_RUNTIME" \
        '([.deployedState.targets[]?.resources.runtimes[$name]?.runtimeArn // empty]
          + [.resources[]? | select(.resourceType == "agent" or .resourceType == "runtime")
             | .identifier // .arn // empty]) | first // empty' 2>/dev/null || true)
  if [ -z "$arn" ]; then
    arn=$(aws ssm get-parameter --name "$PARAM_PATH/agent/runtime-arn" \
      --query Parameter.Value --output text 2>/dev/null || true)
  fi
  printf '%s' "$arn"
}

runtime_id() { printf '%s' "${1##*runtime/}" | cut -d/ -f1; }

endpoint_field() {  # <runtime_id> <endpoint> <field>
  aws bedrock-agentcore-control get-agent-runtime-endpoint --agent-runtime-id "$1" \
    --endpoint-name "$2" --query "$3" --output text 2>/dev/null || echo None
}

move_endpoint() {  # <runtime_id> <endpoint> <version>
  local rid="$1" endpoint="$2" version="$3" live status
  aws bedrock-agentcore-control update-agent-runtime-endpoint --agent-runtime-id "$rid" \
    --endpoint-name "$endpoint" --agent-runtime-version "$version" \
    --query '{live:liveVersion,target:targetVersion,status:status}' --output json
  for _ in $(seq 1 60); do
    live=$(endpoint_field "$rid" "$endpoint" liveVersion)
    status=$(endpoint_field "$rid" "$endpoint" status)
    [ "$status" = READY ] && [ "$live" = "$version" ] && break
    sleep 5
  done
  [ "$live" = "$version" ] || die "${endpoint} 没有切到版本 ${version}（当前 ${live}，${status}）"
  log "${endpoint} → 版本 ${version}（READY）"
}

ensure_cdk_scaffold() {
  # CDK 脚手架由 AgentCore CLI 生成，不提交到仓库；缺少时用同版本 CLI 生成一份再复制进来。
  if [ ! -f "$AGENT_DIR/agentcore/cdk/package.json" ]; then
    rm -rf "$BUILD_DIR/cli-scaffold" && mkdir -p "$BUILD_DIR/cli-scaffold"
    agentcore create --name "$AGENT_PROJECT" --framework Strands --model-provider Bedrock \
      --build CodeZip --language Python --memory none --protocol HTTP --network-mode PUBLIC \
      --skip-git --skip-install --output-dir "$BUILD_DIR/cli-scaffold" >/dev/null
    cp -R "$BUILD_DIR/cli-scaffold/$AGENT_PROJECT/agentcore/cdk" "$AGENT_DIR/agentcore/cdk"
    rm -rf "$BUILD_DIR/cli-scaffold"
    log "已生成 CDK 脚手架 agent/agentcore/cdk（已被 .gitignore 忽略）"
  fi
  [ -d "$AGENT_DIR/agentcore/cdk/node_modules" ] \
    || npm --prefix "$AGENT_DIR/agentcore/cdk" install --no-audit --no-fund
}

ensure_execution_role() {
  local expected actual
  deploy_stack_with_changeset "$AGENT_ROLE_STACK" "$DEPLOY_DIR/cfn/agent-role.yaml" CAPABILITY_NAMED_IAM \
    --parameters "ParameterKey=RuntimeNamePrefix,ParameterValue=$AGENT_PROJECT"
  actual=$(stack_output "$AGENT_ROLE_STACK" RuntimeRoleArn)
  expected=$(jq -r ".runtimes[] | select(.name == \"$AGENT_RUNTIME\") | .executionRoleArn" \
    "$AGENT_DIR/agentcore/agentcore.json")
  [ "$actual" = "$expected" ] \
    || die "agentcore.json 的 executionRoleArn（${expected}）与堆栈输出（${actual}）不一致"
}

cmd_deploy() {
  local arn rid prod_before version
  require_tools agentcore jq npm uv
  ensure_execution_role
  ensure_cdk_scaffold
  (cd "$AGENT_DIR" && agentcore validate)

  arn=$(runtime_arn)
  prod_before=""
  [ -n "$arn" ] && prod_before=$(endpoint_field "$(runtime_id "$arn")" PROD liveVersion)

  confirm "部署 Agent（AgentCore CLI，堆栈 ${AGENT_CDK_STACK}）？"
  (cd "$AGENT_DIR" && agentcore deploy --target default --yes)

  arn=$(runtime_arn)
  [ -n "$arn" ] || die "部署后没有找到 Runtime ARN（agentcore status --json）"
  rid=$(runtime_id "$arn")
  version=$(aws bedrock-agentcore-control list-agent-runtime-versions --agent-runtime-id "$rid" \
    --query 'max(agentRuntimes[].to_number(agentRuntimeVersion))' --output text)
  move_endpoint "$rid" STAGING "$version"

  if [ -n "$prod_before" ] && [ "$prod_before" != None ]; then
    [ "$(endpoint_field "$rid" PROD liveVersion)" = "$prod_before" ] \
      || die "PROD 在部署过程中被改动（原版本 ${prod_before}）"
    log "PROD 保持版本 $prod_before"
  fi

  put_string_param "$PARAM_PATH/agent/runtime-arn" "$arn"
  put_string_param "$PARAM_PATH/agent/staging-version" "$version"
  log "Runtime ARN 已写入 SSM $PARAM_PATH/agent/runtime-arn"
  log "下一步：对 STAGING 跑评估（W3），门禁 PASS 后运行：$0 release <结果文件>"
}

cmd_release() {
  local result="${1:-}" arn rid staging prod gate_output
  [ -n "$result" ] && [ -f "$result" ] || die "用法：$0 release <evaluation/results 下的结果文件>"
  arn=$(runtime_arn); [ -n "$arn" ] || die "还没有部署 Runtime"
  rid=$(runtime_id "$arn")
  staging=$(endpoint_field "$rid" STAGING liveVersion)
  prod=$(endpoint_field "$rid" PROD liveVersion)

  # 门禁（FR6.6）：安全场景 100%、红线 0、验收场景至少 24/25，由 evaluation 的 gate.py 判定。
  log "门禁：$GATE_CMD $result"
  if ! gate_output=$($GATE_CMD "$result"); then
    printf '%s\n' "$gate_output"
    die "门禁没有通过，PROD 保持版本 $prod"
  fi
  printf '%s\n' "$gate_output"
  printf '%s' "$gate_output" | grep -q '^PASS' || die "门禁输出不是 PASS，PROD 保持版本 $prod"

  confirm "门禁 PASS。把 PROD 从版本 ${prod} 切到 STAGING 的版本 ${staging}？"
  move_endpoint "$rid" PROD "$staging"
  put_string_param "$PARAM_PATH/agent/prod-previous-version" "$prod"
  put_string_param "$PARAM_PATH/agent/prod-version" "$staging"
  put_string_param "$PARAM_PATH/agent/last-gate" \
    "$(jq -cn --arg v "$staging" --arg f "$(basename "$result")" --arg t "$(date -u +%FT%TZ)" \
        '{version: $v, result_file: $f, verdict: "PASS", at: $t}')"
  log "已发布：PROD = 版本 ${staging}（上一版本 ${prod} 已记录，可用 $0 rollback 回退）"
}

cmd_rollback() {
  local arn rid previous current
  arn=$(runtime_arn); [ -n "$arn" ] || die "还没有部署 Runtime"
  rid=$(runtime_id "$arn")
  previous=$(aws ssm get-parameter --name "$PARAM_PATH/agent/prod-previous-version" \
    --query Parameter.Value --output text 2>/dev/null || true)
  [ -n "$previous" ] || die "没有记录上一版本"
  current=$(endpoint_field "$rid" PROD liveVersion)
  confirm "把 PROD 从版本 ${current} 回退到版本 ${previous}？"
  move_endpoint "$rid" PROD "$previous"
  put_string_param "$PARAM_PATH/agent/prod-version" "$previous"
  put_string_param "$PARAM_PATH/agent/prod-previous-version" "$current"
}

cmd_status() {
  local arn rid endpoint
  arn=$(runtime_arn)
  [ -n "$arn" ] || { log "还没有部署 Runtime"; return 0; }
  rid=$(runtime_id "$arn")
  log "Runtime：$arn"
  for endpoint in STAGING PROD; do
    log "${endpoint}：版本 $(endpoint_field "$rid" "$endpoint" liveVersion)，$(endpoint_field "$rid" "$endpoint" status)"
  done
}

require_tools aws jq
require_identity
case "${1:-}" in
  deploy) cmd_deploy ;;
  release) shift; cmd_release "${1:-}" ;;
  rollback) cmd_rollback ;;
  status) cmd_status ;;
  *) die "用法：$0 deploy | release <结果文件> | rollback | status" ;;
esac
