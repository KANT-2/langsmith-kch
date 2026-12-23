import { LoadingFrame } from "@/components/td/skeleton";
import { Loading as Skeleton } from "@/components/td/state";
export default function Loading() { return <LoadingFrame title="확인하는 중" back="/"><Skeleton>받은 소식을 불러오고 있어요.</Skeleton></LoadingFrame>; }
