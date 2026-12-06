import { PumpExplorerView } from "@/features/pumps/pump-explorer-view";

export default async function TenderPumpsPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <PumpExplorerView tenderId={id} />;
}
