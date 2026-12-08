"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useState, type FormEvent } from "react";
import { Alert } from "@/components/Alert";
import { Button } from "@/components/Button";
import { Money } from "@/components/Money";
import { Skeleton } from "@/components/Skeleton";
import { ErrorState, ForbiddenState } from "@/components/States";
import { StatusBadge } from "@/components/StatusBadge";
import { Table } from "@/components/Table";
import { checkTopUp, createDraft, getPlan } from "@/lib/endpoints";
import { errorText, isForbidden } from "@/lib/errorText";
import { formatMoney } from "@/lib/format";
import {
  LINE_TYPE_LABELS,
  MOA_MET_LABEL,
  MOA_NOT_MET_LABEL,
  MOA_OPTION_LABELS,
  NOT_REPLENISHED_LABELS,
  labelOf,
} from "@/lib/labels";
import { useApiData } from "@/lib/useApiData";
import type { Plan, PlanLine } from "@/lib/types";
import { DataFreshness } from "./DataFreshness";
import { MoaText } from "./MoaText";

function PlanLinesTable({ lines }: { lines: PlanLine[] }) {
  return (
    <Table
      caption="凑单方案明细"
      testId="plan-lines-table"
      rows={lines}
      rowKey={(line) => line.sku}
      columns={[
        { key: "name", header: "商品", render: (line) => line.product_name },
        {
          key: "type",
          header: "类型",
          render: (line) => labelOf(LINE_TYPE_LABELS, line.line_type),
        },
        { key: "qty", header: "数量", numeric: true, render: (line) => line.qty },
        {
          key: "unit",
          header: "单价",
          numeric: true,
          render: (line) => <Money value={line.unit_cost_cny} />,
        },
        {
          key: "amount",
          header: "金额",
          numeric: true,
          render: (line) => <Money value={line.amount_cny} />,
        },
        { key: "reason", header: "理由", render: (line) => line.reason },
      ]}
    />
  );
}

/** 凑不够起订额：显示差额和三个选项，没有生成草稿按钮（FR4.3） */
function MoaNotReachable({ plan }: { plan: Plan }) {
  return (
    <section className="qm-section" data-testid="plan-not-reachable">
      <Alert tone="warning" testId="plan-gap-alert">
        候选商品全部加满后合计 {formatMoney(plan.total_cny)}，仍差 {formatMoney(plan.gap_cny)}
        ，不能生成草稿
      </Alert>
      <h2>你可以：</h2>
      <ol className="qm-list" data-testid="plan-options">
        {plan.options.map((option) => (
          <li key={option}>{labelOf(MOA_OPTION_LABELS, option)}</li>
        ))}
      </ol>
    </section>
  );
}

function ExcludedList({ plan }: { plan: Plan }) {
  if (plan.excluded.length === 0) return null;
  return (
    <ul className="qm-list" data-testid="plan-excluded">
      {plan.excluded.map((item) => (
        <li key={item.sku} className="qm-secondary">
          {item.product_name}（{item.sku}）
          {item.reason_code === "DISCONTINUED" ? "已停产，不能用来凑单" : `：${item.reason_code}`}
        </li>
      ))}
    </ul>
  );
}

function TopUpCheck({ supplierId }: { supplierId: string }) {
  const [sku, setSku] = useState("");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ ok: boolean; message: string } | null>(null);

  async function handleCheck(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const productSku = sku.trim();
    if (!productSku || busy) return;
    setBusy(true);
    setFeedback(null);
    try {
      await checkTopUp(supplierId, productSku);
      setFeedback({ ok: true, message: `${productSku} 可以用来凑单，当前方案未更改。` });
    } catch (cause) {
      setFeedback({ ok: false, message: errorText(cause, "没有完成检查，请稍后重试") });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="qm-section" aria-labelledby="plan-top-up-title">
      <h2 id="plan-top-up-title">检查商品能否凑单</h2>
      <form className="qm-row" onSubmit={handleCheck} style={{ alignItems: "flex-end" }}>
        <div className="qm-field">
          <label htmlFor="plan-top-up-sku">商品编号</label>
          <input
            id="plan-top-up-sku"
            className="qm-input"
            value={sku}
            onChange={(event) => {
              setSku(event.target.value);
              setFeedback(null);
            }}
            disabled={busy}
            required
            data-testid="plan-top-up-sku"
          />
        </div>
        <Button
          type="submit"
          disabled={!sku.trim()}
          busy={busy}
          busyText="正在检查"
          testId="plan-top-up-button"
        >
          检查
        </Button>
      </form>
      {feedback ? (
        <Alert tone={feedback.ok ? "success" : "danger"} testId="plan-top-up-feedback">
          {feedback.message}
        </Alert>
      ) : null}
    </section>
  );
}

