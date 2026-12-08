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
        {
          key: "name",
          header: "商品",
          render: (line) => (
            <span className="qm-rp-product">
              <strong>{line.product_name}</strong>
              <small>{line.sku}</small>
            </span>
          ),
        },
        {
          key: "type",
          header: "类型",
          render: (line) => (
            <span className="qm-rp-line-type" data-type={line.line_type}>
              {labelOf(LINE_TYPE_LABELS, line.line_type)}
            </span>
          ),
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
        {
          key: "reason",
          header: "计算依据",
          render: (line) => <span className="qm-rp-line-reason">{line.reason}</span>,
        },
      ]}
    />
  );
}

/** 凑不够起订额：显示差额和三个选项，没有生成草稿按钮（FR4.3） */
function MoaNotReachable({ plan }: { plan: Plan }) {
  return (
    <div className="qm-rp-plan-next" data-testid="plan-not-reachable">
      <Alert tone="warning" testId="plan-gap-alert">
        候选商品全部加满后合计 {formatMoney(plan.total_cny)} 元，仍差 {formatMoney(plan.gap_cny)}{" "}
        元，不能生成草稿。
      </Alert>
      <h3>可选处理方式</h3>
      <ol className="qm-rp-options" data-testid="plan-options">
        {plan.options.map((option) => (
          <li key={option}>{labelOf(MOA_OPTION_LABELS, option)}</li>
        ))}
      </ol>
    </div>
  );
}

function ExcludedList({ plan }: { plan: Plan }) {
  if (plan.excluded.length === 0) return null;
  return (
    <section className="qm-rp-panel" aria-labelledby="plan-excluded-title">
      <h2 id="plan-excluded-title">未计入方案</h2>
      <ul className="qm-rp-reference-list" data-testid="plan-excluded">
        {plan.excluded.map((item) => (
          <li key={item.sku}>
            <div>
              <strong>{item.product_name}</strong>
              <span>{item.sku}</span>
            </div>
            <p>{item.reason_code === "DISCONTINUED" ? "已停产，不能用来凑单" : item.reason_code}</p>
          </li>
        ))}
      </ul>
    </section>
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
    <section className="qm-rp-panel qm-rp-check" aria-labelledby="plan-top-up-title">
      <div className="qm-rp-section-heading">
        <h2 id="plan-top-up-title">检查商品能否凑单</h2>
        <p>仅检查资格，不会修改当前方案。</p>
      </div>
      <form className="qm-rp-check-form" onSubmit={handleCheck}>
        <div className="qm-field">
          <label htmlFor="plan-top-up-sku">商品编号</label>
          <input
            id="plan-top-up-sku"
            className="qm-input"
            placeholder="例如 P0102"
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
    <div className="qm-rp-plan-next">
      <Button
        onClick={handleGenerate}
        busy={busy}
        busyText="正在生成"
        testId="plan-generate-draft-button"
      >
        生成采购单草稿
      </Button>
      <p className="qm-note">生成后仍需你本人确认才会提交；该供应商之前的草稿将作废。</p>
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
    <section
      className="qm-rp-panel qm-rp-plan-total"
      data-testid="plan-summary"
      aria-labelledby="plan-summary-title"
    >
      <h2 id="plan-summary-title">采购摘要</h2>
      <div className="qm-rp-plan-price">
        <p className="qm-rp-amount-label">{plan.meets_moa ? "建议采购金额" : "可凑单合计"}</p>
        <p>
          <Money value={plan.total_cny} /> <span>元</span>
        </p>
      </div>
      <div className="qm-rp-supplier-status">
        <StatusBadge
          label={plan.meets_moa ? MOA_MET_LABEL : MOA_NOT_MET_LABEL}
          testId="plan-status"
        />
        {plan.meets_moa && plan.needs_approval ? (
          <span className="qm-tag-approval" data-testid="plan-approval-tag">
            需经理审批
          </span>
        ) : null}
      </div>
      {plan.meets_moa ? (
        <>
          <p className="qm-rp-approval-note">
            {plan.needs_approval
              ? "本人确认后转经理审批。"
              : "本人确认后直接提交，不需要经理审批。"}
          </p>
          <GenerateDraft plan={plan} />
        </>
      ) : (
        <MoaNotReachable plan={plan} />
      )}
    </section>
  );
}

function PlanBody({ plan }: { plan: Plan }) {
  const hasLines = plan.lines.length > 0;
  const showSummary = !!plan.moa && hasLines;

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
      {hasLines ? (
        <div className="qm-rp-plan-layout" data-with-summary={showSummary}>
          <section className="qm-rp-panel qm-rp-plan-lines" aria-labelledby="plan-lines-title">
            <div className="qm-rp-section-heading">
              <h2 id="plan-lines-title">方案明细</h2>
              <p>{plan.lines.length} 项商品 · 金额单位：元</p>
            </div>
            <PlanLinesTable lines={plan.lines} />
          </section>
          {showSummary ? <PlanSummary plan={plan} /> : null}
        </div>
      ) : null}
      {!hasLines ? (
        <section
          className="qm-rp-panel"
          data-testid="plan-no-lines"
          aria-labelledby="plan-no-lines-title"
        >
          <h2 id="plan-no-lines-title">暂无方案明细</h2>
          {plan.moa ? <p>这家供应商今天没有需要补货的商品。</p> : null}
          {plan.not_replenished?.length ? (
            <ul className="qm-rp-reference-list">
              {plan.not_replenished.map((item) => (
                <li key={item.sku}>
                  <strong>{item.product_name}</strong>
                  <p>{item.reason || labelOf(NOT_REPLENISHED_LABELS, item.reason_code)}</p>
                </li>
              ))}
            </ul>
          ) : null}
        </section>
      ) : null}
      <div className="qm-rp-references">
        <TopUpCheck key={plan.supplier_id} supplierId={plan.supplier_id} />
        <ExcludedList plan={plan} />
      </div>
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
    <div className="qm-rp">
      <nav aria-label="面包屑" className="qm-rp-back">
        <Link href="/replenishment" data-testid="plan-back-link">
          <span aria-hidden="true">← </span>返回今日补货
        </Link>
      </nav>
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
          <header className="qm-rp-header qm-rp-header-plan">
            <div className="qm-rp-intro">
              <p className="qm-rp-eyebrow">供应商 {plan.supplier_id} · 凑单方案</p>
              <h1>{plan.supplier_name} 凑单方案</h1>
              <p className="qm-rp-moa-text">
                <MoaText moa={plan.moa} nextMoa={plan.next_moa} />
              </p>
            </div>
            <DataFreshness
              date={plan.check_date}
              syncedAt={plan.data_synced_at}
              stale={plan.data_stale}
            />
          </header>
          <PlanBody plan={plan} />
        </>
      ) : null}
    </div>
  );
}
