#!/usr/bin/env bash
# 回退 Web 应用：经 SSM Run Command 在实例上把 /opt/qimu/app/current 切回上一个发布（或指定的发布），
# 可选恢复最新的数据库备份，重启 qimu-backend 和 qimu-frontend，做与 install-release.sh 相同的健康检查。
# 先只读查看发布列表和回退目标，输入 yes 后才改动。/etc/qimu/*.env 保持不变（值来自当前 SSM 参数）。
#
# 用法：bash qimu-procurement/deploy/scripts/05-web-rollback.sh [发布编号，默认 current 的上一个]
# 环境变量：RESTORE_DB=yes|no（默认 no；yes 时先停后端，保留当前数据库副本，再恢复最新的 qimu.db.bak-*）
set -euo pipefail
source "$(dirname "$0")/lib.sh"

require_tools aws jq
require_identity

target="${1:-}"
if [ -n "$target" ] && ! [[ "$target" =~ ^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12,40}$ ]]; then
  die "发布编号格式不对：${target}（例如 20261208T101500Z-0123456789ab）"
fi
restore_db="${RESTORE_DB:-no}"
case "$restore_db" in yes|no) ;; *) die "RESTORE_DB 只能是 yes 或 no" ;; esac

instance=$(stack_output "$WEB_STACK" InstanceId)
[ -n "$instance" ] && [ "$instance" != None ] || die "找不到 $WEB_STACK 的实例，请先运行 01-web-stack.sh"

# 在实例上执行的脚本。MODE=plan 只读；MODE=apply 才切换。变量由本机校验后写在开头。
read -r -d '' remote_body <<'REMOTE' || true
APP_ROOT=/opt/qimu/app
DATA_DIR=/var/lib/qimu
DB_FILE="$DATA_DIR/qimu.db"
log() { printf '[rollback %s] %s\n' "$(date +%H:%M:%S)" "$*"; }
fail() { log "ERROR: $*"; exit 1; }

[ -L "$APP_ROOT/current" ] || fail "没有 $APP_ROOT/current"
current=$(basename "$(readlink -f "$APP_ROOT/current")")
mapfile -t releases < <(find "$APP_ROOT/releases" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | sort)
[ "${#releases[@]}" -gt 0 ] || fail "没有发布目录"
log "已有发布（旧到新）："
found=0
for r in "${releases[@]}"; do
  if [ "$r" = "$current" ]; then log "  ${r}（当前）"; found=1; else log "  $r"; fi
done
[ "$found" = 1 ] || fail "current 指向的 $current 不在发布目录中"

if [ -z "$TARGET" ]; then
  for r in "${releases[@]}"; do
    if [ "$r" = "$current" ]; then break; fi
    TARGET=$r
  done
  [ -n "$TARGET" ] || fail "当前发布 $current 之前没有可回退的发布"
fi
[ "$TARGET" != "$current" ] || fail "目标就是当前发布 $current"
dir="$APP_ROOT/releases/$TARGET"
[ -d "$dir" ] || fail "没有发布目录 $dir"
[ -x "$dir/qimu-procurement/backend/.venv/bin/uvicorn" ] || fail "$TARGET 的后端没有安装完成"
[ -f "$dir/qimu-procurement/frontend/.next/BUILD_ID" ] || fail "$TARGET 的前端没有构建完成"

backup=$(ls -1t "$DATA_DIR"/qimu.db.bak-* 2>/dev/null | head -n 1 || true)
log "当前：${current}；回退到：$TARGET"
if [ "$RESTORE_DB" = yes ]; then
  [ -n "$backup" ] || fail "没有数据库备份（$DATA_DIR/qimu.db.bak-*）"
  log "将恢复数据库备份：$(basename "$backup")（当前数据库先另存一份）"
else
  log "不恢复数据库（最新备份：$(basename "${backup:-无}")）"
fi
printf 'ROLLBACK_CURRENT=%s\nROLLBACK_TARGET=%s\n' "$current" "$TARGET"
[ "$MODE" = apply ] || exit 0
[ "$current" = "$EXPECT_CURRENT" ] || fail "当前发布已变为 ${current}，与确认时不同，已停止"

