import { LoanDetail } from "./loan-view";
export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <LoanDetail key={id} id={id} />;
}
