"use client";

import Link from "next/link";
import { useCallback } from "react";
import { Card } from "@/components/Card";
import { PageHeading } from "@/components/PageHeading";
import { Skeleton } from "@/components/Skeleton";
import { EmptyState, ErrorState, ForbiddenState } from "@/components/States";
import { Table, type Column } from "@/components/Table";
import { getAgentRun, getAgentRunByPo } from "@/lib/endpoints";
import { errorText, isForbidden, isNotFound } from "@/lib/errorText";
import { formatDateTime } from "@/lib/format";
import { labelOf, ROLE_LABELS } from "@/lib/labels";
import type { AgentRunDetail, AgentRunStep, AgentRunTurn, Role } from "@/lib/types";
import { useApiData } from "@/lib/useApiData";
import {
  formatDuration,
  formatTokens,
  MODE_LABELS,
  RUN_STATUS_LABELS,
  STEP_TYPE_LABELS,
  toolLabel,
} from "./runLabels";

const stepColumns: Column<AgentRunStep>[] = [
  { key: "seq", header: "序号", numeric: true, render: (step) => step.seq },
  { key: "type", header: "类型", render: (step) => labelOf(STEP_TYPE_LABELS, step.type) },
  {
    key: "name",
    header: "名称",
    render: (step) =>
      step.type === "tool" ? `${toolLabel(step.name)}（${step.name}）` : step.name,
  },
  { key: "input", header: "输入摘要", render: (step) => <Summary text={step.input_summary} /> },
  { key: "output", header: "输出摘要", render: (step) => <Summary text={step.output_summary} /> },
  { key: "started", header: "开始时间", render: (step) => formatDateTime(step.started_at) },
  {
    key: "duration",
    header: "耗时",
    numeric: true,
    render: (step) => formatDuration(step.duration_ms),
  },
  {
    key: "tokens",
    header: "token（输入 / 输出）",
    numeric: true,
    render: (step) => formatTokens(step.input_tokens, step.output_tokens),
  },
  { key: "error", header: "错误", render: (step) => step.error ?? "-" },
];

function Summary({ text }: { text: string | null }) {
  return <span className="qm-run-text">{text || "-"}</span>;
}

function TurnCard({ turn, role }: { turn: AgentRunTurn; role: Role }) {
  const titleId = `agent-run-turn-${turn.turn_no}`;
  const steps = [...turn.steps].sort((a, b) => a.seq - b.seq);
  return (
    <Card testId="agent-run-turn" labelledBy={titleId}>
      <h2 id={titleId} className="qm-run-turn-title">
        第 {turn.turn_no} 轮 · {labelOf(RUN_STATUS_LABELS, turn.status)} ·{" "}
        {formatDateTime(turn.created_at)}
      </h2>
      <dl className="qm-run-facts">
        <dt>用户问题</dt>
        <dd className="qm-run-text">{turn.user_message}</dd>
        <dt>回答</dt>
        <dd className="qm-run-text">{turn.reply || "-"}</dd>
        <dt>耗时 · token</dt>
        <dd>
          {formatDuration(turn.duration_ms)} · {formatTokens(turn.input_tokens, turn.output_tokens)}
        </dd>
        <dt>本轮可生成草稿</dt>
        <dd>{turn.may_draft ? "是（用户明确要求）" : "否"}</dd>
        {turn.po_no ? (
          <>
            <dt>生成的草稿</dt>
            <dd>
              {role === "buyer" ? (
                <Link
                  href={`/orders/${encodeURIComponent(turn.po_no)}`}
                  data-testid="agent-run-order-link"
                >
                  {turn.po_no}
                </Link>
              ) : (
                turn.po_no
              )}
            </dd>
          </>
        ) : null}
        {turn.trace_id ? (
          <>
            <dt>轨迹编号</dt>
            <dd>{turn.trace_id}</dd>
          </>
        ) : null}
        {turn.error ? (
          <>
            <dt>错误</dt>
            <dd className="qm-tone-danger">{turn.error}</dd>
          </>
        ) : null}
      </dl>
      {steps.length ? (
        <Table
          caption={`第 ${turn.turn_no} 轮的模型调用和工具调用`}
          columns={stepColumns}
          rows={steps}
          rowKey={(step) => String(step.step_id)}
          testId="agent-run-steps"
        />
      ) : (
        <p className="qm-secondary">本轮没有记录模型调用或工具调用。</p>
      )}
    </Card>
  );
}

