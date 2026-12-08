import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { QtyInput } from "./QtyInput";

function Harness({
  initial,
  max,
  onChange,
}: {
  initial: number;
  max: number;
  onChange: (qty: number) => void;
}) {
  const [value, setValue] = useState(initial);
  return (
    <QtyInput
      productName="遮光窗帘 1.5m"
      value={value}
      max={max}
      onChange={(qty) => {
        setValue(qty);
        onChange(qty);
      }}
      testId="qty"
    />
  );
}

describe("QtyInput 数量输入不能超过建议数量", () => {
  it("上限是建议数量，并有可见的上限说明和标签", () => {
    render(<Harness initial={45} max={45} onChange={vi.fn()} />);
    const input = screen.getByLabelText("遮光窗帘 1.5m 本次数量");
    expect(input).toHaveAttribute("max", "45");
    expect(screen.getByText("上限 45")).toBeInTheDocument();
  });

  it("改小时直接接受", () => {
    const onChange = vi.fn();
    render(<Harness initial={45} max={45} onChange={onChange} />);
    fireEvent.change(screen.getByTestId("qty"), { target: { value: "40" } });
    expect(onChange).toHaveBeenLastCalledWith(40);
    expect(screen.getByTestId("qty")).toHaveValue(40);
    expect(screen.queryByTestId("qty-hint")).toBeNull();
  });

  it("改大时改回建议数量，并提示只能减少", () => {
    const onChange = vi.fn();
    render(<Harness initial={45} max={45} onChange={onChange} />);
    fireEvent.change(screen.getByTestId("qty"), { target: { value: "50" } });
    expect(onChange).toHaveBeenLastCalledWith(45);
    expect(screen.getByTestId("qty")).toHaveValue(45);
    expect(screen.getByTestId("qty-hint")).toHaveTextContent("只能减少，不能增加");
  });

  it("负数或小数不接受", () => {
    const onChange = vi.fn();
    render(<Harness initial={4} max={4} onChange={onChange} />);
    fireEvent.change(screen.getByTestId("qty"), { target: { value: "-1" } });
    expect(onChange).not.toHaveBeenCalled();
    expect(screen.getByTestId("qty-hint")).toHaveTextContent("请输入 0 或正整数");
  });
});
