"use client";

import { useParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { PlanView } from "@/features/replenishment/PlanView";

export default function SupplierPlanPage() {
  const params = useParams<{ supplierId: string }>();
  return <AppShell roles={["buyer"]}>{() => <PlanView supplierId={params.supplierId} />}</AppShell>;
}
