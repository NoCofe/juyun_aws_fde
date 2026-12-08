import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { McpAccess } from "./McpAccess";

afterEach(() => vi.unstubAllGlobals());

it("does not mint automatically, never shows the token unless clipboard fallback is needed", async () => {
  const fetchMock = vi.fn().mockResolvedValue(
    Response.json({
      access_token: "demo-secret",
      expires_in: 600,
      scope: "qimu:mcp:read",
    }),
  );
  vi.stubGlobal("fetch", fetchMock);
  render(<McpAccess />);
  fireEvent.click(screen.getByRole("button", { name: /MCP 客户端连接/ }));
  expect(fetchMock).not.toHaveBeenCalled();
  fireEvent.click(screen.getByTestId("assistant-mint-mcp-token"));
  const copy = await screen.findByTestId("assistant-copy-mcp-token");
  expect(screen.queryByDisplayValue("demo-secret")).not.toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledWith(
    "/api/v1/mcp-token",
    expect.objectContaining({ method: "POST" }),
  );
  fireEvent.click(copy);
  expect(await screen.findByLabelText("只读 MCP 令牌")).toHaveValue("demo-secret");
  fireEvent.click(screen.getByRole("button", { name: /MCP 客户端连接/ }));
  expect(screen.queryByDisplayValue("demo-secret")).not.toBeInTheDocument();
});

it("shows when MCP is not configured", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({}, { status: 503 })));
  render(<McpAccess />);
  fireEvent.click(screen.getByRole("button", { name: /MCP 客户端连接/ }));
  fireEvent.click(screen.getByTestId("assistant-mint-mcp-token"));
  expect(await screen.findByRole("status")).toHaveTextContent("管理员尚未启用 MCP");
});
