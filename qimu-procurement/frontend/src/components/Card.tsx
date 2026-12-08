import type { ReactNode } from "react";

interface CardProps {
  children: ReactNode;
  testId?: string;
  labelledBy?: string;
}

export function Card({ children, testId, labelledBy }: CardProps) {
  return (
    <section className="qm-card" data-testid={testId} aria-labelledby={labelledBy}>
      {children}
    </section>
  );
}
