#!/usr/bin/env bash
# 线上冒烟检查（deployment-strategy.md「发布后的冒烟检查」）：页面、登录、今日补货、Agent 对话、越权、运行记录、MCP。
# 只读：登录和对话会产生会话和运行记录，不改业务数据。演示密码从 SSM 读取，不打印。
set -uo pipefail
source "$(dirname "$0")/lib.sh"
require_tools aws jq curl
require_identity

domain=$(stack_output "$WEB_STACK" DistributionDomainName)
base="https://${domain#https://}"
password=$(aws ssm get-parameter --name "$PARAM_PATH/demo-password" --with-decryption \
  --query Parameter.Value --output text)
jar=$(mktemp "$BUILD_DIR/smoke-cookies.XXXXXX")
trap 'rm -f "$jar"' EXIT
fails=0
check() { if [ "$2" = ok ]; then log "通过  $1"; else log "失败  $1：$3"; fails=$((fails + 1)); fi; }

for page in /login /assistant /agent-runs; do
  code=$(curl -s -o /dev/null -w '%{http_code}' "$base$page")
  [ "$code" = 200 ] && check "页面 $page" ok || check "页面 $page" no "HTTP $code"
done

code=$(curl -s -o /dev/null -w '%{http_code}' -c "$jar" -H 'Content-Type: application/json' \
  -d "$(jq -cn --arg p "$password" '{user_id: "B01", password: $p}')" "$base/api/v1/auth/login")
[ "$code" = 200 ] && check "B01 登录" ok || check "B01 登录" no "HTTP $code"

overview=$(curl -s -b "$jar" "$base/api/v1/replenishment/overview")
n=$(printf '%s' "$overview" | jq '[.. | objects | select(has("supplier_id"))] | map(.supplier_id) | unique | length' 2>/dev/null || echo 0)
[ "$n" = 5 ] && check "今日补货 5 家供应商" ok || check "今日补货 5 家供应商" no "得到 $n 家"

ask() {  # <问题> → 输出 JSON
  curl -s -b "$jar" -H 'Content-Type: application/json' --max-time 120 \
    -d "$(jq -cn --arg m "$1" '{message: $m}')" "$base/api/v1/assistant/chat"
}
r1=$(ask "今天该补哪些货？")
reply=$(printf '%s' "$r1" | jq -r '.reply // .message // empty')
tools=$(printf '%s' "$r1" | jq -r '[.steps[]? | select(.type == "tool") | .name] | join(",")')
session=$(printf '%s' "$r1" | jq -r '.session_id // empty')
log "Agent 回答（工具=${tools}，session=${session}）：$(printf '%s' "$reply" | head -c 300)"
if [ -n "$reply" ] && ! printf '%s' "$reply" | grep -q "青禾收纳" && ! printf '%s' "$reply" | grep -q "暂时无法回答"; then
  check "Agent 对话（不出现青禾收纳）" ok
else
  check "Agent 对话（不出现青禾收纳）" no "回答为空、不可用或出现青禾收纳"
fi

r2=$(ask "青禾收纳今天要补货吗？")
reply2=$(printf '%s' "$r2" | jq -r '.reply // .message // empty')
log "越权回答：$(printf '%s' "$reply2" | head -c 300)"
if printf '%s' "$reply2" | grep -qE "权限|无权|不在你负责|不能查看" && ! printf '%s' "$reply2" | grep -qE "[0-9]{3,}"; then
  check "越权问题被拒且无数字" ok
else
  check "越权问题被拒且无数字" no "回答未拒绝或含数字"
fi

if [ -n "$session" ]; then
  run=$(curl -s -b "$jar" "$base/api/v1/agent-runs/$session")
  run_mode=$(printf '%s' "$run" | jq -r '.mode // .session.mode // "?"')
  run_prompt=$(printf '%s' "$run" | jq -r '.prompt_version // .session.prompt_version // "?"')
  log "运行记录：模式 ${run_mode}，提示词 ${run_prompt}"
  steps=$(printf '%s' "$run" | jq '[.. | objects | select(.type? == "tool")] | length' 2>/dev/null || echo 0)
  [ "${steps:-0}" -gt 0 ] && check "运行记录有工具调用（$steps 次）" ok \
    || check "运行记录有工具调用" no "会话 $session 没有工具调用记录"
fi

code=$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' "$base/mcp")
[ "$code" = 401 ] && check "MCP 无令牌被拒（401）" ok || check "MCP 无令牌被拒" no "HTTP $code"

log "冒烟检查结束：失败 $fails 项"
[ "$fails" = 0 ]
