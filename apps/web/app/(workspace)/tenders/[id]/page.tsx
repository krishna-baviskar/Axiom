import { TenderOverviewView } from "@/features/tenders/tender-overview-view";

export default async function TenderOverviewPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <TenderOverviewView tenderId={id} />;
}