function Trace({ detail, role }: { detail: AgentRunDetail; role: Role }) {
  const { session } = detail;
  const turns = [...detail.turns].sort((a, b) => a.turn_no - b.turn_no);
  return (
    <>
      <PageHeading
        section="助手运行记录"
        title="会话轨迹"
        description={`会话 ${session.session_id}`}
      />
      <dl className="qm-run-facts qm-run-session" data-testid="agent-run-session">
        <dt>用户</dt>
        <dd>
          {session.user_id}（{labelOf(ROLE_LABELS, session.user_role)}）
        </dd>
        <dt>模式</dt>
        <dd>{labelOf(MODE_LABELS, session.mode)}</dd>
        <dt>提示词 · 模型</dt>
        <dd>
          {session.prompt_version ?? "-"} · {session.model_id ?? "-"}
        </dd>
        <dt>开始 · 最近活动</dt>
        <dd>
          {formatDateTime(session.started_at)} · {formatDateTime(session.last_active_at)}
        </dd>
        <dt>轮数 · token</dt>
        <dd>
          {session.turn_count} 轮 ·{" "}
          {formatTokens(session.total_input_tokens, session.total_output_tokens)}
        </dd>
        <dt>状态</dt>
        <dd>{labelOf(RUN_STATUS_LABELS, session.status)}</dd>
      </dl>
      <ol className="qm-run-turns" aria-label="各轮对话">
        {turns.map((turn) => (
          <li key={String(turn.turn_id)}>
            <TurnCard turn={turn} role={role} />
          </li>
        ))}
      </ol>
    </>
  );
}

interface TraceLoaderProps {
  loader: () => Promise<AgentRunDetail>;
  role: Role;
  notFound: string;
}

function TraceLoader({ loader, role, notFound }: TraceLoaderProps) {
  const { data, error, loading, reload } = useApiData(loader);
  const back =
    role === "buyer" ? (
      <Link href="/orders" className="qm-back-link" data-testid="agent-run-back-link">
        &lt; 返回我的采购单
      </Link>
    ) : (
      <Link href="/agent-runs" className="qm-back-link" data-testid="agent-run-back-link">
        &lt; 返回运行记录
      </Link>
    );
  let content;
  if (loading) content = <Skeleton count={2} />;
  else if (error && isForbidden(error))
    content = <ForbiddenState message="你没有权限查看这个会话" />;
  else if (error && isNotFound(error)) content = <EmptyState message={notFound} />;
  else if (error)
    content = <ErrorState message={errorText(error, "会话轨迹没有加载出来")} onRetry={reload} />;
  else if (data) content = <Trace detail={data} role={role} />;
  return (
    <>
      {back}
      {content}
    </>
  );
}

/** 单个会话的完整轨迹（FR7.3）。 */
export function AgentRunDetailView({ sessionId, role }: { sessionId: string; role: Role }) {
  const loader = useCallback(() => getAgentRun(sessionId), [sessionId]);
  return <TraceLoader loader={loader} role={role} notFound="没有找到这个会话" />;
}

/** 从采购单跳到生成它的对话（FR7.4）。 */
export function AgentRunByPoView({ poNo, role }: { poNo: string; role: Role }) {
  const loader = useCallback(() => getAgentRunByPo(poNo), [poNo]);
  return (
    <TraceLoader
      loader={loader}
      role={role}
      notFound={`采购单 ${poNo} 不是由助手对话生成的，或对话记录已不存在`}
    />
  );
}
