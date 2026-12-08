"use client";

import { useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { UNAUTHENTICATED_EVENT, isApiError } from "./api";
import { getMe, logout as logoutRequest } from "./endpoints";
import type { User } from "./types";

interface SessionValue {
  user: User | null;
  /** 正在向后端确认登录状态 */
  loading: boolean;
  /** 查询当前用户失败（不是 401） */
  error: string | null;
  setUser: (user: User | null) => void;
  refresh: () => Promise<void>;
  logout: () => Promise<void>;
}

const SessionContext = createContext<SessionValue | null>(null);

interface SessionState {
  user: User | null;
  loading: boolean;
  error: string | null;
}

async function loadSession(): Promise<SessionState> {
  try {
    return { user: await getMe(), loading: false, error: null };
  } catch (cause) {
    if (isApiError(cause) && cause.status === 401)
      return { user: null, loading: false, error: null };
    const error = isApiError(cause) ? cause.message : "登录状态没有查到，请刷新重试";
    return { user: null, loading: false, error };
  }
}

/** 登录状态：页面加载时用 /auth/me 确认；会话令牌在 HttpOnly Cookie 里，前端不保存。 */
export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<SessionState>({ user: null, loading: true, error: null });
  const router = useRouter();

  useEffect(() => {
    let cancelled = false;
    loadSession().then((next) => {
      if (!cancelled) setState(next);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  // 任何接口返回 401（会话过期）时跳转登录页
  useEffect(() => {
    function handleUnauthenticated() {
      setState({ user: null, loading: false, error: null });
      if (window.location.pathname !== "/login") router.replace("/login");
    }
    window.addEventListener(UNAUTHENTICATED_EVENT, handleUnauthenticated);
    return () => window.removeEventListener(UNAUTHENTICATED_EVENT, handleUnauthenticated);
  }, [router]);

  const refresh = useCallback(async () => {
    setState((current) => ({ ...current, loading: true, error: null }));
    setState(await loadSession());
  }, []);

  const setUser = useCallback((user: User | null) => {
    setState({ user, loading: false, error: null });
  }, []);

  const logout = useCallback(async () => {
    try {
      await logoutRequest();
    } catch (cause) {
      console.error("退出失败", cause);
    }
    setState({ user: null, loading: false, error: null });
    router.replace("/login");
  }, [router]);

  const value = useMemo(
    () => ({ ...state, setUser, refresh, logout }),
    [state, setUser, refresh, logout],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession 需要放在 SessionProvider 里使用");
  return value;
}