if [ "$RESTORE_DB" = yes ]; then
  systemctl stop qimu-backend
  keep="$DATA_DIR/qimu.db.before-rollback-$(date -u +%Y%m%dT%H%M%SZ)"
  cp -p "$DB_FILE" "$keep"
  for ext in -wal -shm; do
    if [ -f "$DB_FILE$ext" ]; then mv "$DB_FILE$ext" "$keep$ext"; fi
  done
  cp -p "$backup" "$DB_FILE.restore"
  chown qimu:qimu "$DB_FILE.restore"
  mv -f "$DB_FILE.restore" "$DB_FILE"
  log "数据库已恢复为 $(basename "$backup")，原数据库保留在 $keep"
fi

ln -sfn "$dir" "$APP_ROOT/current.new" && mv -T "$APP_ROOT/current.new" "$APP_ROOT/current"
install -m 0644 "$dir/qimu-procurement/deploy/systemd/qimu-backend.service" /etc/systemd/system/
install -m 0644 "$dir/qimu-procurement/deploy/systemd/qimu-frontend.service" /etc/systemd/system/
systemctl daemon-reload
systemctl restart qimu-backend
systemctl restart qimu-frontend

for i in $(seq 1 30); do
  if curl -fsS -o /dev/null http://127.0.0.1:8000/openapi.json \
    && curl -fsS -o /dev/null http://127.0.0.1:3000/; then
    log "健康检查通过（第 $i 次）"
    log "回退完成：current 为 $TARGET"
    exit 0
  fi
  sleep 5
done
log "健康检查失败"; systemctl --no-pager status qimu-backend qimu-frontend | tail -30; exit 1
REMOTE

# 经 SSM 执行远程脚本，等待结束，把标准输出写到标准输出；失败时返回非 0。
run_remote() {
  local mode="$1" remote_target="$2" expect_current="$3" script commands command_id status=Pending
  script=$(printf 'set -euo pipefail\nMODE=%s\nTARGET=%s\nEXPECT_CURRENT=%s\nRESTORE_DB=%s\n%s\n' \
    "$mode" "$remote_target" "$expect_current" "$restore_db" "$remote_body")
  commands=$(jq -cn --arg s "$script" '{commands: [$s]}') || return 1
  command_id=$(aws ssm send-command --instance-ids "$instance" --document-name AWS-RunShellScript \
    --comment "qimu web rollback $mode" --timeout-seconds 900 \
    --parameters "$commands" --cloud-watch-output-config \
    "CloudWatchOutputEnabled=true,CloudWatchLogGroupName=/$PROJECT/web" \
    --query Command.CommandId --output text) || { log "SSM 命令发送失败"; return 1; }
  [ -n "$command_id" ] || { log "SSM 没有返回命令编号"; return 1; }
  log "SSM 命令 ${command_id}（${mode}）已发送，等待完成"
  for _ in $(seq 1 90); do
    status=$(aws ssm get-command-invocation --command-id "$command_id" --instance-id "$instance" \
      --query Status --output text 2>/dev/null || echo Pending)
    case "$status" in
      Success|Failed|Cancelled|TimedOut|Cancelling) break ;;
    esac
    sleep 10
  done
  aws ssm get-command-invocation --command-id "$command_id" --instance-id "$instance" \
    --query StandardOutputContent --output text
  [ "$status" = Success ] || { log "SSM 命令 ${command_id} 状态 ${status}，完整输出见 CloudWatch 日志组 /${PROJECT}/web"; return 1; }
}

plan=$(run_remote plan "$target" "") || { printf '%s\n' "$plan" >&2; die "查看回退目标失败"; }
printf '%s\n' "$plan" | grep -v '^ROLLBACK_' >&2
current=$(printf '%s\n' "$plan" | sed -n 's/^ROLLBACK_CURRENT=//p')
target=$(printf '%s\n' "$plan" | sed -n 's/^ROLLBACK_TARGET=//p')
[ -n "$current" ] && [ -n "$target" ] || die "没有取得当前发布和回退目标"

confirm "在实例 $instance 上把 current 从 $current 切回 ${target}（恢复数据库：${restore_db}）并重启服务？"

if ! output=$(run_remote apply "$target" "$current"); then
  printf '%s\n' "$output" | tail -30 >&2
  die "回退失败。查看实例上 systemctl status qimu-backend qimu-frontend，或重新发布 02-app-release.sh"
fi
printf '%s\n' "$output" | grep -v '^ROLLBACK_' | tail -20 >&2
log "Web 已回退到 $target"
