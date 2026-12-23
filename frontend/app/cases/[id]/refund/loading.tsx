import { LoadingFrame } from "@/components/td/skeleton";
import { Loading as Skeleton } from "@/components/td/state";
export default function Loading() { return <LoadingFrame title="환불 확인" back="/"><Skeleton>환불 확인을 불러오고 있어요.</Skeleton></LoadingFrame>; }
