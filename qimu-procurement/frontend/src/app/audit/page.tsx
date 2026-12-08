"use client";

import { AppShell } from "@/components/AppShell";
import { AuditView } from "@/features/audit/AuditView";

export default function AuditPage() {
  return <AppShell roles={["manager", "admin"]}>{() => <AuditView />}</AppShell>;
}
