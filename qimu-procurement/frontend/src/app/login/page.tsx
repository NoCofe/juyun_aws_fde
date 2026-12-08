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
      <main className="qm-login-main" id="main">
        <div className="qm-login-layout">
          <section className="qm-login-card" aria-labelledby="login-title">
            <div className="qm-login-intro">
              <p className="qm-login-eyebrow">家居供应链工作台</p>
              <h1 id="login-title">登录栖木采购</h1>
              <p>使用工作账号查看补货建议、处理采购单与审批。</p>
            </div>
            <LoginForm onSuccess={handleSuccess} />
            <p className="qm-login-help">没有工作账号？请联系你的采购系统管理员。</p>
          </section>
          <div className="qm-login-showroom" aria-hidden="true">
            <div className="qm-login-showroom-copy">
              <p className="qm-login-photo-eyebrow">栖木 · 家居供应链</p>
              <p className="qm-login-photo-title">每一笔补货，都有据可依。</p>
              <p className="qm-login-photo-description">
                从库存判断到采购确认，工作在同一个地方完成。
              </p>
            </div>
          </div>
        </div>
      </main>
    </>
  );
}
