"use client";

import { AppShell } from "@/components/AppShell";
import { AgentRunsView } from "@/features/agent-runs/AgentRunsView";

export default function AgentRunsPage() {
  return <AppShell roles={["admin", "manager", "buyer"]}>{() => <AgentRunsView />}</AppShell>;
}
