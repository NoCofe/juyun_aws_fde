import { Alert } from "@/components/Alert";
import { formatDateTime } from "@/lib/format";

interface DataFreshnessProps {
  syncedAt: string;
  stale: boolean;
}

/** 数据截至时间；后端判定可能过期时显示黄色提示条（FR3.1、R-15）。 */
export function DataFreshness({ syncedAt, stale }: DataFreshnessProps) {
  return (
    <>
      <p className="qm-secondary" data-testid="data-synced-at">
        数据截至 {formatDateTime(syncedAt)}
      </p>
      {stale ? (
        <Alert tone="stale" testId="data-stale-alert">
          数据可能过期：最近同步时间 {formatDateTime(syncedAt)}
        </Alert>
      ) : null}
    </>
  );
}
