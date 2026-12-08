"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError, isApiError } from "./api";

export interface ApiData<T> {
  data: T | null;
  error: ApiError | null;
  loading: boolean;
  reload: () => void;
  setData: (data: T) => void;
}

interface Settled<T> {
  loader: () => Promise<T>;
  attempt: number;
  data: T | null;
  error: ApiError | null;
}

function toError(cause: unknown): ApiError {
  if (isApiError(cause)) return cause;
  console.error("页面数据处理失败", cause);
  return new ApiError(0, "CLIENT_ERROR", "页面出错了，请刷新重试");
}

/**
 * 读取一个接口的数据，给页面提供加载中、错误和重新加载。
 * loader 需由调用方用 useCallback 固定；loader 或重新加载次数变化时重新请求。
 * 「加载中」由最近一次完成的请求是否对应当前 loader 和次数推出，不在 effect 里同步改状态。
 */
export function useApiData<T>(loader: () => Promise<T>): ApiData<T> {
  const [attempt, setAttempt] = useState(0);
  const [settled, setSettled] = useState<Settled<T> | null>(null);

  useEffect(() => {
    let cancelled = false;
    loader().then(
      (data) => {
        if (!cancelled) setSettled({ loader, attempt, data, error: null });
      },
      (cause: unknown) => {
        if (!cancelled) {
          setSettled((previous) => ({
            loader,
            attempt,
            data: previous?.loader === loader ? previous.data : null,
            error: toError(cause),
          }));
        }
      },
    );
    return () => {
      cancelled = true;
    };
  }, [loader, attempt]);

  const reload = useCallback(() => setAttempt((value) => value + 1), []);
  const setData = useCallback(
    (data: T) => setSettled((previous) => ({ ...previous, loader, attempt, data, error: null })),
    [loader, attempt],
  );

  const current = settled !== null && settled.loader === loader && settled.attempt === attempt;
  const sameLoader = settled !== null && settled.loader === loader;
  return {
    data: sameLoader ? settled.data : null,
    error: current ? settled.error : null,
    loading: !current,
    reload,
    setData,
  };
}
