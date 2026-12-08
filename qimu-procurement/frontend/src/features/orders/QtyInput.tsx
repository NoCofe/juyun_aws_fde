"use client";

import { useId, useState, type ChangeEvent } from "react";
import { Icon } from "@/components/Icon";

interface QtyInputProps {
  productName: string;
  value: number;
  /** 上限：当前已保存数量。数量只能改小（FR6.1、AC-12） */
  max: number;
  /** 生成草稿时的剩余库存空间；保存时后端再核对实际库存。 */
  stockRoom?: number;
  onChange: (qty: number) => void;
  disabled?: boolean;
  testId: string;
}

/** 草稿数量超出上限时保留上个有效值，并说明拒绝原因。 */
export function QtyInput({
  productName,
  value,
  max,
  stockRoom,
  onChange,
  disabled,
  testId,
}: QtyInputProps) {
  const inputId = useId();
  const limitId = useId();
  const errorId = useId();
  const [hint, setHint] = useState<string | null>(null);

  function handleChange(event: ChangeEvent<HTMLInputElement>) {
    const raw = event.target.value.trim();
    const next = Number(raw);
    if (!Number.isSafeInteger(next) || next < 1) {
      setHint("请输入大于 0 的整数");
      return;
    }
    if (next > max) {
      setHint(
        stockRoom !== undefined && next > stockRoom
          ? "只能减少，不能增加；也会超过最高库存"
          : "只能减少，不能增加",
      );
      return;
    }
    setHint(null);
    onChange(next);
  }

  return (
    <div className="qm-qty">
      <label htmlFor={inputId} className="qm-visually-hidden">
        {productName} 本次数量
      </label>
      <input
        id={inputId}
        className="qm-input"
        type="number"
        inputMode="numeric"
        min={1}
        max={max}
        step={1}
        value={value}
        onChange={handleChange}
        disabled={disabled}
        aria-describedby={hint ? `${limitId} ${errorId}` : limitId}
        aria-invalid={hint ? true : undefined}
        data-testid={testId}
      />
      <span id={limitId} className="qm-note">
        上限 {max}
      </span>
      {hint ? (
        <span id={errorId} className="qm-field-error" role="alert" data-testid={`${testId}-hint`}>
          <Icon name="warning" />
          {hint}
        </span>
      ) : null}
    </div>
  );
}
