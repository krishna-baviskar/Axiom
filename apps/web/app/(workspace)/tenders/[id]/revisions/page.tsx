import { TimeMachineView } from "@/features/revisions/time-machine-view";

export default async function TenderRevisionsPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <TimeMachineView tenderId={id} />;
}
