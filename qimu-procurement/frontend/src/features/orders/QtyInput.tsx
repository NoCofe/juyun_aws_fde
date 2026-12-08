"use client";

import { useId, useState, type ChangeEvent } from "react";
import { Icon } from "@/components/Icon";

interface QtyInputProps {
  productName: string;
  value: number;
  /** 上限：建议数量。数量只能改小（FR6.1、AC-12） */
  max: number;
  onChange: (qty: number) => void;
  disabled?: boolean;
  testId: string;
}

/** 草稿的数量输入：不能超过建议数量，超过时改回上限并提示「只能减少，不能增加」。 */
export function QtyInput({ productName, value, max, onChange, disabled, testId }: QtyInputProps) {
  const inputId = useId();
  const hintId = useId();
  const [hint, setHint] = useState<string | null>(null);

  function handleChange(event: ChangeEvent<HTMLInputElement>) {
    const raw = event.target.value.trim();
    const next = raw === "" ? 0 : Number(raw);
    if (!Number.isInteger(next) || next < 0) {
      setHint("请输入 0 或正整数");
      return;
    }
    if (next > max) {
      setHint("只能减少，不能增加");
      onChange(max);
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
        min={0}
        max={max}
        step={1}
        value={value}
        onChange={handleChange}
        disabled={disabled}
        aria-describedby={hintId}
        aria-invalid={hint ? true : undefined}
        data-testid={testId}
      />
      <span id={hintId} className="qm-note">
        上限 {max}
      </span>
      {hint ? (
        <span className="qm-field-error" role="alert" data-testid={`${testId}-hint`}>
          <Icon name="warning" />
          {hint}
        </span>
      ) : null}
    </div>
  );
}
