#!/usr/bin/env bash
# 以已有正式结果与灰度证据生成独立 HTML，可在任意目录执行。
set -euo pipefail
cd "$(dirname "$0")"
python3 build_review.py "$@"
# 保留原评估页面的数据导出契约。
cp ../evaluation/results/summary.json data/summary.json
{ printf 'window.QIMU_SUMMARY = '; cat data/summary.json; printf ';\n'; } > data/summary.js
{ printf 'window.QIMU_SUMMARY_SAMPLE = '; cat data/summary.sample.json; printf ';\n'; } > data/summary.sample.js
echo "已生成可单独转发、离线放映的 index.html"
