// 없으면 위 폴더의 이용권 상세 대기 화면이 대신 떠서 제목이 달라 보여요.
import { LoadingFrame } from "@/components/td/skeleton";
import { Loading as Skeleton } from "@/components/td/state";
export default function Loading() { return <LoadingFrame title="이용권 정보 고치기" back="/passes"><Skeleton>이용권을 불러오고 있어요.</Skeleton></LoadingFrame>; }
