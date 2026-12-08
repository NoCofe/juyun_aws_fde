"use client";

import Link from "next/link";
import { useCallback, useState } from "react";
import { Alert } from "@/components/Alert";
import { Button } from "@/components/Button";
import { Dialog } from "@/components/Dialog";
import { Skeleton } from "@/components/Skeleton";
import { EmptyState, ErrorState, ForbiddenState } from "@/components/States";
import { approveOrder, getOrder, rejectOrder } from "@/lib/endpoints";
import { errorText, isForbidden, isNotFound } from "@/lib/errorText";
import { useApiData } from "@/lib/useApiData";
import type { Order } from "@/lib/types";
import { OrderHeader, OrderLinesReadOnly } from "@/features/orders/OrderParts";

interface RejectDialogProps {
  open: boolean;
  busy: boolean;
  error: string | null;
  onClose: () => void;
  onSubmit: (reason: string) => void;
}

function RejectDialog({ open, busy, error, onClose, onSubmit }: RejectDialogProps) {
  const [reason, setReason] = useState("");
  const [missing, setMissing] = useState(false);

  function handleSubmit() {
    if (!reason.trim()) {
      setMissing(true);
      return;
    }
    setMissing(false);
    onSubmit(reason.trim());
  }

  return (
    <Dialog
      open={open}
      title="驳回采购单"
      onClose={onClose}
      testId="reject-dialog"
      initialFocusSelector="#reject-reason"
      actions={
        <>
          <Button variant="secondary" onClick={onClose} testId="reject-dialog-cancel-button">
            取消
          </Button>
          <Button
            variant="danger"
            onClick={handleSubmit}
            busy={busy}
            busyText="正在驳回"
            testId="reject-dialog-submit-button"
          >
            确认驳回
          </Button>
        </>
      }
    >
      <div className="qm-field">
        <label htmlFor="reject-reason">驳回原因（必填）</label>
        <textarea
          id="reject-reason"
          className="qm-input"
          rows={3}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          aria-invalid={missing ? true : undefined}
          aria-required="true"
          data-testid="reject-dialog-reason-input"
        />
        {missing ? (
          <p className="qm-field-error" role="alert" data-testid="reject-dialog-reason-error">
            请写驳回原因
          </p>
        ) : null}
      </div>
      {error ? (
        <Alert tone="danger" testId="reject-dialog-error">
          {error}
        </Alert>
      ) : null}
    </Dialog>
  );
}

function DecisionActions({
  order,
  onDecided,
}: {
  order: Order;
  onDecided: (order: Order) => void;
}) {
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [rejectOpen, setRejectOpen] = useState(false);

  async function run(kind: "approve" | "reject", action: () => Promise<Order>) {
    setBusy(kind);
    setError(null);
    try {
      onDecided(await action());
      setRejectOpen(false);
    } catch (cause) {
      setError(errorText(cause, "操作没有完成，请稍后重试"));
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      <div className="qm-row qm-draft-actions">
        <Button
          onClick={() => run("approve", () => approveOrder(order.po_no))}
          busy={busy === "approve"}
          busyText="正在批准"
          disabled={busy !== null}
          testId="approval-approve-button"
        >
          批准
        </Button>
        <Button
          variant="danger"
          onClick={() => setRejectOpen(true)}
          disabled={busy !== null}
          testId="approval-reject-button"
        >
          驳回
        </Button>
      </div>
      {error && !rejectOpen ? (
        <Alert tone="danger" testId="approval-error">
          {error}
        </Alert>
      ) : null}
      <RejectDialog
        open={rejectOpen}
        busy={busy === "reject"}
        error={rejectOpen ? error : null}
        onClose={() => setRejectOpen(false)}
        onSubmit={(reason) => run("reject", () => rejectOrder(order.po_no, reason))}
      />
    </>
  );
}

function decisionFeedback(order: Order) {
  switch (order.status) {
    case "APPROVED":
      return { tone: "success", message: "已批准" } as const;
    case "IN_WMS":
      return { tone: "success", message: "已批准，采购单已全部录入 WMS" } as const;
    case "REJECTED":
      return { tone: "danger", message: `已驳回，原因：${order.rejection_reason ?? "-"}` } as const;
    default:
      return { tone: "info", message: "这张单现在不需要审批" } as const;
  }
}

/** S5 审批详情（FR8）：明细只读；批准，或写原因后驳回。 */
export function ApprovalDetailView({ poNo }: { poNo: string }) {
  const loader = useCallback(() => getOrder(poNo), [poNo]);
  const { data: order, error, loading, reload, setData } = useApiData(loader);

  if (loading) return <Skeleton count={2} />;
  if (error && isForbidden(error)) return <ForbiddenState message="你没有权限查看这张采购单" />;
  if (error && isNotFound(error)) return <EmptyState message="没有找到这张采购单" />;
  if (error)
    return (
      <ErrorState message={errorText(error, "采购单没有加载出来，请刷新重试")} onRetry={reload} />
    );
  if (!order) return null;

  const feedback = decisionFeedback(order);
  return (
    <>
      <Link href="/approvals" className="qm-back-link" data-testid="approval-back-link">
        &lt; 返回待审批
      </Link>
      <OrderHeader order={order} title="采购单审批" section="审批中心" />
      <p className="qm-secondary">采购员：{order.buyer_name ?? order.buyer_id}</p>
      <OrderLinesReadOnly order={order} />
      {order.status === "PENDING_APPROVAL" ? (
        <DecisionActions order={order} onDecided={setData} />
      ) : (
        <Alert tone={feedback.tone} testId="approval-result">
          {feedback.message}
        </Alert>
      )}
    </>
  );
}
