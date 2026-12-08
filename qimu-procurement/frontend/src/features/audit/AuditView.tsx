"use client";

import { useState, type FormEvent } from "react";
import { Button } from "@/components/Button";
import { Money } from "@/components/Money";
import { PageHeading } from "@/components/PageHeading";
import { Skeleton } from "@/components/Skeleton";
import { EmptyState, ErrorState, ForbiddenState } from "@/components/States";
import { Table } from "@/components/Table";
import { ApiError, apiRequest, isApiError } from "@/lib/api";
import { getAudit } from "@/lib/endpoints";
import { errorText } from "@/lib/errorText";
import { formatDate, formatDateTime } from "@/lib/format";
import { AUDIT_ACTION_LABELS, labelOf } from "@/lib/labels";
import type { AuditEvent } from "@/lib/types";

interface AssistantTrace {
  po_no: string;
  source: "CHAT" | "WEB";
  question: string | null;
  actor_id: string;
  generated_at: string;
}

type QueryState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "done"; items: AuditEvent[]; trace?: AssistantTrace }
  | { kind: "error"; error: ApiError };

function Amounts({ event }: { event: AuditEvent }) {
  return (
    <>
      <Money value={event.suggested_total_cny} />/<Money value={event.current_total_cny} />/
      <Money value={event.decision_amount_cny} />
    </>
  );
}

function AuditTable({ items }: { items: AuditEvent[] }) {
  return (
    <Table
      caption="审计记录"
      testId="audit-table"
      rows={items}
      rowKey={(event) => event.event_id}
      columns={[
        { key: "time", header: "时间", render: (event) => formatDateTime(event.occurred_at) },
        {
          key: "action",
          header: "操作",
          render: (event) => labelOf(AUDIT_ACTION_LABELS, event.action),
        },
        { key: "actor", header: "操作人", render: (event) => event.actor_name ?? event.actor_id },
        {
          key: "amounts",
          header: "建议/当前/判定金额",
          render: (event) => <Amounts event={event} />,
        },
        {
          key: "synced",
          header: "数据同步时间",
          render: (event) => formatDateTime(event.data_synced_at),
        },
        {
          key: "moa",
          header: "起订额（生效日期）",
          render: (event) => (
            <>
              <Money value={event.moa.moa_cny} />（{formatDate(event.moa.effective_from)}）
            </>
          ),
        },
        { key: "reason", header: "原因", render: (event) => event.reason ?? "-" },
      ]}
    />
  );
}

function QueryResult({ state, onRetry }: { state: QueryState; onRetry: () => void }) {
  if (state.kind === "idle") return null;
  if (state.kind === "loading") return <Skeleton count={1} height={200} />;
  if (state.kind === "error") {
    if (state.error.status === 403) return <ForbiddenState />;
    if (state.error.status === 404)
      return <EmptyState message="没有找到这个单号的记录，或你没有权限查看" />;
    return (
      <ErrorState message={errorText(state.error, "审计记录没有查到，请重试")} onRetry={onRetry} />
    );
  }
  if (state.items.length === 0) return <EmptyState message="没有找到这个单号的记录" />;
  return (
    <>
      {state.trace?.source === "CHAT" && state.trace.question ? (
        <section className="qm-card" aria-label="采购助手来源" data-testid="audit-assistant-origin">
          <h2>由采购助手生成</h2>
          <p className="qm-note">
            {state.trace.po_no} · {formatDateTime(state.trace.generated_at)}
          </p>
          <p>{state.trace.question}</p>
        </section>
      ) : null}
      <AuditTable items={state.items} />
    </>
  );
}

/** S6 审计记录（FR12.2）：按单号查询。 */
export function AuditView() {
  const [poNo, setPoNo] = useState("");
  const [state, setState] = useState<QueryState>({ kind: "idle" });
  const [inputError, setInputError] = useState<string | null>(null);

  async function query() {
    const value = poNo.trim();
    if (!value) {
      setInputError("请输入单号");
      return;
    }
    setInputError(null);
    setState({ kind: "loading" });
    try {
      const result = await getAudit(value);
      // The independently authorized provenance lookup must not hide the audit on failure.
      const trace = result.items.length
        ? await apiRequest<AssistantTrace>(`/assistant/traces/${encodeURIComponent(value)}`).catch(
            () => undefined,
          )
        : undefined;
      setState({ kind: "done", items: result.items, trace });
    } catch (cause) {
      const error = isApiError(cause)
        ? cause
        : new ApiError(0, "CLIENT_ERROR", "审计记录没有查到，请重试");
      setState({ kind: "error", error });
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void query();
  }

  return (
    <>
      <PageHeading
        section="业务留痕"
        title="审计记录"
        description="按采购单号查询操作人、金额变化、审批和录入 WMS 的记录。"
      />
      <form className="qm-action-panel" onSubmit={handleSubmit} data-testid="audit-query-form">
        <div className="qm-field">
          <label htmlFor="audit-po-no">单号</label>
          <input
            id="audit-po-no"
            className="qm-input"
            placeholder="QM-20261207-0001"
            value={poNo}
            onChange={(event) => setPoNo(event.target.value)}
            aria-invalid={inputError ? true : undefined}
            data-testid="audit-query-po-no-input"
          />
        </div>
        <Button
          type="submit"
          busy={state.kind === "loading"}
          busyText="正在查询"
          testId="audit-query-submit-button"
        >
          查询
        </Button>
      </form>
      {inputError ? (
        <p className="qm-field-error" role="alert">
          {inputError}
        </p>
      ) : null}
      <QueryResult state={state} onRetry={() => void query()} />
    </>
  );
}
