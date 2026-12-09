#!/usr/bin/env bash
# 启动本机评估环境：独立评估库 + 后端（agent-local 模式）+ 本机 Agent 进程。不碰演示库和其他端口。
#   bash qimu-procurement/evaluation/scripts/start-eval-env.sh <提示词版本> [评估库名]
# 例：bash qimu-procurement/evaluation/scripts/start-eval-env.sh v6 qimu-eval-v6
# 后端 127.0.0.1:8310，Agent 127.0.0.1:8390；日志写在 backend/.data/eval-*-<版本>.log；进程号写在 .data/eval-pids-<版本>。
# 停止：kill $(cat qimu-procurement/backend/.data/eval-pids-<版本>)
set -euo pipefail
VERSION="${1:?用法：start-eval-env.sh <提示词版本> [评估库名]}"
DB_NAME="${2:-qimu-eval-$VERSION}"
case "$DB_NAME" in qimu-eval*) ;; *) echo "评估库名必须以 qimu-eval 开头" >&2; exit 2 ;; esac
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
BACKEND="$ROOT/qimu-procurement/backend"
AGENT="$ROOT/qimu-procurement/agent"
DATA="$BACKEND/.data"
DB="$DATA/$DB_NAME.db"
BACKEND_PORT=8310
AGENT_PORT=8390
for port in $BACKEND_PORT $AGENT_PORT; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "端口 $port 已被占用，先停掉上一次的评估环境" >&2; exit 2
  fi
done
export QM_DATABASE_URL="sqlite:///$DB"
# Agent 模式要用 MCP 签名密钥签发工具令牌；没有时后端返回 MCP_DISABLED，Agent 不会被调用。
# 评估环境每次启动用一个随机密钥，不写入任何文件。
export QM_MCP_SIGNING_KEY="${QM_MCP_SIGNING_KEY:-$(openssl rand -hex 32)}"
(cd "$BACKEND" && uv run python -m app.seed reset)
AWS_PROFILE="${AWS_PROFILE:-juyun}" QM_AGENT_PORT=$AGENT_PORT QM_AGENT_HOST=127.0.0.1 \
  nohup uv run --directory "$AGENT" python -m qimu_agent.app > "$DATA/eval-agent-$VERSION.log" 2>&1 &
agent_pid=$!
QM_ASSISTANT_MODE=agent-local \
  QM_AGENT_LOCAL_URL="http://127.0.0.1:$AGENT_PORT/invocations" \
  QM_AGENT_TOOL_URL="http://127.0.0.1:$BACKEND_PORT/mcp" \
  QM_AGENT_PROMPT_VERSION="$VERSION" \
  nohup uv run --directory "$BACKEND" uvicorn app.main:app --host 127.0.0.1 --port $BACKEND_PORT \
  > "$DATA/eval-backend-$VERSION.log" 2>&1 &
backend_pid=$!
echo "$agent_pid $backend_pid" > "$DATA/eval-pids-$VERSION"
for _ in $(seq 1 60); do
  if curl -sf "http://127.0.0.1:$BACKEND_PORT/openapi.json" >/dev/null; then break; fi
  sleep 1
done
curl -sf "http://127.0.0.1:$BACKEND_PORT/openapi.json" >/dev/null || { echo "后端没有启动，见 $DATA/eval-backend-$VERSION.log" >&2; exit 1; }
echo "评估环境就绪：后端 127.0.0.1:${BACKEND_PORT}（库 ${DB}，提示词 ${VERSION}），Agent 127.0.0.1:$AGENT_PORT"
