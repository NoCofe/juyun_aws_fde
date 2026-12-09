#!/usr/bin/env bash
# 列出结果文件里 v2 判失败的题：失败的检查、每轮回答开头和步骤（类型:名称:执行方）。
#   bash qimu-procurement/evaluation/scripts/show-failures.sh <结果文件> [题号]
set -euo pipefail
file="${1:?用法：show-failures.sh <结果文件> [题号]}"
only="${2:-}"
jq -r --arg only "$only" '
  .cases[]
  | select(($only == "" and .score_v2.passed != true) or .score_v2.case_id == $only)
  | "== \(.score_v2.case_id)  v1=\(.score.passed)  v2=\(.score_v2.passed)  类别=\(.score_v2.failure_categories | join(","))",
    ( [.score_v2.turns[]? | .turn as $t | .checks[] | select(.status != "pass") | "  第\($t)轮 [\(.status)] \(.check)：\(.detail)"] | .[] ),
    ( [.score_v2.case_checks[]? | select(.status != "pass") | "  整题 [\(.status)] \(.check)：\(.detail)"] | .[] ),
    ( [.observation.turns[]? | "  回答：" + ((.reply // "") | gsub("\n"; " ") | .[0:260]) , "  步骤：" + ([.steps[]? | "\(.type):\(.name):\(.caller // "")"] | join(", "))] | .[] )
' "$file"
