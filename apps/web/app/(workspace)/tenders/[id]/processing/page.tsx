import { Suspense } from "react";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { LiveProcessingView } from "@/features/processing/live-processing-view";

export default async function TenderProcessingPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return (
    <Suspense fallback={<PanelLoadingSkeleton rows={5} />}>
      <LiveProcessingView tenderId={id} />
    </Suspense>
  );
}
