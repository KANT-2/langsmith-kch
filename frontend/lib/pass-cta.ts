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
