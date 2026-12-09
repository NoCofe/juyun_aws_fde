"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/Button";
import { apiRequest, isApiError } from "@/lib/api";

interface MintedToken {
  access_token: string;
  expires_in: number;
  scope: "qimu:mcp:read";
}

export function McpAccess() {
  const [open, setOpen] = useState(false);
  const [token, setToken] = useState<MintedToken | null>(null);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState("");
  const [manualCopy, setManualCopy] = useState(false);

  useEffect(() => {
    if (!token) return;
    const timer = window.setTimeout(() => {
      setToken(null);
      setManualCopy(false);
      setMessage("令牌已过期，可以重新生成。");
    }, token.expires_in * 1000);
    return () => window.clearTimeout(timer);
  }, [token]);

  function toggle() {
    if (open) {
      setToken(null);
      setMessage("");
      setManualCopy(false);
    }
    setOpen(!open);
  }

  async function mint() {
    if (pending) return;
    setPending(true);
    setMessage("");
    try {
      const result = await apiRequest<MintedToken>("/mcp-token", { method: "POST" });
      if (
        result?.scope !== "qimu:mcp:read" ||
        typeof result.access_token !== "string" ||
        !result.access_token ||
        !Number.isFinite(result.expires_in) ||
        result.expires_in < 1 ||
        result.expires_in > 3600
      ) {
        throw new Error("Malformed MCP token");
      }
      setToken(result);
    } catch (cause) {
      setMessage(
        isApiError(cause) && cause.status === 503
          ? "管理员尚未启用 MCP。采购助手仍可在这里使用。"
          : "无法生成 MCP 令牌，请稍后重试。",
      );
    } finally {
      setPending(false);
    }
  }

  async function copy() {
    if (!token) return;
    try {
      await navigator.clipboard.writeText(token.access_token);
      setMessage("已复制。请只粘贴到受信任的 MCP 客户端设置。");
    } catch {
      setManualCopy(true);
      setMessage("浏览器未允许访问剪贴板，请手动复制下方令牌。");
    }
  }

  return (
    <section className="qm-assistant-mcp">
      <button
        aria-expanded={open}
        aria-controls="assistant-mcp-access"
        className="qm-assistant-mcp-toggle"
        onClick={toggle}
        disabled={pending}
        type="button"
      >
        MCP 客户端连接 <span aria-hidden="true">{open ? "−" : "+"}</span>
      </button>
      {open ? (
        <div id="assistant-mcp-access" className="qm-assistant-mcp-content">
          <p className="qm-note">
            外部客户端仅能查询。令牌最多有效 60 分钟，退出登录后失效。不要发给他人。
          </p>
          {token ? (
            <>
              <p className="qm-note">
                连接地址：<code>/mcp</code>（本系统域名，正式环境使用 HTTPS）
              </p>
              <Button onClick={() => void copy()} testId="assistant-copy-mcp-token">
                复制只读令牌
              </Button>
              {manualCopy ? (
                <input
                  className="qm-input"
                  aria-label="只读 MCP 令牌"
                  readOnly
                  value={token.access_token}
                  onFocus={(event) => event.target.select()}
                  autoComplete="off"
                />
              ) : null}
            </>
          ) : (
            <Button onClick={() => void mint()} busy={pending} testId="assistant-mint-mcp-token">
              生成只读令牌
            </Button>
          )}
          {message ? (
            <p className="qm-note" role="status">
              {message}
            </p>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
