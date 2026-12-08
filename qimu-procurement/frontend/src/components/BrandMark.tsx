import Image from "next/image";
import Link from "next/link";

export function BrandMark() {
  return (
    <Link href="/" className="qm-brand-mark" data-testid="topnav-logo-link">
      <Image src="/brand/qimu-logo.svg" alt="" width={42} height={42} unoptimized />
      <span className="qm-brand-label">
        <span className="qm-brand-name">栖木采购</span>
        <span className="qm-brand-caption">家居供应链工作台</span>
      </span>
    </Link>
  );
}
