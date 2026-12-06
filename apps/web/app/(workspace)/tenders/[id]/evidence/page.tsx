import { Suspense } from "react";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { EvidenceExplorerView } from "@/features/evidence/evidence-explorer-view";

export default async function TenderEvidencePage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return (
    <Suspense fallback={<PanelLoadingSkeleton rows={6} />}>
      <EvidenceExplorerView tenderId={id} />
    </Suspense>
  );
}
