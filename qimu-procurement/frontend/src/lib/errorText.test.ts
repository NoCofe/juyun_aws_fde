import { expect, it } from "vitest";
import { ApiError } from "./api";
import { errorText } from "./errorText";

it("尝试增加数量时，同时解释后端返回的最高库存超限", () => {
  const error = new ApiError(422, "QTY_INCREASE_NOT_ALLOWED", "不能增加", {
    violations: [{ code: "QTY_INCREASE_NOT_ALLOWED" }, { code: "EXCEEDS_MAX_STOCK", room_qty: 0 }],
  });
  expect(errorText(error)).toBe("数量只能减少，不能增加；也会超过最高库存");
});
