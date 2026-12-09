"use client";

import Link from "next/link";
import { useCallback } from "react";
import { Alert } from "@/components/Alert";
import { Skeleton } from "@/components/Skeleton";
import { EmptyState, ErrorState, ForbiddenState } from "@/components/States";
import { getOrder } from "@/lib/endpoints";
import { errorText, isForbidden, isNotFound } from "@/lib/errorText";
import { useApiData } from "@/lib/useApiData";
import type { Order, User } from "@/lib/types";
import { DraftEditor } from "./DraftEditor";
import { OrderHeader, OrderLinesReadOnly, VoidBar } from "./OrderParts";

function ReadOnlyOrder({ order }: { order: Order }) {
  return (
    <>
      <VoidBar order={order} />
      <OrderHeader order={order} title={order.status === "VOID" ? "采购单草稿" : "采购单详情"} />
      {order.status === "REJECTED" && order.rejection_reason ? (
        <Alert tone="danger" role="status" testId="order-rejection-reason">
          <span>驳回原因：{order.rejection_reason}</span>
          <Link
            href={`/replenishment/${encodeURIComponent(order.supplier_id)}`}
            data-testid="order-regenerate-link"
          >
            重新生成
          </Link>
        </Alert>
      ) : null}
      {order.lines_not_in_wms > 0 &&
      (order.status === "SUBMITTED" || order.status === "APPROVED") ? (
        <p className="qm-secondary" data-testid="order-lines-not-in-wms">
          还有 {order.lines_not_in_wms} 行没录入 WMS
        </p>
      ) : null}
      <OrderLinesReadOnly order={order} />
    </>
  );
}

interface OrderDetailViewProps {
  poNo: string;
  user: User;
}

/** S3 草稿和 S4 采购单详情：草稿可编辑，其他状态只读。 */
export function OrderDetailView({ poNo, user }: OrderDetailViewProps) {
  const loader = useCallback(() => getOrder(poNo), [poNo]);
  const { data: order, error, loading, reload, setData } = useApiData(loader);

  if (loading) return <Skeleton count={2} />;
  if (error && isForbidden(error)) return <ForbiddenState message="你没有权限查看这张采购单" />;
  if (error && isNotFound(error)) {
    return <EmptyState message="没有找到这张采购单" />;
  }
  if (error)
    return (
      <ErrorState message={errorText(error, "采购单没有加载出来，请刷新重试")} onRetry={reload} />
    );
  if (!order) return null;

  return (
    <>
      <div className="qm-order-nav">
        <Link href="/orders" className="qm-back-link" data-testid="order-back-link">
          &lt; 返回我的采购单
        </Link>
        <Link
          href={`/agent-runs/by-po/${encodeURIComponent(order.po_no)}`}
          className="qm-back-link"
          data-testid="order-agent-run-link"
        >
          查看生成对话
        </Link>
      </div>
      {order.status === "DRAFT" && user.role === "buyer" ? (
        <DraftEditor order={order} onChange={setData} />
      ) : (
        <ReadOnlyOrder order={order} />
      )}
    </>
  );
}
