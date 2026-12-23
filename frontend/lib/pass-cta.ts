// 이용권 상세 맨 아래 버튼. 급한 말은 정말 남은 수업이 있고 폐업 판단이 살아 있을 때만 해요.
type Seen = { case_id: string; decision: string; classification?: { notice_type?: string } | null };

/** latest: 정정으로 바뀐 사건을 뺀 목록(오래된 것부터). closure: 폐업 소식을 받은 적이 있는지. */
export function passCta(latest: Seen[], closure: boolean, left: number | null): { caseId: string; label: string } | null {
  const open = latest.filter((c) => c.decision === "ACTION" && c.classification?.notice_type === "closure").at(-1);
  // 같은 공지를 다시 받으면 맨 끝이 '이미 알려드렸어요' 사건이라, 할 일이 있는 폐업 사건을 먼저 열어요.
  if (open && left !== 0) return { caseId: open.case_id, label: left ? `남은 ${left}회, 날리기 전에 확인하기` : "문 닫기 전에 꼭 확인하기" };
  const last = latest.at(-1);
  if (!last) return null;
  if (closure) return { caseId: last.case_id, label: "센터 소식 확인하기" };
  return latest.some((c) => c.decision === "HOLD") ? { caseId: last.case_id, label: "필요한 자료 보기" } : null;
}

/** 폐업 결과 화면의 요청서 버튼. 다음 할부 날짜가 남아 있으면 그 날짜가 진짜 마감이에요. 없는 마감은 지어내지 않아요. */
export function reviewCta(x: { waiting: number; closure: boolean; left?: number | null; nextBillingOn?: string | null; today: string }): string {
  if (x.closure && x.nextBillingOn && x.nextBillingOn >= x.today) {
    const [, m, d] = x.nextBillingOn.slice(0, 10).split("-").map(Number);
    return x.nextBillingOn.slice(0, 10) === x.today ? "오늘 할부 나가기 전에 확인하기" : `${m}월 ${d}일 할부 나가기 전에 확인하기`;
  }
  if (x.closure && x.left) return `남은 ${x.left}회, 날리기 전에 요청서 보기`;
  return `준비된 요청서 ${x.waiting}건 확인하기`;
}
