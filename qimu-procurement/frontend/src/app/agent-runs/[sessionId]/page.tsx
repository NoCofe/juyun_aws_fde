"use client";

import { useParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { AgentRunDetailView } from "@/features/agent-runs/AgentRunDetailView";

export default function AgentRunDetailPage() {
  const params = useParams<{ sessionId: string }>();
  return (
    <AppShell roles={["admin", "manager", "buyer"]}>
      {(user) => (
        <AgentRunDetailView sessionId={decodeURIComponent(params.sessionId)} role={user.role} />
      )}
    </AppShell>
  );
}
