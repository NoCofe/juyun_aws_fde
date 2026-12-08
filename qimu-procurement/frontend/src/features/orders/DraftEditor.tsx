"use client";

import Link from "next/link";
import { useState } from "react";
import { Alert } from "@/components/Alert";
import { Button } from "@/components/Button";
import { Money } from "@/components/Money";
import { Table } from "@/components/Table";
import { isApiError } from "@/lib/api";
import { updateOrderLines } from "@/lib/endpoints";
import { errorText } from "@/lib/errorText";
import { formatMoney } from "@/lib/format";
import { LINE_TYPE_LABELS, labelOf } from "@/lib/labels";
import type { Order, OrderLine, UpdateLinesRequest } from "@/lib/types";
import { ConfirmDialog } from "./ConfirmDialog";
import { OrderHeader } from "./OrderParts";
import { QtyInput } from "./QtyInput";

interface DraftEditorProps {
  order: Order;
  onChange: (order: Order) => void;
}

function buildRequest(
  order: Order,
  qtys: Record<string, number>,
  removed: Set<string>,
): UpdateLinesRequest {
  const lines = order.lines
    .filter(
      (line) =>
        !removed.has(line.sku) && qtys[line.sku] !== undefined && qtys[line.sku] !== line.qty,
    )
    .map((line) => ({ sku: line.sku, qty: qtys[line.sku] }));
  return { version: order.version, lines, remove: Array.from(removed) };
}

/** S3 采购单草稿（FR6、FR7）：减少数量、删除凑单行、保存、本人确认。金额和是否允许以后端为准。 */
export function DraftEditor({ order, onChange }: DraftEditorProps) {
  const [qtys, setQtys] = useState<Record<string, number>>({});
  const [removed, setRemoved] = useState<Set<string>>(new Set());
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ tone: "success" | "danger"; text: string } | null>(null);
  const [invalid, setInvalid] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);

  const request = buildRequest(order, qtys, removed);
  const dirty = (request.lines?.length ?? 0) > 0 || (request.remove?.length ?? 0) > 0;

  function resetEdits() {
    setQtys({});
    setRemoved(new Set());
  }

  async function handleSave() {
    setSaving(true);
    setMessage(null);
    try {
      const updated = await updateOrderLines(order.po_no, request);
      resetEdits();
      onChange(updated);
      setMessage({ tone: "success", text: `已保存，当前版本 ${updated.version}` });
    } catch (cause) {
      setInvalid(isApiError(cause) && cause.code === "DRAFT_INVALID");
      setMessage({ tone: "danger", text: errorText(cause, "修改没有保存，请稍后重试") });
    } finally {
      setSaving(false);
    }
  }

  function toggleRemove(sku: string) {
    setRemoved((current) => {
      const next = new Set(current);
      if (next.has(sku)) next.delete(sku);
      else next.add(sku);
      return next;
    });
  }

  const columns = [
    { key: "name", header: "商品", render: (line: OrderLine) => line.product_name },
    {
      key: "type",
      header: "类型",
      render: (line: OrderLine) => labelOf(LINE_TYPE_LABELS, line.line_type),
    },
    {
      key: "suggested",
      header: "建议数量",
      numeric: true,
      render: (line: OrderLine) => line.suggested_qty,
    },
    {
      key: "qty",
      header: "本次数量",
      render: (line: OrderLine) => (
        <QtyInput
          productName={line.product_name}
          value={qtys[line.sku] ?? line.qty}
          max={line.qty}
          stockRoom={line.room_qty}
          onChange={(qty) => setQtys((current) => ({ ...current, [line.sku]: qty }))}
          disabled={removed.has(line.sku) || saving || invalid}
          testId={`draft-line-${line.sku}-qty-input`}
        />
      ),
    },
    {
      key: "unit",
      header: "单价",
      numeric: true,
      render: (line: OrderLine) => <Money value={line.unit_cost_cny} />,
    },
    {
      key: "amount",
      header: "金额",
      numeric: true,
      render: (line: OrderLine) => <Money value={line.amount_cny} />,
    },
    {
      key: "remove",
      header: "操作",
      render: (line: OrderLine) =>
        line.removable ? (
          <Button
            variant="link"
            onClick={() => toggleRemove(line.sku)}
            disabled={saving || invalid}
            testId={`draft-line-${line.sku}-remove-button`}
          >
            {removed.has(line.sku) ? "撤销删除" : "删除此行"}
          </Button>
        ) : null,
    },
  ];

  return (
    <>
      <OrderHeader order={order} title="采购单草稿" />
      <Table
        caption="采购单草稿明细"
        testId="draft-lines-table"
        rows={order.lines}
        rowKey={(line) => line.sku}
        rowClassName={(line) => (removed.has(line.sku) ? "qm-row-muted" : undefined)}
        columns={columns}
      />
      <p className="qm-secondary" data-testid="draft-max-reducible">
        最多还能减少 {formatMoney(order.max_reducible_cny ?? "0.00")} 元（低于起订额{" "}
        {formatMoney(order.moa.moa_cny)} 时不能保存）。金额在保存后更新。
      </p>
      {message ? (
        <Alert tone={message.tone} testId="draft-message">
          <span>{message.text}</span>
          {invalid ? (
            <Link
              href={`/replenishment/${encodeURIComponent(order.supplier_id)}`}
              data-testid="draft-regenerate-link"
            >
              去重新生成
            </Link>
          ) : null}
        </Alert>
      ) : null}
      <div className="qm-row qm-draft-actions">
        <Button
          variant="secondary"
          onClick={handleSave}
          busy={saving}
          busyText="正在保存"
          disabled={!dirty || invalid}
          testId="draft-save-button"
        >
          保存修改
        </Button>
        <Button
          onClick={() => setConfirmOpen(true)}
          disabled={dirty || saving || invalid}
          testId="draft-confirm-button"
        >
          本人确认提交
        </Button>
        {dirty ? <span className="qm-note">有未保存的修改，请先保存再确认</span> : null}
      </div>
      <ConfirmDialog
        order={order}
        open={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        onConfirmed={onChange}
      />
    </>
  );
}
