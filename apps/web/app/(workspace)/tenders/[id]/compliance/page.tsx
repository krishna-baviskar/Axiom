import { ComplianceCenterView } from "@/features/compliance/compliance-center-view";

export default async function TenderCompliancePage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <ComplianceCenterView tenderId={id} />;
}
