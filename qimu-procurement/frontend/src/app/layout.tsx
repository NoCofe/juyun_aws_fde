import type { Metadata } from "next";
import { Suspense, type ReactNode } from "react";
import { SessionProvider } from "@/lib/session";
import "./globals.css";
import "../styles/brand-shell.css";

export const metadata: Metadata = {
  applicationName: "栖木采购",
  title: "栖木采购｜家居供应链工作台",
  description: "查看补货方案、确认采购单并完成审批的家居供应链工作台。",
  icons: {
    icon: { url: "/brand/qimu-logo.svg", type: "image/svg+xml", sizes: "any" },
  },
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>
        {/* 页面都在浏览器端读取路由参数和登录状态，放在 Suspense 里，预渲染时先输出空外壳 */}
        <Suspense fallback={null}>
          <SessionProvider>{children}</SessionProvider>
        </Suspense>
      </body>
    </html>
  );
}
