import Link from "next/link";
import type { ButtonHTMLAttributes, ReactNode } from "react";

export type ButtonVariant = "primary" | "secondary" | "danger" | "link";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  small?: boolean;
  /** 操作中：显示 busyText 并禁用，防止重复提交 */
  busy?: boolean;
  busyText?: string;
  testId: string;
}

function classNameFor(variant: ButtonVariant, small: boolean): string {
  return ["qm-btn", `qm-btn-${variant}`, small ? "qm-btn-small" : ""].filter(Boolean).join(" ");
}

/** 胶囊形按钮：主按钮蓝底白字，次按钮白底黑边，危险操作白底红边。 */
export function Button({
  variant = "primary",
  small = false,
  busy = false,
  busyText,
  testId,
  children,
  disabled,
  type = "button",
  ...rest
}: ButtonProps) {
  return (
    <button
      {...rest}
      type={type}
      className={classNameFor(variant, small)}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      data-testid={testId}
    >
      {busy && busyText ? busyText : children}
    </button>
  );
}

interface ButtonLinkProps {
  href: string;
  variant?: ButtonVariant;
  small?: boolean;
  testId: string;
  children: ReactNode;
}

/** 外观是按钮的链接（用于页面跳转） */
export function ButtonLink({
  href,
  variant = "primary",
  small = false,
  testId,
  children,
}: ButtonLinkProps) {
  return (
    <Link href={href} className={classNameFor(variant, small)} data-testid={testId}>
      {children}
    </Link>
  );
}
