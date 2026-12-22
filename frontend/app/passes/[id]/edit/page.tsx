import { EditPass } from "./edit-view";
export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <EditPass key={id} id={id} />;
}
