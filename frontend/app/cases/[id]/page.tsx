import { CaseScreen } from "@/components/case-screen";
export default async function CasePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <CaseScreen key={id} id={id} />;
}
