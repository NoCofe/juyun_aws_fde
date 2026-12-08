"use client";

import { AppShell } from "@/components/AppShell";
import { PendingApprovalsView } from "@/features/approvals/PendingApprovalsView";

export default function ApprovalsPage() {
  return <AppShell roles={["manager"]}>{() => <PendingApprovalsView />}</AppShell>;
}
