import { PassDetail } from "./pass-view";
export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <PassDetail key={id} id={id} />;
}
