"use client";

import Link from "next/link";
import { useState } from "react";
import { Alert } from "@/components/Alert";
import { Button } from "@/components/Button";
import { Dialog } from "@/components/Dialog";
import { Money } from "@/components/Money";
import { isApiError } from "@/lib/api";
import { confirmOrder } from "@/lib/endpoints";
import { errorText } from "@/lib/errorText";
import type { Order } from "@/lib/types";

interface ConfirmDialogProps {
  order: Order;
  open: boolean;
  onClose: () => void;
  onConfirmed: (order: Order) => void;
}

function ResultText({ order }: { order: Order }) {
  return (
    <p role="status" data-testid="confirm-dialog-result">
      {order.status === "PENDING_APPROVAL"
        ? "已转采购部经理审批。你可以在我的采购单查看进度。"
        : null}
      {order.status === "SUBMITTED" ? (
        <>已提交。请在 17:00 前把采购单录入 WMS，外部单号填 {order.po_no}。</>
      ) : null}
      {order.status !== "PENDING_APPROVAL" && order.status !== "SUBMITTED"
        ? "这张采购单的状态已更新，请查看采购单详情。"
        : null}
    </p>
  );
}

/** 本人确认对话框（FR7）：显示判定金额；确认后显示后端给出的结果（直接提交或转经理审批）。 */
export function ConfirmDialog({ order, open, onClose, onConfirmed }: ConfirmDialogProps) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [invalid, setInvalid] = useState(false);
  const [result, setResult] = useState<Order | null>(null);

  async function handleConfirm() {
    setBusy(true);
    setError(null);
    try {
      const confirmed = await confirmOrder(order.po_no, order.version);
      setResult(confirmed);
    } catch (cause) {
      setInvalid(isApiError(cause) && cause.code === "DRAFT_INVALID");
      setError(errorText(cause, "确认没有完成，请稍后重试"));
    } finally {
      setBusy(false);
    }
  }

  function handleClose() {
    if (busy) return;
    if (result) onConfirmed(result);
    setResult(null);
    setError(null);
    setInvalid(false);
    onClose();
  }

  const actions = result ? (
    <Button onClick={handleClose} testId="confirm-dialog-done-button">
      完成
    </Button>
  ) : (
    <>
      <Button
        variant="secondary"
        onClick={handleClose}
        disabled={busy}
        testId="confirm-dialog-cancel-button"
      >
        取消
      </Button>
      <Button
        onClick={handleConfirm}
        busy={busy}
        busyText="正在提交"
        disabled={invalid}
        testId="confirm-dialog-submit-button"
      >
        确认提交
      </Button>
    </>
  );

  return (
    <Dialog
      open={open}
      title="本人确认提交"
      onClose={handleClose}
      actions={actions}
      testId="confirm-dialog"
      initialFocusSelector={result ? '[data-testid="confirm-dialog-done-button"]' : undefined}
    >
      <p>
        {order.supplier_name} {order.po_no}，判定金额{" "}
        <strong>
          <Money
            value={order.decision_amount_cny}
            withUnit
            testId="confirm-dialog-decision-amount"
          />
        </strong>
      </p>
      {result ? (
        <ResultText order={result} />
      ) : (
        <p className="qm-secondary">
          判定金额超过 50,000 元时转采购部经理审批，否则确认后直接提交。
        </p>
      )}
      {error ? (
        <Alert tone="danger" testId="confirm-dialog-error">
          <span>{error}</span>
          {invalid ? (
            <Link
              href={`/replenishment/${encodeURIComponent(order.supplier_id)}`}
              data-testid="confirm-dialog-regenerate-link"
            >
              去重新生成
            </Link>
          ) : null}
        </Alert>
      ) : null}
    </Dialog>
  );
}
