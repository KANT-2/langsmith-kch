// 붙여 넣은 공지는 스스로 출처를 증명하지 못해요. 사용자가 고른 출처만 서버에 보내고,
// "잘 모르겠어요"는 출처 없이 보내 서버가 출처 미확인으로 보류(HOLD)하게 해요.
export type NoticeSource = "official" | "sms" | "community" | "unknown";
export type SourceTrust = "official" | "sms" | "community";

export const NOTICE_SOURCES: { value: NoticeSource; label: string }[] = [
  { value: "official", label: "센터 공식 공지" },
  { value: "sms", label: "센터가 보낸 문자" },
  { value: "community", label: "커뮤니티·소문" },
  { value: "unknown", label: "잘 모르겠어요" },
];

export function sourceTrust(source: NoticeSource): SourceTrust | undefined {
  return source === "unknown" ? undefined : source;
}

export function noticePayload(pass_id: string, body: string, corrects_notice_id?: string, source_trust?: SourceTrust) {
  return { pass_id, body, channel: "manual" as const,
    ...(corrects_notice_id ? { corrects_notice_id } : {}),
    ...(source_trust ? { source_trust } : {}) };
}

export function sourceHint(source: NoticeSource | ""): string {
  if (source === "community" || source === "unknown") return "공식 확인 전이라 요청서를 만들지 않고 확인을 부탁드려요.";
  if (source) return "고른 출처를 판단 근거로 함께 기록해요.";
  return "공지를 어디서 받았는지 골라 주세요.";
}
