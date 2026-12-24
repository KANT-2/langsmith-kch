import { LoadingFrame } from "@/components/td/skeleton";
import { Loading as Skeleton } from "@/components/td/state";
export default function Loading() { return <LoadingFrame title="기록"><Skeleton>기록을 불러오고 있어요.</Skeleton></LoadingFrame>; }
