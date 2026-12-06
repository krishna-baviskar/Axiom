import { PumpDetailView } from "@/features/pumps/pump-detail-view";

export default async function TenderPumpDetailPage({
  params,
}: {
  params: Promise<{ id: string; pumpId: string }>;
}) {
  const { id, pumpId } = await params;
  return <PumpDetailView tenderId={id} pumpId={pumpId} />;
}
