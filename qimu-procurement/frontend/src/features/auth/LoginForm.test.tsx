import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { mockUsers } from "@/mocks/data";
import type { ErrorBody, LoginResponse } from "@/lib/types";
import { LoginForm } from "./LoginForm";

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function fillAndSubmit(userId: string, password: string) {
  fireEvent.change(screen.getByLabelText("账号"), { target: { value: userId } });
  fireEvent.change(screen.getByLabelText("密码"), { target: { value: password } });
  fireEvent.click(screen.getByTestId("login-form-submit-button"));
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("LoginForm 登录页", () => {
  it("渲染有可见标签的账号、密码和登录按钮，账号框自动获得焦点", () => {
    render(<LoginForm onSuccess={vi.fn()} />);
    expect(screen.getByLabelText("账号")).toHaveFocus();
    expect(screen.getByLabelText("密码")).toHaveAttribute("type", "password");
    expect(screen.getByTestId("login-form-submit-button")).toHaveTextContent("登录");
  });

  it("登录成功后把后端返回的用户交给调用方", async () => {
    const success: LoginResponse = { token: "t", user: mockUsers.B01 };
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, success));
    vi.stubGlobal("fetch", fetchMock);
    const onSuccess = vi.fn();
    render(<LoginForm onSuccess={onSuccess} />);

    fillAndSubmit("B01", "secret");

    await waitFor(() => expect(onSuccess).toHaveBeenCalledWith(mockUsers.B01));
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/auth/login");
    expect(init.body).toBe(JSON.stringify({ user_id: "B01", password: "secret" }));
  });

  it("账号或密码错误时显示红色提示，不调用成功回调", async () => {
    const failure: ErrorBody = { error: { code: "UNAUTHENTICATED", message: "未登录" } };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(401, failure)));
    const onSuccess = vi.fn();
    render(<LoginForm onSuccess={onSuccess} />);

    fillAndSubmit("B01", "wrong");

    expect(await screen.findByTestId("login-form-error")).toHaveTextContent("账号或密码不正确");
    expect(screen.getByLabelText("账号")).toHaveAttribute("aria-invalid", "true");
    expect(onSuccess).not.toHaveBeenCalled();
  });

  it("没填账号密码时直接提示，不发请求", () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    render(<LoginForm onSuccess={vi.fn()} />);

    fireEvent.click(screen.getByTestId("login-form-submit-button"));

    expect(screen.getByTestId("login-form-error")).toHaveTextContent("请输入账号和密码");
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
