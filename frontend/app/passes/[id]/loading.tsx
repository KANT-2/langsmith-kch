import { CtaSkeleton, LoadingFrame, PassSkeleton } from "@/components/td/skeleton";
export default function Loading() { return <LoadingFrame title="이용권 상세" back="/passes" cta={<CtaSkeleton />}><PassSkeleton /></LoadingFrame>; }
