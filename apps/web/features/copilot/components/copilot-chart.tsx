"use client";

import { MetricBarChart } from "@/components/charts/axiom-charts";

export function CopilotChart({
  title,
  series,
}: {
  title: string;
  series: Array<{ label: string; value: number; unit?: string }>;
}) {
  return (
    <MetricBarChart
      title={title}
      data={series.map((s) => ({
        label: s.label,
        value: Number(s.value || 0),
        unit: s.unit,
      }))}
    />
  );
}
