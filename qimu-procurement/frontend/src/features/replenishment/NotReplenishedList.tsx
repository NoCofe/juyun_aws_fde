import { labelOf, NOT_REPLENISHED_LABELS } from "@/lib/labels";
import type { NotReplenished } from "@/lib/types";

interface NotReplenishedListProps {
  items: NotReplenished[];
  /** supplier_id 到供应商名，用来写「商品（供应商）」 */
  supplierNames: Record<string, string>;
}

/** 今天不补货的商品及原因（FR3.4）；原因优先用后端的中文 reason。 */
export function NotReplenishedList({ items, supplierNames }: NotReplenishedListProps) {
  if (items.length === 0) return null;
  return (
    <section className="qm-section" aria-labelledby="not-replenished-title">
      <h2 id="not-replenished-title">今天不补货的商品</h2>
      <ul className="qm-list" data-testid="not-replenished-list">
        {items.map((item) => {
          const supplierName = supplierNames[item.supplier_id];
          const reason = item.reason || labelOf(NOT_REPLENISHED_LABELS, item.reason_code);
          return (
            <li key={`${item.supplier_id}-${item.sku}`} data-testid="not-replenished-item">
              {item.product_name}
              {supplierName ? `（${supplierName}）` : ""}：{reason}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
