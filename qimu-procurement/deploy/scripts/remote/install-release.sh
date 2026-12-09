#!/usr/bin/env bash
# 在 EC2 实例上以 root 执行（由 02-app-release.sh 经 SSM Run Command 调用），不在本机运行。
# 参数：<发布桶> <发布编号> <CloudFront 域名> <SSM 参数路径> <区域>
# 密钥只从 SSM SecureString 读取，写入 /etc/qimu/backend.env（root:qimu 0640），不打印。
set -euo pipefail
BUCKET="$1"; RELEASE_ID="$2"; DOMAIN="$3"; PARAM_PATH="$4"; REGION="$5"
export AWS_REGION="$REGION" AWS_DEFAULT_REGION="$REGION"

NODE_VERSION="v24.23.0"
APP_ROOT=/opt/qimu/app
RELEASE_DIR="$APP_ROOT/releases/$RELEASE_ID"
DATA_DIR=/var/lib/qimu
DB_FILE="$DATA_DIR/qimu.db"
ENV_DIR=/etc/qimu
RUN_AS=(runuser -u qimu --)
export UV_CACHE_DIR=/opt/qimu/.cache/uv

log() { printf '[install %s] %s\n' "$(date +%H:%M:%S)" "$*"; }

install_node() {
  if [ -x "/opt/qimu/node/bin/node" ] && [ "$(/opt/qimu/node/bin/node --version)" = "$NODE_VERSION" ]; then
    return 0
  fi
  local tarball="node-$NODE_VERSION-linux-arm64.tar.xz" tmp
  tmp=$(mktemp -d)
  curl -fsSL -o "$tmp/$tarball" "https://nodejs.org/dist/$NODE_VERSION/$tarball"
  curl -fsSL -o "$tmp/SHASUMS256.txt" "https://nodejs.org/dist/$NODE_VERSION/SHASUMS256.txt"
  (cd "$tmp" && grep " $tarball\$" SHASUMS256.txt | sha256sum -c -)
  rm -rf /opt/qimu/node && mkdir -p /opt/qimu/node
  tar -xJf "$tmp/$tarball" -C /opt/qimu/node --strip-components=1
  rm -rf "$tmp"
  log "Node $NODE_VERSION 已安装"
}

param() {
  aws ssm get-parameter --name "$PARAM_PATH/$1" --with-decryption \
    --query Parameter.Value --output text 2>/dev/null || true
}

# 前端构建时写入的助手渠道（STAGING、PROD 或 rules），由 write_backend_env 设定，build_frontend 使用。
AGENT_CHANNEL=rules

write_backend_env() {
  local password signing_key runtime_arn mode tool_url qualifier prompt_version
  password=$(param demo-password)
  signing_key=$(param mcp-signing-key)
  [ -n "$password" ] && [ -n "$signing_key" ] || { log "缺少 SSM 密钥参数"; exit 1; }
  runtime_arn=$(param agent/runtime-arn)
  mode=$(param assistant-mode)
  tool_url=$(param agent/tool-url)
  qualifier=$(param agent/qualifier)
  prompt_version=$(param agent/prompt-version)
  [ "$mode" = agentcore ] && [ -z "$runtime_arn" ] && mode=rules
  mode=${mode:-rules}
  qualifier=${qualifier:-STAGING}
  case "$qualifier" in STAGING|PROD) ;; *) log "agent/qualifier 只能是 STAGING 或 PROD，当前 $qualifier"; exit 1 ;; esac
  prompt_version=${prompt_version:-v5}
  # 与后端 QM_AGENT_PROMPT_VERSION 的可选值一致，在切换发布前就拦下。
  case "$prompt_version" in v[1-5]) ;; *) log "agent/prompt-version 只能是 v1 到 v5，当前 $prompt_version"; exit 1 ;; esac
  if [ "$mode" = agentcore ]; then AGENT_CHANNEL=$qualifier; else AGENT_CHANNEL=rules; fi
  umask 027
  cat > "$ENV_DIR/backend.env.new" <<EOF
QM_DATABASE_URL=sqlite:///$DB_FILE
QM_SEED_DIR=$APP_ROOT/current/test-data
QM_DEMO_PASSWORD=$password
QM_MCP_SIGNING_KEY=$signing_key
QM_MCP_ALLOWED_HOSTS=$DOMAIN
QM_MCP_ALLOWED_ORIGINS=https://$DOMAIN
QM_ASSISTANT_MODE=$mode
QM_AGENT_QUALIFIER=$qualifier
QM_AGENT_REGION=$REGION
QM_AGENT_TOOL_URL=${tool_url:-https://$DOMAIN/mcp}
QM_AGENT_PROMPT_VERSION=$prompt_version
QM_AGENT_MODEL_ID=us.amazon.nova-2-lite-v1:0
AWS_REGION=$REGION
EOF
  if [ -n "$runtime_arn" ]; then
    printf 'QM_AGENT_RUNTIME_ARN=%s\n' "$runtime_arn" >> "$ENV_DIR/backend.env.new"
  fi
  cat > "$ENV_DIR/frontend.env.new" <<EOF
NODE_ENV=production
QM_BACKEND_URL=http://127.0.0.1:8000
NEXT_TELEMETRY_DISABLED=1
NEXT_PUBLIC_QM_AGENT_CHANNEL=$AGENT_CHANNEL
EOF
  chown root:qimu "$ENV_DIR/backend.env.new" "$ENV_DIR/frontend.env.new"
  chmod 0640 "$ENV_DIR/backend.env.new" "$ENV_DIR/frontend.env.new"
  mv "$ENV_DIR/backend.env.new" "$ENV_DIR/backend.env"
  mv "$ENV_DIR/frontend.env.new" "$ENV_DIR/frontend.env"
  log "服务配置已写入（助手模式 ${mode}，Agent 端点 ${qualifier}，提示词 ${prompt_version}，前端渠道 ${AGENT_CHANNEL}）"
}