function GenerateDraft({ plan }: { plan: Plan }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleGenerate() {
    setBusy(true);
    setError(null);
    try {
      const order = await createDraft(plan.supplier_id);
      router.push(`/orders/${encodeURIComponent(order.po_no)}`);
    } catch (cause) {
      setError(errorText(cause, "草稿没有生成，请稍后重试"));
      setBusy(false);
    }
  }

  return (
    <div className="qm-section">
      <div className="qm-row">
        <Button
          onClick={handleGenerate}
          busy={busy}
          busyText="正在生成"
          testId="plan-generate-draft-button"
        >
          生成采购单草稿
        </Button>
        <span className="qm-note">
          生成草稿不会提交，需要你本人确认；这家供应商之前的草稿会作废
        </span>
      </div>
      {error ? (
        <Alert tone="danger" testId="plan-generate-error">
          {error}
        </Alert>
      ) : null}
    </div>
  );
}

function PlanSummary({ plan }: { plan: Plan }) {
  return (
    <div className="qm-row" data-testid="plan-summary">
      <strong>
        合计 <Money value={plan.total_cny} />
      </strong>
      <StatusBadge
        label={plan.meets_moa ? MOA_MET_LABEL : MOA_NOT_MET_LABEL}
        testId="plan-status"
      />
      {plan.needs_approval ? (
        <span className="qm-tag-approval" data-testid="plan-approval-tag">
          需经理审批
        </span>
      ) : (
        <span className="qm-secondary">不需要经理审批</span>
      )}
    </div>
  );
}

function PlanBody({ plan }: { plan: Plan }) {
  const hasLines = plan.lines.length > 0;
  return (
    <>
      {plan.last_rejection ? (
        <Alert tone="danger" role="status" testId="plan-last-rejection">
          上一张单 {plan.last_rejection.po_no} 被驳回，原因：{plan.last_rejection.reason}
        </Alert>
      ) : null}
      {!plan.moa ? (
        <Alert tone="warning" testId="plan-missing-moa">
          这家供应商未配置当前生效的起订额，暂时不能生成采购单草稿。
        </Alert>
      ) : null}
      {plan.moa && hasLines && !plan.meets_moa ? <MoaNotReachable plan={plan} /> : null}
      <ExcludedList plan={plan} />
      {hasLines ? <PlanLinesTable lines={plan.lines} /> : null}
      {plan.moa && hasLines && plan.meets_moa ? (
        <>
          <PlanSummary plan={plan} />
          <GenerateDraft plan={plan} />
        </>
      ) : null}
      {!hasLines ? (
        <section className="qm-section" data-testid="plan-no-lines">
          {plan.moa ? <p>这家供应商今天没有需要补货的商品。</p> : null}
          <ul className="qm-list">
            {(plan.not_replenished ?? []).map((item) => (
              <li key={item.sku}>
                {item.product_name}：
                {item.reason || labelOf(NOT_REPLENISHED_LABELS, item.reason_code)}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <TopUpCheck key={plan.supplier_id} supplierId={plan.supplier_id} />
    </>
  );
}

interface PlanViewProps {
  supplierId: string;
}

/** S2 供应商凑单方案（FR4.1、FR4.3、FR2.8、FR5.1、FR5.2、FR5.6）。 */
export function PlanView({ supplierId }: PlanViewProps) {
  const loader = useCallback(() => getPlan(supplierId), [supplierId]);
  const { data: plan, error, loading, reload } = useApiData(loader);

  return (
    <>
      <Link href="/replenishment" data-testid="plan-back-link">
        &lt; 返回今日补货
      </Link>
      {loading ? <Skeleton count={2} /> : null}
      {!loading && error && isForbidden(error) ? (
        <ForbiddenState message="你没有权限查看这家供应商" />
      ) : null}
      {!loading && error && !isForbidden(error) ? (
        <ErrorState
          message={errorText(error, "凑单方案没有加载出来，请刷新重试")}
          onRetry={reload}
        />
      ) : null}
      {!loading && !error && plan ? (
        <>
          <div className="qm-page-header">
            <h1>{plan.supplier_name} 凑单方案</h1>
            <p>
              <MoaText moa={plan.moa} nextMoa={plan.next_moa} />
            </p>
            <DataFreshness syncedAt={plan.data_synced_at} stale={plan.data_stale} />
          </div>
          <PlanBody plan={plan} />
        </>
      ) : null}
    </>
  );
}
