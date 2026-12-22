import { GoalScreen } from "@/components/goal-screen";
export default async function GoalPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <GoalScreen key={id} id={id} />;
}
