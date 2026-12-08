"use client";

import { useParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { ApprovalDetailView } from "@/features/approvals/ApprovalDetailView";

export default function ApprovalDetailPage() {
  const params = useParams<{ poNo: string }>();
  return (
    <AppShell roles={["manager"]}>
      {() => <ApprovalDetailView poNo={decodeURIComponent(params.poNo)} />}
    </AppShell>
  );
}
