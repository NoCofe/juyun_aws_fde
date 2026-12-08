"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { menusFor, ROLE_LABELS } from "@/lib/labels";
import type { User } from "@/lib/types";
import { Button } from "./Button";

interface TopNavProps {
  user: User | null;
  onLogout?: () => void;
}

/** 顶部导航：左边文字标志，中间当前角色能用的菜单，右边「姓名 角色」和「退出」。 */
export function TopNav({ user, onLogout }: TopNavProps) {
  const pathname = usePathname() ?? "";
  const menus = user ? menusFor(user.role, user.menus) : [];
  return (
    <header className="qm-topnav">
      <div className="qm-topnav-inner">
        <Link href="/" className="qm-logo" data-testid="topnav-logo-link">
          栖木采购
        </Link>
        {user ? (
          <nav aria-label="主菜单" style={{ flex: 1 }}>
            <ul className="qm-menu">
              {menus.map((menu) => {
                const active = pathname === menu.href || pathname.startsWith(`${menu.href}/`);
                return (
                  <li key={menu.key}>
                    <Link
                      href={menu.href}
                      aria-current={active ? "page" : undefined}
                      data-testid={`topnav-menu-${menu.key}-link`}
                    >
                      {menu.label}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </nav>
        ) : (
          <div style={{ flex: 1 }} />
        )}
        {user ? (
          <div className="qm-user">
            <span data-testid="topnav-user">
              {user.name} {ROLE_LABELS[user.role] ?? user.role}
            </span>
            <Button variant="secondary" small onClick={onLogout} testId="topnav-logout-button">
              退出
            </Button>
          </div>
        ) : null}
      </div>
    </header>
  );
}
