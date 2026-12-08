"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Skeleton } from "@/components/Skeleton";
import { ErrorState } from "@/components/States";
import { homePathFor } from "@/lib/labels";
import { useSession } from "@/lib/session";

/** 根路径：已登录按角色进入首页，未登录进入登录页。 */
export default function HomePage() {
  const { user, loading, error, refresh } = useSession();
  const router = useRouter();

  useEffect(() => {
    if (loading || error) return;
    router.replace(user ? homePathFor(user.role) : "/login");
  }, [user, loading, error, router]);

  return (
    <main className="qm-main">
      {error ? (
        <ErrorState message={error} onRetry={() => void refresh()} />
      ) : (
        <Skeleton count={1} />
      )}
    </main>
  );
}
