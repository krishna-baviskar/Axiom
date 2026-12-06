import { ZeroLossAuditorView } from "@/features/zero-loss/zero-loss-auditor-view";

export default async function TenderZeroLossPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <ZeroLossAuditorView tenderId={id} />;
}
