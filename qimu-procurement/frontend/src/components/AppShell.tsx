"use client";

import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { useSession } from "@/lib/session";
import type { Role, User } from "@/lib/types";
import { Skeleton } from "./Skeleton";
import { ErrorState, ForbiddenState } from "./States";
import { TopNav } from "./TopNav";

interface AppShellProps {
  /** 能打开这个页面的角色；其他角色显示「没有权限」 */
  roles: Role[];
  children: (user: User) => ReactNode;
}

/** 登录后页面的外框：顶栏、内容区、登录和角色检查。权限以后端为准，这里只决定显示。 */
export function AppShell({ roles, children }: AppShellProps) {
  const { user, loading, error, refresh, logout } = useSession();
  const router = useRouter();

  useEffect(() => {
    if (!loading && !user && !error) router.replace("/login");
  }, [loading, user, error, router]);

  let content: ReactNode;
  if (loading || (!user && !error)) {
    content = <Skeleton count={2} />;
  } else if (error) {
    content = <ErrorState message={error} onRetry={() => void refresh()} />;
  } else if (user && !roles.includes(user.role)) {
    content = <ForbiddenState />;
  } else if (user) {
    content = children(user);
  }

  return (
    <>
      <a className="qm-skip-link" href="#main">
        跳到主要内容
      </a>
      <TopNav user={user} onLogout={() => void logout()} />
      <main className="qm-main" id="main" tabIndex={-1}>
        {content}
      </main>
    </>
  );
}
