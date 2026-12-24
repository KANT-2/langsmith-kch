import { LoadingFrame } from "@/components/td/skeleton";
import { Loading as Skeleton } from "@/components/td/state";
export default function Loading() { return <LoadingFrame title="받은 소식 넣기" back="/notices"><Skeleton>화면을 준비하고 있어요.</Skeleton></LoadingFrame>; }
