import { Alert } from "@/components/Alert";
import { Icon } from "@/components/Icon";
import { formatDate, formatDateTime } from "@/lib/format";

interface DataFreshnessProps {
  date: string;
  syncedAt: string;
  stale: boolean;
}

/** 数据截至时间；后端判定可能过期时显示黄色提示条（FR3.1、R-15）。 */
export function DataFreshness({ date, syncedAt, stale }: DataFreshnessProps) {
  return (
    <div className="qm-rp-freshness">
      <div className="qm-rp-freshness-meta">
        <span className="qm-rp-metric-icon">
          <Icon name="clock" />
        </span>
        <div>
          <p>
            检查日 <time dateTime={date}>{formatDate(date)}</time>
          </p>
          <p className="qm-secondary" data-testid="data-synced-at">
            数据截至 <time dateTime={syncedAt}>{formatDateTime(syncedAt)}</time>
          </p>
        </div>
      </div>
      {stale ? (
        <Alert tone="stale" testId="data-stale-alert">
          数据可能过期：最近同步时间 {formatDateTime(syncedAt)}
        </Alert>
      ) : null}
    </div>
  );
}
