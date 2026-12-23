import { LoadingFrame } from "@/components/td/skeleton";
import { Loading as Skeleton } from "@/components/td/state";
export default function Loading() { return <LoadingFrame title="맡긴 일" back="/goals"><Skeleton>맡긴 일을 불러오고 있어요.</Skeleton></LoadingFrame>; }
