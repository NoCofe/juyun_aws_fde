// 接口客户端：封装 fetch，统一处理 Cookie、JSON 请求头、统一错误格式和 401 跳转登录（契约 C4 第 2 节）。

import { mockFetch } from "@/mocks/handlers";

export const API_PREFIX = "/api/v1";

/** 后端返回的统一错误，或网络错误（status 为 0）。 */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;

  constructor(
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

const DEFAULT_MESSAGES: Record<number, string> = {
  400: "请求不正确，请检查填写的内容",
  401: "请先登录",
  403: "你没有权限进行这个操作",
  404: "没有找到对应的内容",
  409: "数据已经变化，请刷新后重试",
  422: "操作没有通过检查",
};

const DEFAULT_CODES: Record<number, string> = {
  400: "BAD_REQUEST",
  401: "UNAUTHENTICATED",
  403: "FORBIDDEN",
  404: "NOT_FOUND",
  409: "INVALID_STATE",
  422: "UNPROCESSABLE",
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** 把非 2xx 响应解析成 ApiError；响应体不是统一错误格式时按状态码给中文说明。 */
export async function toApiError(response: Response): Promise<ApiError> {
  const status = response.status;
  const fallbackMessage = DEFAULT_MESSAGES[status] ?? "服务暂时出错，请稍后重试";
  const fallbackCode = DEFAULT_CODES[status] ?? "SERVER_ERROR";
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  const error = isRecord(body) && isRecord(body.error) ? body.error : null;
  if (!error) return new ApiError(status, fallbackCode, fallbackMessage);
  const code = typeof error.code === "string" ? error.code : fallbackCode;
  const message =
    typeof error.message === "string" && error.message ? error.message : fallbackMessage;
  const details = isRecord(error.details) ? error.details : {};
  return new ApiError(status, code, message, details);
}

export function isApiError(value: unknown): value is ApiError {
  return value instanceof ApiError;
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  /** 401 时跳转登录页；登录和查询当前用户的接口关闭它 */
  redirectOn401?: boolean;
}

function isMockMode(): boolean {
  return process.env.NEXT_PUBLIC_QM_USE_MOCKS === "1";
}

/** 会话失效时发出的浏览器事件；SessionProvider 收到后清空登录状态并跳转登录页。 */
export const UNAUTHENTICATED_EVENT = "qm:unauthenticated";

function redirectToLogin(): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new Event(UNAUTHENTICATED_EVENT));
}

function buildInit(method: string, body: unknown): RequestInit {
  const headers: Record<string, string> = { Accept: "application/json" };
  const init: RequestInit = { method, credentials: "include", headers };
  if (method !== "GET") {
    // 写接口只接受 application/json 的请求体（契约 C4 防跨站请求）
    headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body ?? {});
  }
  return init;
}

async function readJson<T>(response: Response): Promise<T> {
  if (response.status === 204) return undefined as T;
  const text = await response.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

/** 调用后端接口。path 不含 /api/v1 前缀，例如 "/auth/me"。 */
export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, redirectOn401 = true } = options;
  const fetcher = isMockMode() ? mockFetch : globalThis.fetch.bind(globalThis);
  let response: Response;
  try {
    response = await fetcher(`${API_PREFIX}${path}`, buildInit(method, body));
  } catch (cause) {
    console.error("接口请求失败", { path, method, cause });
    throw new ApiError(0, "NETWORK_ERROR", "连不上后端服务，请检查网络后重试");
  }
  if (!response.ok) {
    const error = await toApiError(response);
    if (error.status === 401 && redirectOn401) redirectToLogin();
    throw error;
  }
  return readJson<T>(response);
}
