"use client";

import Link from "next/link";
import { useCallback, useState } from "react";
import { Button } from "@/components/Button";
import { PageHeading } from "@/components/PageHeading";
import { Skeleton } from "@/components/Skeleton";
import { EmptyState, ErrorState, ForbiddenState } from "@/components/States";
import { Table, type Column } from "@/components/Table";
import { listAgentRuns } from "@/lib/endpoints";
import { errorText, isForbidden } from "@/lib/errorText";
import { formatDateTime } from "@/lib/format";
import { labelOf, ROLE_LABELS } from "@/lib/labels";
import type { AgentRunSession } from "@/lib/types";
import { useApiData } from "@/lib/useApiData";
import { formatTokens, MODE_LABELS, RUN_STATUS_LABELS } from "./runLabels";

const columns: Column<AgentRunSession>[] = [
  {
    key: "user",
    header: "用户",
    render: (row) => `${row.user_id}（${labelOf(ROLE_LABELS, row.user_role)}）`,
  },
  { key: "mode", header: "模式", render: (row) => labelOf(MODE_LABELS, row.mode) },
  { key: "started", header: "开始时间", render: (row) => formatDateTime(row.started_at) },
  { key: "active", header: "最近活动", render: (row) => formatDateTime(row.last_active_at) },
  { key: "turns", header: "轮数", numeric: true, render: (row) => row.turn_count },
  {
    key: "tokens",
    header: "token（输入 / 输出）",
    numeric: true,
    render: (row) => formatTokens(row.total_input_tokens, row.total_output_tokens),
  },
  {
    key: "status",
    header: "状态",
    render: (row) => labelOf(RUN_STATUS_LABELS, row.last_status ?? "-"),
  },
  {
    key: "open",
    header: "轨迹",
    render: (row) => (
      <Link
        href={`/agent-runs/${encodeURIComponent(row.session_id)}`}
        data-testid="agent-runs-open-link"
      >
        查看轨迹
      </Link>
    ),
  },
];

/** 助手运行记录：会话列表（FR7.3）。后端按角色过滤：管理员看全部，其他人看自己的。 */
export function AgentRunsView() {
  const [page, setPage] = useState(1);
  const loader = useCallback(() => listAgentRuns(page), [page]);
  const { data, error, loading, reload } = useApiData(loader);

  let content;
  if (loading) content = <Skeleton count={2} />;
  else if (error && isForbidden(error))
    content = <ForbiddenState message="你没有权限查看助手运行记录" />;
  else if (error)
    content = <ErrorState message={errorText(error, "运行记录没有加载出来")} onRetry={reload} />;
  else if (!data || data.items.length === 0)
    content = <EmptyState message="还没有助手对话记录" testId="agent-runs-empty" />;
  else {
    const pages = Math.max(1, Math.ceil(data.total / Math.max(1, data.page_size)));
    content = (
      <>
        <Table
          caption="助手会话列表"
          columns={columns}
          rows={data.items}
          rowKey={(row) => row.session_id}
          testId="agent-runs-table"
        />
        <nav className="qm-run-pagination" aria-label="翻页">
          <Button
            variant="secondary"
            small
            disabled={page <= 1}
            onClick={() => setPage(page - 1)}
            testId="agent-runs-prev-button"
          >
            上一页
          </Button>
          <span data-testid="agent-runs-page">
            第 {data.page} / {pages} 页，共 {data.total} 个会话
          </span>
          <Button
            variant="secondary"
            small
            disabled={page >= pages}
            onClick={() => setPage(page + 1)}
            testId="agent-runs-next-button"
          >
            下一页
          </Button>
        </nav>
      </>
    );
  }

  return (
    <>
      <PageHeading
        section="采购助手"
        title="助手运行记录"
        description="每个会话的模型调用和工具调用，按时间顺序排列；参数和结果只保存摘要。"
      />
      {content}
    </>
  );
}
