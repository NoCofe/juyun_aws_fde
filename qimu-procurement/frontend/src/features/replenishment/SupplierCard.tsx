import { ButtonLink } from "@/components/Button";
import { Card } from "@/components/Card";
import { Money } from "@/components/Money";
import { StatusBadge } from "@/components/StatusBadge";
import { formatMoney } from "@/lib/format";
import { MOA_MET_LABEL, MOA_NOT_MET_LABEL } from "@/lib/labels";
import type { NextAction, SupplierSummary } from "@/lib/types";
import { MoaText } from "./MoaText";

const ACTION_TEXT: Record<NextAction, string> = {
  VIEW_PLAN: "查看凑单方案",
  VIEW_OPTIONS: "查看处理选项",
  VIEW_DRAFT: "查看草稿",
};

function actionHref(supplier: SupplierSummary): string {
  if (supplier.next_action === "VIEW_DRAFT" && supplier.draft) {
    return `/orders/${encodeURIComponent(supplier.draft.po_no)}`;
  }
  return `/replenishment/${encodeURIComponent(supplier.supplier_id)}`;
}

interface SupplierCardProps {
  supplier: SupplierSummary;
}

/** S1 供应商卡片（FR3.2、FR3.3）：合计、起订额和下一条、状态、需经理审批标签、下一步按钮。 */
export function SupplierCard({ supplier }: SupplierCardProps) {
  const headingId = `supplier-${supplier.supplier_id}-name`;
  const status = supplier.meets_moa ? MOA_MET_LABEL : MOA_NOT_MET_LABEL;
  return (
    <Card testId={`supplier-card-${supplier.supplier_id}`} labelledBy={headingId}>
      <h2 id={headingId}>{supplier.supplier_name}</h2>
      <p>
        采购单合计 <Money value={supplier.total_cny} testId="supplier-card-total" />
      </p>
      <p className="qm-secondary">
        <MoaText moa={supplier.moa} nextMoa={supplier.next_moa} />
      </p>
      <div className="qm-row">
        <StatusBadge
          label={status}
          suffix={supplier.meets_moa ? undefined : `差 ${formatMoney(supplier.gap_cny)}`}
          testId="supplier-card-status"
        />
        {supplier.needs_approval ? (
          <span className="qm-tag-approval" data-testid="supplier-card-approval-tag">
            需经理审批
          </span>
        ) : null}
      </div>
      {supplier.draft ? (
        <p className="qm-note" data-testid="supplier-card-draft">
          已有草稿 {supplier.draft.po_no}，版本 {supplier.draft.version}
        </p>
      ) : null}
      <div>
        <ButtonLink href={actionHref(supplier)} testId="supplier-card-action-button">
          {ACTION_TEXT[supplier.next_action] ?? "查看方案"}
        </ButtonLink>
      </div>
    </Card>
  );
}
