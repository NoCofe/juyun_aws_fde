"use client";

import { ButtonLink } from "@/components/Button";
import { Money } from "@/components/Money";
import { Skeleton } from "@/components/Skeleton";
import { EmptyState, ErrorState, ForbiddenState } from "@/components/States";
import { Table } from "@/components/Table";
import { getOverview } from "@/lib/endpoints";
import { isForbidden } from "@/lib/errorText";
import { formatDate } from "@/lib/format";
import { useApiData } from "@/lib/useApiData";
import type { MoaApplied, Overview } from "@/lib/types";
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
    <section className="qm-section" aria-labelledby="moas-applied-title">
      <h2 id="moas-applied-title">我负责的供应商起订额</h2>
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

function OverviewBody({ overview }: { overview: Overview }) {
  return (
    <>
      {overview.suppliers.length === 0 ? (
        <EmptyState
          message="今天没有需要补货的供应商"
          action={
            <ButtonLink href="/orders" variant="secondary" testId="overview-empty-orders-link">
              查看我的采购单
            </ButtonLink>
          }
        />
      ) : (
        <div className="qm-card-grid" data-testid="supplier-card-grid">
          {overview.suppliers.map((supplier) => (
            <SupplierCard key={supplier.supplier_id} supplier={supplier} />
          ))}
        </div>
      )}
      <NotReplenishedList
        items={overview.not_replenished}
        supplierNames={supplierNames(overview)}
      />
      <MoasAppliedTable items={overview.moas_applied ?? []} />
    </>
  );
}

/** S1 今日补货（FR3.1–FR3.4）：只显示后端返回的、当前采购员负责的供应商。 */
export function OverviewView() {
  const { data, error, loading, reload } = useApiData(getOverview);

  return (
    <>
      <div className="qm-page-header">
        <h1>今日补货</h1>
        {data ? <DataFreshness syncedAt={data.data_synced_at} stale={data.data_stale} /> : null}
      </div>
      {loading ? <Skeleton count={3} grid /> : null}
      {!loading && error && isForbidden(error) ? <ForbiddenState /> : null}
      {!loading && error && !isForbidden(error) ? (
        <ErrorState message="补货结果没有加载出来，请刷新重试" onRetry={reload} />
      ) : null}
      {!loading && !error && data ? <OverviewBody overview={data} /> : null}
    </>
  );
}
