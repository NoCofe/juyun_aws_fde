"use client";

import { AppShell } from "@/components/AppShell";
import { SimulationView } from "@/features/simulation/SimulationView";

export default function SimulationPage() {
  return <AppShell roles={["admin"]}>{() => <SimulationView />}</AppShell>;
}
