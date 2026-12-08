"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { menusFor, ROLE_LABELS } from "@/lib/labels";
import type { User } from "@/lib/types";
import { BrandMark } from "./BrandMark";
import { Button } from "./Button";

interface TopNavProps {
  user: User | null;
  onLogout?: () => void;
}

/** 按角色呈现工作区入口；窄屏将菜单移至次行，而不是压缩菜单文字。 */
export function TopNav({ user, onLogout }: TopNavProps) {
  const pathname = usePathname() ?? "";
  const menus = user ? menusFor(user.role, user.menus) : [];
  return (
    <header className="qm-brand-header">
      <div className="qm-header-inner">
        <BrandMark />
        {user && menus.length > 0 ? (
          <nav aria-label="主菜单" className="qm-header-nav">
            <ul className="qm-header-menu">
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
        ) : null}
        {user ? (
          <div className="qm-header-user">
            <span className="qm-header-avatar" aria-hidden="true">
              {Array.from(user.name.trim())[0] ?? "栖"}
            </span>
            <span className="qm-header-identity" data-testid="topnav-user">
              <strong title={user.name}>{user.name}</strong>
              <span className="qm-header-role">{ROLE_LABELS[user.role] ?? user.role}</span>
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
