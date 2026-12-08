import { Money } from "@/components/Money";
import { StatusBadge } from "@/components/StatusBadge";
import { Table, type Column } from "@/components/Table";
import { LINE_TYPE_LABELS, VOID_REASON_LABELS, labelOf } from "@/lib/labels";
import type { Order, OrderLine } from "@/lib/types";

/** 采购单三个金额：建议合计、当前合计、判定金额 */
export function OrderAmounts({ order }: { order: Order }) {
  return (
    <dl className="qm-amounts" data-testid="order-amounts">
      <div>
        <dt>建议合计</dt>
        <dd>
          <Money value={order.suggested_total_cny} withUnit testId="order-suggested-total" />
        </dd>
      </div>
      <div>
        <dt>当前合计</dt>
        <dd>
          <Money value={order.current_total_cny} withUnit testId="order-current-total" />
        </dd>
      </div>
      <div className="qm-amount-decision">
        <dt>判定金额</dt>
        <dd>
          <Money value={order.decision_amount_cny} withUnit testId="order-decision-amount" />
        </dd>
      </div>
    </dl>
  );
}

/** 已作废的草稿顶部灰色条 */
export function VoidBar({ order }: { order: Order }) {
  if (order.status !== "VOID") return null;
  const reason = order.void_reason ? labelOf(VOID_REASON_LABELS, order.void_reason) : "";
  return (
    <div className="qm-void-bar" role="status" data-testid="order-void-bar">
      已作废{reason ? `：${reason}` : ""}
    </div>
  );
}

interface OrderHeaderProps {
  order: Order;
  title: string;
  section?: string;
}

export function OrderHeader({ order, title, section = "采购管理" }: OrderHeaderProps) {
  return (
    <header className="qm-page-header">
      <p className="qm-eyebrow">{section}</p>
      <h1>{title}</h1>
      <p className="qm-order-meta">
        <span className="qm-order-number" data-testid="order-po-no">
          {order.po_no}
        </span>
        <span>版本 {order.version}</span>
        <span>{order.supplier_name}</span>
        <StatusBadge status={order.status} testId="order-status" />
      </p>
      <OrderAmounts order={order} />
    </header>
  );
}

/** 只读明细表（已提交、审批中、已作废等） */
export function OrderLinesReadOnly({ order }: { order: Order }) {
  const showWms = ["SUBMITTED", "APPROVED", "IN_WMS"].includes(order.status);
  const columns: Column<OrderLine>[] = [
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
    { key: "qty", header: "本次数量", numeric: true, render: (line: OrderLine) => line.qty },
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
  ];
  if (showWms) {
    columns.push({
      key: "wms",
      header: "WMS",
      numeric: false,
      render: (line: OrderLine) => (line.in_wms ? "已录入" : "未录入"),
    });
  }
  return (
    <Table
      caption="采购单明细"
      testId="order-lines-table"
      rows={order.lines}
      rowKey={(line) => line.sku}
      columns={columns}
    />
  );
}
