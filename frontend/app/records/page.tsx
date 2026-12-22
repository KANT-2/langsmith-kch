// R1 처리 기록 (v1.5). 홈 브리핑의 "보류 중" · "조용히 지나감"은 ?f=HOLD · ?f=SILENT 로 들어와요.
import { RecordsView } from "@/components/td/records-view";

const OK = ["all", "ACTION", "HOLD", "SILENT", "notices", "outbox"] as const;
export default async function Records({ searchParams }: { searchParams: Promise<{ f?: string }> }) {
  const { f } = await searchParams;
  return <RecordsView initial={(OK as readonly string[]).includes(f ?? "") ? f as (typeof OK)[number] : "all"} />;
}
