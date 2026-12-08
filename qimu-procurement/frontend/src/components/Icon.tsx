import type { IconName } from "@/lib/labels";

const PATHS: Record<IconName, string> = {
  check: "M4 10.5l4 4 8-9",
  warning: "M10 3l8 14H2L10 3zm0 5v4m0 3v.01",
  cross: "M5 5l10 10M15 5L5 15",
  clock: "M10 2a8 8 0 100 16 8 8 0 000-16zm0 4v4l3 2",
  pencil: "M4 16l1-4 8-8 3 3-8 8-4 1z",
  ban: "M10 2a8 8 0 100 16 8 8 0 000-16zM4.5 4.5l11 11",
  box: "M3 6l7-3 7 3v8l-7 3-7-3V6zm0 0l7 3 7-3m-7 3v8",
  info: "M10 2a8 8 0 100 16 8 8 0 000-16zm0 7v5m0-8v.01",
};

interface IconProps {
  name: IconName;
  size?: number;
}

/** 装饰性图标：总是配合文字使用，所以对读屏隐藏。 */
export function Icon({ name, size = 16 }: IconProps) {
  return (
    <svg
      aria-hidden="true"
      data-testid={`icon-${name}`}
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      focusable="false"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
