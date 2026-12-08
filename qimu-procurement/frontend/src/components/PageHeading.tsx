import type { ReactNode } from "react";

interface PageHeadingProps {
  section: string;
  title: string;
  description?: string;
  children?: ReactNode;
}

export function PageHeading({ section, title, description, children }: PageHeadingProps) {
  return (
    <header className="qm-page-heading">
      <div>
        <p className="qm-eyebrow">{section}</p>
        <h1>{title}</h1>
        {description ? <p className="qm-page-heading-copy">{description}</p> : null}
      </div>
      {children ? <div className="qm-heading-aside">{children}</div> : null}
    </header>
  );
}