unpack_release() {
  mkdir -p "$RELEASE_DIR"
  aws s3 cp --only-show-errors "s3://$BUCKET/releases/$RELEASE_ID/app.tar.gz" "$RELEASE_DIR/app.tar.gz"
  tar -xzf "$RELEASE_DIR/app.tar.gz" -C "$RELEASE_DIR" && rm -f "$RELEASE_DIR/app.tar.gz"
  chown -R qimu:qimu "$RELEASE_DIR"
}

build_backend() {
  local dir="$RELEASE_DIR/qimu-procurement/backend"
  "${RUN_AS[@]}" env UV_CACHE_DIR="$UV_CACHE_DIR" /usr/local/bin/uv sync --project "$dir" --locked --no-dev --python python3.12
}

migrate_and_seed() {
  local dir="$RELEASE_DIR/qimu-procurement/backend" first_run=0
  # 首次部署以「是否导入过初始数据」为准：上次首次部署中途失败时，库文件可能已建好但没有数据。
  [ -f "$DATA_DIR/.seeded" ] || first_run=1
  if [ -f "$DB_FILE" ]; then
    cp -p "$DB_FILE" "$DATA_DIR/qimu.db.bak-$RELEASE_ID"
    ls -1t "$DATA_DIR"/qimu.db.bak-* | tail -n +6 | xargs -r rm -f
  fi
  # 用 systemd-run 带上服务的 EnvironmentFile 执行，密钥不出现在命令行；种子数据取本次发布目录。
  # systemd 中 EnvironmentFile 的值会覆盖 --setenv，所以用排在后面的第二个 EnvironmentFile 改 QM_SEED_DIR
  # （首次部署时 current 还不存在）。
  printf 'QM_SEED_DIR=%s\n' "$RELEASE_DIR/test-data" > "$RELEASE_DIR/seed.env"
  chmod 0644 "$RELEASE_DIR/seed.env"
  local run=(systemd-run --quiet --wait --pipe --collect --uid=qimu --gid=qimu
    "--working-directory=$dir" "--property=EnvironmentFile=$ENV_DIR/backend.env"
    "--property=EnvironmentFile=$RELEASE_DIR/seed.env")
  "${run[@]}" "$dir/.venv/bin/alembic" upgrade head
  if [ "$first_run" = 1 ]; then
    "${run[@]}" "$dir/.venv/bin/python" -m app.seed reset
    touch "$DATA_DIR/.seeded"
    log "首次部署：已按迁移建库并导入初始数据"
  else
    log "已有数据库：已备份并升级到最新迁移（未重置数据）"
  fi
}

build_frontend() {
  local dir="$RELEASE_DIR/qimu-procurement/frontend"
  "${RUN_AS[@]}" env HOME=/opt/qimu PATH="/opt/qimu/node/bin:$PATH" NODE_ENV=production \
    QM_BACKEND_URL=http://127.0.0.1:8000 NEXT_TELEMETRY_DISABLED=1 \
    NEXT_PUBLIC_QM_AGENT_CHANNEL="$AGENT_CHANNEL" \
    bash -c "cd '$dir' && npm ci --include=dev --no-audit --no-fund && npm run build"
}

switch_and_restart() {
  ln -sfn "$RELEASE_DIR" "$APP_ROOT/current.new" && mv -T "$APP_ROOT/current.new" "$APP_ROOT/current"
  install -m 0644 "$RELEASE_DIR/qimu-procurement/deploy/systemd/qimu-backend.service" /etc/systemd/system/
  install -m 0644 "$RELEASE_DIR/qimu-procurement/deploy/systemd/qimu-frontend.service" /etc/systemd/system/
  systemctl daemon-reload
  systemctl enable qimu-backend qimu-frontend >/dev/null
  systemctl restart qimu-backend
  systemctl restart qimu-frontend
}

health_check() {
  local i
  for i in $(seq 1 30); do
    if curl -fsS -o /dev/null http://127.0.0.1:8000/openapi.json \
      && curl -fsS -o /dev/null http://127.0.0.1:3000/; then
      log "健康检查通过（第 $i 次）"
      return 0
    fi
    sleep 5
  done
  log "健康检查失败"; systemctl --no-pager status qimu-backend qimu-frontend | tail -30; exit 1
}

prune_releases() {
  ls -1dt "$APP_ROOT"/releases/* | tail -n +4 | xargs -r rm -rf
}

log "发布 $RELEASE_ID 开始"
install -d -o qimu -g qimu "$APP_ROOT/releases" /opt/qimu/.cache "$DATA_DIR" /var/log/qimu
install_node
unpack_release
write_backend_env
build_backend
migrate_and_seed
build_frontend
switch_and_restart
health_check
prune_releases
log "发布 $RELEASE_ID 完成"
