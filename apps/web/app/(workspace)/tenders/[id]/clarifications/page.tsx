import { ClarificationsView } from "@/features/clarifications/clarifications-view";

export default async function TenderClarificationsPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <ClarificationsView tenderId={id} />;
}
