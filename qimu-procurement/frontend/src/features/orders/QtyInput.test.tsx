import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { QtyInput } from "./QtyInput";

function Harness({
  initial,
  max,
  stockRoom,
  onChange,
}: {
  initial: number;
  max: number;
  stockRoom?: number;
  onChange: (qty: number) => void;
}) {
  const [value, setValue] = useState(initial);
  return (
    <QtyInput
      productName="遮光窗帘 1.5m"
      value={value}
      max={max}
      stockRoom={stockRoom}
      onChange={(qty) => {
        setValue(qty);
        onChange(qty);
      }}
      testId="qty"
    />
  );
}

describe("QtyInput 数量输入不能超过当前已保存数量", () => {
  it("上限是当前已保存数量，并有可见的上限说明和标签", () => {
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

  it("改大时保留原值，说明只能减少及最高库存超限", () => {
    const onChange = vi.fn();
    render(<Harness initial={40} max={45} stockRoom={46} onChange={onChange} />);
    fireEvent.change(screen.getByTestId("qty"), { target: { value: "50" } });
    expect(onChange).not.toHaveBeenCalled();
    expect(screen.getByTestId("qty")).toHaveValue(40);
    expect(screen.getByTestId("qty-hint")).toHaveTextContent(
      "只能减少，不能增加；也会超过最高库存",
    );
  });

  it.each(["0", "-1", "1.5"])("不接受无效数量 %s", (invalidQty) => {
    const onChange = vi.fn();
    render(<Harness initial={4} max={4} onChange={onChange} />);
    fireEvent.change(screen.getByTestId("qty"), { target: { value: invalidQty } });
    expect(onChange).not.toHaveBeenCalled();
    expect(screen.getByTestId("qty-hint")).toHaveTextContent("请输入大于 0 的整数");
  });
});
