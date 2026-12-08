import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { expect, it } from "vitest";
import { Dialog } from "./Dialog";

it("traps keyboard focus in the dialog, dismisses on Escape and restores the opener", () => {
  function Example() {
    const [open, setOpen] = useState(false);
    return (
      <>
        <button onClick={() => setOpen(true)}>打开</button>
        <Dialog
          open={open}
          title="确认采购"
          onClose={() => setOpen(false)}
          testId="sample"
          initialFocusSelector="#cancel"
          actions={
            <>
              <button id="cancel">取消</button>
              <button>提交</button>
            </>
          }
        >
          请检查金额
        </Dialog>
      </>
    );
  }

  render(<Example />);
  const opener = screen.getByRole("button", { name: "打开" });
  opener.focus();
  fireEvent.click(opener);
  const dialog = screen.getByRole("dialog", { name: "确认采购" });
  const cancel = within(dialog).getByRole("button", { name: "取消" });
  const submit = within(dialog).getByRole("button", { name: "提交" });
  expect(cancel).toHaveFocus();
  fireEvent.keyDown(cancel, { key: "Tab", shiftKey: true });
  expect(submit).toHaveFocus();
  fireEvent.keyDown(submit, { key: "Tab" });
  expect(cancel).toHaveFocus();
  fireEvent.keyDown(cancel, { key: "Escape" });
  expect(dialog).not.toBeInTheDocument();
  expect(opener).toHaveFocus();
});
