import { RefundScreen } from "@/components/refund-screen";
export default async function RefundPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <RefundScreen key={id} id={id} />;
}
