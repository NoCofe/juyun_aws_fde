"use client";

import { AppShell } from "@/components/AppShell";
import { OverviewView } from "@/features/replenishment/OverviewView";

export default function ReplenishmentPage() {
  return <AppShell roles={["buyer"]}>{() => <OverviewView />}</AppShell>;
}
