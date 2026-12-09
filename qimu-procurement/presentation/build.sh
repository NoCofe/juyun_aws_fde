#!/usr/bin/env bash
# 网页版 PPT 的数据准备：把评估汇总复制到 presentation/data/。
# 在工作区根目录运行：bash qimu-procurement/presentation/build.sh
#
# 同时生成 .js 版本（window.QIMU_SUMMARY），这样直接双击 index.html（file://）
# 浏览器不允许读取 JSON 时也能显示。用本地服务打开时读 summary.json：
#   python3 -m http.server 8090 --directory qimu-procurement/presentation
set -euo pipefail

cd "$(dirname "$0")"

source_file=../evaluation/results/summary.json

if [ -f "$source_file" ]; then
  cp "$source_file" data/summary.json
  { printf 'window.QIMU_SUMMARY = '; cat data/summary.json; printf ';\n'; } > data/summary.js
  echo "已复制评估结果：data/summary.json、data/summary.js"
else
  echo "还没有 evaluation/results/summary.json（先运行评估和 python -m qimu_eval.compare）；幻灯片显示示例数据。"
fi

{ printf 'window.QIMU_SUMMARY_SAMPLE = '; cat data/summary.sample.json; printf ';\n'; } > data/summary.sample.js
echo "已生成示例数据：data/summary.sample.js"
