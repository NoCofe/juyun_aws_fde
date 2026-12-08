import type { ReactNode } from "react";
import { Button } from "./Button";
import { Icon } from "./Icon";

interface EmptyStateProps {
  message: string;
  action?: ReactNode;
  testId?: string;
}

/** 空状态：一句话说明为什么空，加一个下一步操作 */
export function EmptyState({ message, action, testId = "empty-state" }: EmptyStateProps) {
  return (
    <div className="qm-state" data-testid={testId}>
      <p>{message}</p>
      {action}
    </div>
  );
}

interface ErrorStateProps {
  message: string;
  onRetry?: () => void;
  testId?: string;
}

/** 错误状态：红色图标和文字，说明发生了什么、怎么处理；不显示错误代码 */
export function ErrorState({ message, onRetry, testId = "error-state" }: ErrorStateProps) {
  return (
    <div className="qm-state" role="alert" data-testid={testId}>
      <p className="qm-row qm-tone-danger" style={{ background: "none" }}>
        <Icon name="cross" size={20} />
        <span>{message}</span>
      </p>
      {onRetry ? (
        <Button variant="secondary" onClick={onRetry} testId={`${testId}-retry-button`}>
          重新加载
        </Button>
      ) : null}
    </div>
  );
}

interface ForbiddenStateProps {
  message?: string;
}

/** 没有权限：不透露任何商品、数量、金额（AC-08） */
export function ForbiddenState({ message = "你没有权限查看这个页面" }: ForbiddenStateProps) {
  return (
    <div className="qm-state" role="alert" data-testid="forbidden-state">
      <p className="qm-row">
        <Icon name="ban" size={20} />
        <span>{message}</span>
      </p>
    </div>
  );
}
