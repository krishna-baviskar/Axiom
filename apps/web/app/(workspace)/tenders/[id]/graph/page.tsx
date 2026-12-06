import { KnowledgeGraphView } from "@/features/graph/knowledge-graph-view";

export default async function TenderGraphPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <KnowledgeGraphView tenderId={id} />;
}
