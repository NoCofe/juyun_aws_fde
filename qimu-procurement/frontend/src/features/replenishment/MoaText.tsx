import { Money } from "@/components/Money";
import { formatDate } from "@/lib/format";
import type { Moa } from "@/lib/types";

interface MoaTextProps {
  moa: Moa | null;
  nextMoa?: Moa | null;
}

/** 起订额和生效日期；下一条未生效的起订额一起显示，并注明今天不用。 */
export function MoaText({ moa, nextMoa }: MoaTextProps) {
  return (
    <span data-testid="moa-text">
      {moa ? (
        <>
          起订额 <Money value={moa.moa_cny} />（{formatDate(moa.effective_from)} 起
        </>
      ) : (
        "当前未配置生效的起订额"
      )}
      {nextMoa ? (
        <>
          ；{formatDate(nextMoa.effective_from)} 起为 <Money value={nextMoa.moa_cny} />
          ，今天不用
        </>
      ) : null}
      {moa ? "）" : null}
    </span>
  );
}
