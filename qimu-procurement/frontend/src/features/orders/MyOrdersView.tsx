"use client";

import Link from "next/link";
import { Alert } from "@/components/Alert";
import { ButtonLink } from "@/components/Button";
import { Money } from "@/components/Money";
import { PageHeading } from "@/components/PageHeading";
import { Skeleton } from "@/components/Skeleton";
import { EmptyState, ErrorState, ForbiddenState } from "@/components/States";
import { StatusBadge } from "@/components/StatusBadge";
import { Table } from "@/components/Table";
import { listMyOrders } from "@/lib/endpoints";
import { errorText, isForbidden } from "@/lib/errorText";
import { VOID_REASON_LABELS, labelOf } from "@/lib/labels";
import { useApiData } from "@/lib/useApiData";
import type { Order, OrderList } from "@/lib/types";

function OrderNote({ order }: { order: Order }) {
  if (order.status === "REJECTED") {
    return (
      <span className="qm-row">
        <span>原因：{order.rejection_reason ?? "-"}</span>
        <ButtonLink
          href={`/replenishment/${encodeURIComponent(order.supplier_id)}`}
          variant="secondary"
          small
          testId={`my-orders-${order.po_no}-regenerate-link`}
        >
          重新生成
        </ButtonLink>
      </span>
    );
  }
  if (order.status === "VOID" && order.void_reason)
    return <>{labelOf(VOID_REASON_LABELS, order.void_reason)}</>;
  if (order.lines_not_in_wms > 0 && (order.status === "SUBMITTED" || order.status === "APPROVED")) {
    return <>还有 {order.lines_not_in_wms} 行没录入 WMS</>;
  }
  return <>-</>;
}

function Reminders({ list }: { list: OrderList }) {
  if (list.reminders.length === 0) return null;
  return (
    <Alert tone="warning" role="status" testId="my-orders-wms-reminder">
      <span>
        有 {list.reminders.length} 张单已提交或已批准，尚未全部录入 WMS：请在 17:00
        前录入，外部单号填助手单号（
        {list.reminders.map((item) => item.po_no).join("、")}）
      </span>
    </Alert>
  );
}

function OrdersTable({ items }: { items: Order[] }) {
  return (
    <Table
      caption="我的采购单"
      testId="my-orders-table"
      rows={items}
      rowKey={(order) => order.po_no}
      columns={[
        {
          key: "po",
          header: "单号",
          render: (order) => (
            <Link
              href={`/orders/${encodeURIComponent(order.po_no)}`}
              data-testid={`my-orders-${order.po_no}-link`}
            >
              {order.po_no}
            </Link>
          ),
        },
        { key: "supplier", header: "供应商", render: (order) => order.supplier_name },
        {
          key: "amount",
          header: "判定金额",
          numeric: true,
          render: (order) => <Money value={order.decision_amount_cny} />,
        },
        { key: "status", header: "状态", render: (order) => <StatusBadge status={order.status} /> },
        { key: "note", header: "说明", render: (order) => <OrderNote order={order} /> },
      ]}
    />
  );
}

/** S4 我的采购单（FR9）：状态、驳回原因和重新生成、未录入 WMS 提醒。 */
export function MyOrdersView() {
  const { data, error, loading, reload } = useApiData(listMyOrders);

  return (
    <>
      <PageHeading
        section="采购管理"
        title="我的采购单"
        description="跟踪草稿、审批结果与待录入 WMS 的采购单。"
      >
        {data ? <span className="qm-count">共 {data.items.length} 张采购单</span> : null}
      </PageHeading>
      {loading ? <Skeleton count={1} height={240} /> : null}
      {!loading && error && isForbidden(error) ? <ForbiddenState /> : null}
      {!loading && error && !isForbidden(error) ? (
        <ErrorState message={errorText(error, "采购单没有加载出来，请刷新重试")} onRetry={reload} />
      ) : null}
      {!loading && !error && data ? (
        <>
          <Reminders list={data} />
          {data.items.length === 0 ? (
            <EmptyState
              message="你还没有采购单，去今日补货生成第一张"
              action={
                <ButtonLink href="/replenishment" testId="my-orders-empty-replenishment-link">
                  去今日补货
                </ButtonLink>
              }
            />
          ) : (
            <OrdersTable items={data.items} />
          )}
        </>
      ) : null}
    </>
  );
}
