import { ExportCenterView } from "@/features/export/export-center-view";

export default async function TenderExportPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <ExportCenterView tenderId={id} />;
}
