"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { TopNav } from "@/components/TopNav";
import { LoginForm } from "@/features/auth/LoginForm";
import { homePathFor } from "@/lib/labels";
import { useSession } from "@/lib/session";
import type { User } from "@/lib/types";

/** S0 登录：登录后按角色进入首页（FR1.1、FR1.2）。 */
export default function LoginPage() {
  const { user, loading, setUser } = useSession();
  const router = useRouter();

  useEffect(() => {
    if (!loading && user) router.replace(homePathFor(user.role));
  }, [user, loading, router]);

  function handleSuccess(loggedIn: User) {
    setUser(loggedIn);
    router.replace(homePathFor(loggedIn.role));
  }

  return (
    <>
      <TopNav user={null} />
      <main className="qm-main" style={{ maxWidth: 440 }}>
        <h1>采购补货系统</h1>
        <LoginForm onSuccess={handleSuccess} />
      </main>
    </>
  );
}
