import { EngineeringLabView } from "@/features/engineering/engineering-lab-view";

export default async function TenderEngineeringPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <EngineeringLabView tenderId={id} />;
}
