#!/usr/bin/env bash
# 栖木采购：每个已完成单元的验证命令。
# 从工作区根目录运行：bash qimu-procurement/scripts/verify.sh
# 只运行当前项目里已经存在的部分；一个都没有时失败，避免空跑通过。
set -euo pipefail

cd "$(dirname "$0")/../.."

ran=0

if [ -f qimu-procurement/backend/pyproject.toml ]; then
  echo "== 后端：代码检查、类型检查和全部 pytest 测试和行覆盖率（≥80%） =="
  (
    cd qimu-procurement/backend
    uv run ruff check .
    uv run mypy app
    uv run --locked pytest tests -q --cov=app --cov-report=term-missing --cov-report=json:coverage.json --cov-fail-under=80
  )
  ran=$((ran + 1))
elif [ -d qimu-procurement/backend/tests/engine ]; then
  echo "== 补货计算：pytest 测试 =="
  uv run --no-project --python 3.12 --with pytest python -m pytest -o pythonpath=qimu-procurement/backend qimu-procurement/backend/tests/engine -q
  ran=$((ran + 1))
fi

if [ -f test-data/knowledge/validate_scenarios.py ]; then
  echo "== 知识案例：独立复算合成数据 =="
  uv run --project qimu-procurement/backend --locked python test-data/knowledge/validate_scenarios.py
  ran=$((ran + 1))
fi

if [ -f qimu-procurement/agentcore/pyproject.toml ]; then
  echo "== AgentCore：本地 HTTP 协议与 Nova 测试（不调用 AWS） =="
  (
    cd qimu-procurement/agentcore
    uv run --locked pytest -q
  )
  ran=$((ran + 1))
fi

if [ -f qimu-procurement/agent/pyproject.toml ]; then
  echo "== Agent：pytest 测试（假模型和替身工具，不调用 AWS） =="
  uv run --project qimu-procurement/agent --locked pytest qimu-procurement/agent/tests -q
  ran=$((ran + 1))
fi

if [ -f qimu-procurement/evaluation/pyproject.toml ]; then
  echo "== 评估：代码检查和 pytest 测试（录好的样例，不调用后端和 AWS） =="
  uv run --project qimu-procurement/evaluation --locked ruff check qimu-procurement/evaluation
  uv run --project qimu-procurement/evaluation --locked pytest qimu-procurement/evaluation/tests -q
  ran=$((ran + 1))
fi

if [ -f qimu-procurement/frontend/package.json ]; then
  echo "== 前端：代码检查、类型检查、Vitest 测试、行覆盖率（≥80%）和生产构建 =="
  npm --prefix qimu-procurement/frontend run lint
  npm --prefix qimu-procurement/frontend run typecheck
  npm --prefix qimu-procurement/frontend run test:coverage
  NEXT_TELEMETRY_DISABLED=1 npm --prefix qimu-procurement/frontend run build
  ran=$((ran + 1))
fi

if [ "$ran" -eq 0 ]; then
  echo "没有找到可以验证的代码（qimu-procurement/backend 或 qimu-procurement/frontend）" >&2
  exit 1
fi

echo "== 验证通过（$ran 部分） =="
