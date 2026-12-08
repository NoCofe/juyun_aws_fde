"use client";

import { AppShell } from "@/components/AppShell";
import { AssistantView } from "@/features/assistant/AssistantView";

export default function AssistantPage() {
  return (
    <AppShell roles={["buyer", "manager"]}>
      {(user) => (
        <AssistantView key={user.user_id} role={user.role === "manager" ? "manager" : "buyer"} />
      )}
    </AppShell>
  );
}
