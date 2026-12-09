"use client";

import { useParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { AgentRunByPoView } from "@/features/agent-runs/AgentRunDetailView";

export default function AgentRunByPoPage() {
  const params = useParams<{ poNo: string }>();
  return (
    <AppShell roles={["admin", "manager", "buyer"]}>
      {(user) => <AgentRunByPoView poNo={decodeURIComponent(params.poNo)} role={user.role} />}
    </AppShell>
  );
}
