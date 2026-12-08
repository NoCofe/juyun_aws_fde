interface SkeletonProps {
  /** 骨架块数量 */
  count?: number;
  height?: number;
  /** 以卡片网格排列 */
  grid?: boolean;
}

/** 加载中占位 */
export function Skeleton({ count = 3, height = 160, grid = false }: SkeletonProps) {
  const blocks = Array.from({ length: count }, (_, index) => (
    <div key={index} className="qm-skeleton" style={{ height }} />
  ));
  return (
    <div
      role="status"
      aria-live="polite"
      data-testid="loading-skeleton"
      className={grid ? "qm-card-grid" : "qm-section"}
    >
      <span className="qm-visually-hidden">正在加载</span>
      {blocks}
    </div>
  );
}
