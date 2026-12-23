import { LoadingFrame } from "@/components/td/skeleton";
import { Loading as Skeleton } from "@/components/td/state";
export default function Loading() { return <LoadingFrame title="빌려준 돈" back="/passes"><Skeleton>빌려준 돈을 불러오고 있어요.</Skeleton></LoadingFrame>; }
