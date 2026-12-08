// 把 ApiError 变成给人看的中文说明；不显示错误代码。

import { ApiError, isApiError } from "./api";
import { formatMoney } from "./format";
import { DRAFT_INVALID_LABELS, labelOf } from "./labels";

/** 草稿失效（409 DRAFT_INVALID）时的提示 */
export function draftInvalidText(error: ApiError): string {
  const reason = typeof error.details.reason === "string" ? error.details.reason : "";
  const why = reason ? labelOf(DRAFT_INVALID_LABELS, reason) : "";
  return why ? `草稿已失效，请重新生成（${why}）` : "草稿已失效，请重新生成";
}

/** 通用：优先用后端的中文 message，个别代码补充更具体的说明 */
export function errorText(cause: unknown, fallback = "操作没有完成，请稍后重试"): string {
  if (!isApiError(cause)) return fallback;
  if (cause.code === "DRAFT_INVALID") return draftInvalidText(cause);
  if (cause.code === "BELOW_MOA" && typeof cause.details.max_reducible_cny === "string") {
    return `改完后会低于起订额，最多只能减少 ${formatMoney(cause.details.max_reducible_cny)} 元`;
  }
  if (cause.code === "QTY_INCREASE_NOT_ALLOWED") {
    const violations = cause.details.violations;
    const exceedsMax =
      Array.isArray(violations) &&
      violations.some(
        (item: unknown) =>
          typeof item === "object" &&
          item !== null &&
          "code" in item &&
          item.code === "EXCEEDS_MAX_STOCK",
      );
    return exceedsMax ? "数量只能减少，不能增加；也会超过最高库存" : "数量只能减少，不能增加";
  }
  return cause.message || fallback;
}

export function isForbidden(cause: unknown): boolean {
  return isApiError(cause) && cause.status === 403;
}

export function isNotFound(cause: unknown): boolean {
  return isApiError(cause) && cause.status === 404;
}
