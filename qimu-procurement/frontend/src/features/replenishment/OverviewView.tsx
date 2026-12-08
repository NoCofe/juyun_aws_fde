"use client";

import { useState } from "react";
import { ButtonLink } from "@/components/Button";
import { Icon } from "@/components/Icon";
import { Money } from "@/components/Money";
import { Skeleton } from "@/components/Skeleton";
import { EmptyState, ErrorState, ForbiddenState } from "@/components/States";
import { Table } from "@/components/Table";
import { getOverview } from "@/lib/endpoints";
import { isForbidden } from "@/lib/errorText";
import { formatDate } from "@/lib/format";
import { useApiData } from "@/lib/useApiData";
import type { MoaApplied, Overview, SupplierSummary } from "@/lib/types";
import { DataFreshness } from "./DataFreshness";
import { NotReplenishedList } from "./NotReplenishedList";
import { SupplierCard } from "./SupplierCard";

function supplierNames(overview: Overview): Record<string, string> {
  const names: Record<string, string> = {};
  for (const item of overview.moas_applied ?? []) names[item.supplier_id] = item.supplier_name;
  for (const item of overview.suppliers) names[item.supplier_id] = item.supplier_name;
  return names;
}

/** 我负责的每家供应商当前起订额（含今天不补货的，AC-17、AC-22） */
function MoasAppliedTable({ items }: { items: MoaApplied[] }) {
  if (items.length === 0) return null;
  return (
    <section className="qm-rp-panel qm-rp-moa" aria-labelledby="moas-applied-title">
      <h2 id="moas-applied-title">供应商起订额</h2>
      <Table
        caption="我负责的供应商起订额"
        testId="moas-applied-table"
        rows={items}
        rowKey={(row) => row.supplier_id}
        columns={[
          { key: "name", header: "供应商", render: (row) => row.supplier_name },
          {
            key: "moa",
            header: "起订额",
            numeric: true,
            render: (row) => (row.moa ? <Money value={row.moa.moa_cny} /> : "未配置"),
          },
          { key: "from", header: "生效日期", render: (row) => formatDate(row.moa?.effective_from) },
          {
            key: "next",
            header: "下一条（未生效）",
            render: (row) =>
              row.next_moa ? (
                <>
                  <Money value={row.next_moa.moa_cny} />（{formatDate(row.next_moa.effective_from)}{" "}
                  起）
                </>
              ) : (
                "-"
              ),
          },
        ]}
      />
    </section>
  );
}

const FILTERS = [
  { id: "all", label: "待处理供应商", icon: "box", includes: () => true },
  {
    id: "ready",
    label: "已达起订额",
    icon: "check",
    includes: (item: SupplierSummary) => item.meets_moa,
  },
  {
    id: "gap",
    label: "未达起订额",
    icon: "warning",
    includes: (item: SupplierSummary) => !item.meets_moa,
  },
  {
    id: "approval",
    label: "预计需经理审批",
    icon: "clock",
    includes: (item: SupplierSummary) => item.needs_approval,
  },
] as const;

function OverviewBody({ overview }: { overview: Overview }) {
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["id"]>("all");
  const active = FILTERS.find((item) => item.id === filter) ?? FILTERS[0];
  const visibleSuppliers = overview.suppliers.filter(active.includes);
  const moaItems = overview.moas_applied ?? [];
  const hasReferences = overview.not_replenished.length > 0 || moaItems.length > 0;

  return (
    <>
      <div className="qm-rp-metrics" role="group" aria-label="按处理状态筛选供应商">
        {FILTERS.map((item) => (
          <button
            type="button"
            className="qm-rp-metric"
            key={item.id}
            data-kind={item.id}
            aria-pressed={item.id === filter}
            aria-controls="replenishment-supplier-results"
            onClick={() => setFilter(item.id)}
          >
            <span className="qm-rp-metric-label">
              <span className="qm-rp-metric-icon">
                <Icon name={item.icon} />
              </span>
              {item.label}
            </span>
            <span className="qm-rp-metric-value">
              {overview.suppliers.filter(item.includes).length} <span>家</span>
            </span>
          </button>
        ))}
      </div>
      <section className="qm-rp-group" aria-labelledby="replenishment-suppliers-title">
        <div className="qm-rp-section-heading">
          <h2 id="replenishment-suppliers-title">供应商补货建议</h2>
          <p aria-live="polite">
            {filter === "all" ? "全部" : active.label} · {visibleSuppliers.length} 家供应商
          </p>
        </div>
        <div id="replenishment-supplier-results">
          {overview.suppliers.length === 0 ? (
            <EmptyState
              message="今天没有需要补货的供应商"
              action={
                <ButtonLink href="/orders" variant="secondary" testId="overview-empty-orders-link">
                  查看我的采购单
                </ButtonLink>
              }
            />
          ) : visibleSuppliers.length === 0 ? (
            <EmptyState message="没有符合当前筛选条件的供应商" />
          ) : (
            <div className="qm-rp-supplier-grid" data-testid="supplier-card-grid">
              {visibleSuppliers.map((supplier) => (
                <SupplierCard key={supplier.supplier_id} supplier={supplier} />
              ))}
            </div>
          )}
        </div>
      </section>
      {hasReferences ? (
        <div className="qm-rp-references">
          <NotReplenishedList
            items={overview.not_replenished}
            supplierNames={supplierNames(overview)}
          />
          <MoasAppliedTable items={moaItems} />
        </div>
      ) : null}
    </>
  );
}

/** S1 今日补货（FR3.1–FR3.4）：只显示后端返回的、当前采购员负责的供应商。 */
export function OverviewView() {
  const { data, error, loading, reload } = useApiData(getOverview);

  return (
    <div className="qm-rp">
      <header className="qm-rp-header">
        <div className="qm-rp-intro">
          <p className="qm-rp-eyebrow">采购工作台</p>
          <h1>今日补货</h1>
          <p>查看负责供应商的补货需求，按起订额和审批要求处理。</p>
        </div>
        {data ? (
          <DataFreshness
            date={data.check_date}
            syncedAt={data.data_synced_at}
            stale={data.data_stale}
          />
        ) : null}
      </header>
      {loading ? <Skeleton count={3} grid /> : null}
      {!loading && error && isForbidden(error) ? <ForbiddenState /> : null}
      {!loading && error && !isForbidden(error) ? (
        <ErrorState message="补货结果没有加载出来，请刷新重试" onRetry={reload} />
      ) : null}
      {!loading && !error && data ? <OverviewBody overview={data} /> : null}
    </div>
  );
}
