import type { ReactNode } from "react";

export interface Column<T> {
  key: string;
  header: string;
  render: (row: T) => ReactNode;
  numeric?: boolean;
}

interface TableProps<T> {
  caption: string;
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  rowClassName?: (row: T) => string | undefined;
  footer?: ReactNode;
  testId: string;
}

/** 带表头的明细表格；caption 只给读屏使用。 */
export function Table<T>({
  caption,
  columns,
  rows,
  rowKey,
  rowClassName,
  footer,
  testId,
}: TableProps<T>) {
  return (
    <div className="qm-table-frame">
      <p className="qm-table-hint" aria-hidden="true">
        左右滑动查看完整表格
      </p>
      <div className="qm-table-wrap" role="region" aria-label={caption} tabIndex={0}>
        <table className="qm-table" data-testid={testId}>
          <caption className="qm-visually-hidden">{caption}</caption>
          <thead>
            <tr>
              {columns.map((column) => (
                <th
                  key={column.key}
                  scope="col"
                  className={column.numeric ? "qm-number" : undefined}
                >
                  {column.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={rowKey(row)} className={rowClassName?.(row)} data-testid={`${testId}-row`}>
                {columns.map((column) => (
                  <td key={column.key} className={column.numeric ? "qm-number" : undefined}>
                    {column.render(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
          {footer ? (
            <tfoot>
              <tr>
                <td colSpan={columns.length}>{footer}</td>
              </tr>
            </tfoot>
          ) : null}
        </table>
      </div>
    </div>
  );
}
