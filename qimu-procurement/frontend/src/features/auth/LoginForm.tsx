"use client";

import { useState, type FormEvent } from "react";
import { Button } from "@/components/Button";
import { Icon } from "@/components/Icon";
import { isApiError } from "@/lib/api";
import { login } from "@/lib/endpoints";
import type { User } from "@/lib/types";

interface LoginFormProps {
  onSuccess: (user: User) => void;
}

/** S0 登录表单（FR1.1）：账号、密码，错误时在输入框下方显示红色文字和图标。 */
export function LoginForm({ onSuccess }: LoginFormProps) {
  const [userId, setUserId] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!userId.trim() || !password) {
      setError("请输入账号和密码");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const result = await login(userId.trim(), password);
      onSuccess(result.user);
    } catch (cause) {
      if (isApiError(cause) && cause.status === 401) setError("账号或密码不正确");
      else setError(isApiError(cause) ? cause.message : "登录没有完成，请稍后重试");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="qm-section" onSubmit={handleSubmit} noValidate data-testid="login-form">
      <div className="qm-field">
        <label htmlFor="login-user-id">账号</label>
        <input
          id="login-user-id"
          className="qm-input"
          autoFocus
          autoComplete="username"
          value={userId}
          onChange={(event) => setUserId(event.target.value)}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? "login-error" : undefined}
          data-testid="login-form-user-id-input"
        />
      </div>
      <div className="qm-field">
        <label htmlFor="login-password">密码</label>
        <input
          id="login-password"
          className="qm-input"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? "login-error" : undefined}
          data-testid="login-form-password-input"
        />
        {error ? (
          <p
            id="login-error"
            className="qm-field-error"
            role="alert"
            data-testid="login-form-error"
          >
            <Icon name="cross" />
            <span>{error}</span>
          </p>
        ) : null}
      </div>
      <div>
        <Button type="submit" busy={busy} busyText="登录中" testId="login-form-submit-button">
          登录
        </Button>
      </div>
    </form>
  );
}
