import { HyperCoreMonitorView } from "@/features/performance/hypercore-monitor-view";

export default async function TenderPerformancePage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <HyperCoreMonitorView tenderId={id} />;
}
