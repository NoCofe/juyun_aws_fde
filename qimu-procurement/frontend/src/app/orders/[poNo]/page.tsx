"use client";

import { useParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { OrderDetailView } from "@/features/orders/OrderDetailView";

export default function OrderDetailPage() {
  const params = useParams<{ poNo: string }>();
  return (
    <AppShell roles={["buyer"]}>
      {(user) => <OrderDetailView poNo={decodeURIComponent(params.poNo)} user={user} />}
    </AppShell>
  );
}
