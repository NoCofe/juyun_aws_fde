"use client";

import { ButtonLink } from "@/components/Button";
import { Money } from "@/components/Money";
import { PageHeading } from "@/components/PageHeading";
import { Skeleton } from "@/components/Skeleton";
import { EmptyState, ErrorState, ForbiddenState } from "@/components/States";
import { Table } from "@/components/Table";
import { listPendingApprovals } from "@/lib/endpoints";
import { errorText, isForbidden } from "@/lib/errorText";
import { formatDateTime } from "@/lib/format";
import { useApiData } from "@/lib/useApiData";

/** S5 待审批（经理首页，FR8）：只显示后端返回的、等当前经理审批的单。 */
export function PendingApprovalsView() {
  const { data, error, loading, reload } = useApiData(listPendingApprovals);

  return (
    <>
      <PageHeading
        section="审批中心"
        title="待审批"
        description="查看待处理采购单的商品明细和判定金额，再决定批准或驳回。"
      >
        {data ? <span className="qm-count">{data.items.length} 张待审批</span> : null}
      </PageHeading>
      {loading ? <Skeleton count={1} height={200} /> : null}
      {!loading && error && isForbidden(error) ? <ForbiddenState /> : null}
      {!loading && error && !isForbidden(error) ? (
        <ErrorState
          message={errorText(error, "待审批列表没有加载出来，请刷新重试")}
          onRetry={reload}
        />
      ) : null}
      {!loading && !error && data && data.items.length === 0 ? (
        <EmptyState message="现在没有等你审批的采购单" />
      ) : null}
      {!loading && !error && data && data.items.length > 0 ? (
        <Table
          caption="待审批采购单"
          testId="approvals-table"
          rows={data.items}
          rowKey={(order) => order.po_no}
          columns={[
            { key: "po", header: "单号", render: (order) => order.po_no },
            { key: "supplier", header: "供应商", render: (order) => order.supplier_name },
            {
              key: "buyer",
              header: "采购员",
              render: (order) => order.buyer_name ?? order.buyer_id,
            },
            {
              key: "amount",
              header: "判定金额",
              numeric: true,
              render: (order) => <Money value={order.decision_amount_cny} />,
            },
            {
              key: "time",
              header: "提交时间",
              render: (order) => formatDateTime(order.confirmed_at),
            },
            {
              key: "action",
              header: "操作",
              render: (order) => (
                <ButtonLink
                  href={`/approvals/${encodeURIComponent(order.po_no)}`}
                  small
                  testId={`approvals-${order.po_no}-review-button`}
                >
                  审批
                </ButtonLink>
              ),
            },
          ]}
        />
      ) : null}
    </>
  );
}
