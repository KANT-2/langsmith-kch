// 받은 공지의 출처 선택 → POST /api/notices 본문 계약.
// 서버 정책(유지): channel="manual"에 source_trust가 없으면 커뮤니티 출처로 보고 HOLD(missing_notice_source).
// 운영(PRODUCTION_MODE)에서는 수동 입력 공지의 source_trust 자기 선언을 쓰지 않고 커뮤니티로 본다.
// 그래서 화면은 사용자가 고른 출처만 그대로 전달하고, 고르지 않았으면 아무것도 보내지 않는다(기본 = 보류).
export type NoticeSourceTrust = "official" | "sms" | "community";
export type NoticeSourceChoice = "unknown" | NoticeSourceTrust;

export type NoticeSourceOption = { value: NoticeSourceChoice; label: string; description: string };

export const NOTICE_SOURCE_OPTIONS: NoticeSourceOption[] = [
  { value: "unknown", label: "잘 모르겠어요 · 확인 전", description: "출처가 확인되기 전에는 판단하지 않고 보류해요" },
  { value: "official", label: "센터 공식 안내", description: "센터 공식 앱·홈페이지·공식 문자에 직접 올라온 원문" },
  { value: "sms", label: "공유받은 문자", description: "센터가 보낸 문자를 캡처하거나 전달받은 글" },
  { value: "community", label: "커뮤니티·단톡방 글", description: "공식 공지 없이 커뮤니티에 올라온 이야기" },
];

/** 화면 선택 → /api/notices 본문. unknown이면 source_trust를 보내지 않아 서버 HOLD 정책과 맞춘다. */
export function noticeSourcePayload(choice: NoticeSourceChoice): { channel: "manual"; source_trust?: NoticeSourceTrust } {
  return choice === "unknown" ? { channel: "manual" } : { channel: "manual", source_trust: choice };
}

/** 서버가 422 source_trust 오류를 내면 안 되도록 허용된 값만 쓴다. */
export function isNoticeSourceTrust(v: string): v is NoticeSourceTrust {
  return v === "official" || v === "sms" || v === "community";
}
