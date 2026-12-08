"use client";

import { AppShell } from "@/components/AppShell";
import { MyOrdersView } from "@/features/orders/MyOrdersView";

export default function MyOrdersPage() {
  return <AppShell roles={["buyer"]}>{() => <MyOrdersView />}</AppShell>;
}
