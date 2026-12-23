// 요청서의 필수 빈칸(카드 승인번호·연락처 등)을 채우는 도우미. 최종 검사는 서버(app/approval/info.py)가 해요.
import type { Draft } from "./types.ts";

/** 서버가 요청서에 함께 주는, 사용자가 채운 값. (생성된 types.ts에는 아직 없어요) */
export type ProvidedInfo = { label: string; value: string };
export const providedInfo = (draft: Draft): ProvidedInfo[] => (draft as Draft & { provided_info?: ProvidedInfo[] }).provided_info ?? [];

/** 근거 부족은 사용자가 적어서 채울 수 없어요. 서버의 규칙과 같은 낱말을 써요. */
const EVIDENCE = /근거|조항|조문|인용|법령|법률|약관|판례|규정|출처|참고\s*(?:문서|자료)|기준표|고시/;
export const fillable = (label: string) => !EVIDENCE.test(label);

/** 입력칸에 보여 줄 모양 안내. */
export function infoHint(label: string): string {
  if (/승인\s*번호/.test(label)) return "숫자 4~12자리";
  if (/카드\s*(?:번호|끝)/.test(label)) return "끝 4자리만";
  if (/연락처|전화|휴대\s*폰/.test(label)) return "010-0000-0000";
  if (/이메일/.test(label)) return "name@example.com";
  if (/일자|날짜|결제일|계약일|등록일|개시일|만료일|해지일|납부일/.test(label)) return "2026-12-19";
  if (/금액|결제액|이용료|할부금|잔액|원금|환급액|대금/.test(label)) return "300,000원";
  return "";
}

/** 예제 재생에서만 쓰는 가상 값. 실제 개인정보를 적지 않고도 승인까지 해 볼 수 있게 해요.
 *  날짜와 금액은 지어내면 요청 내용이 달라져서 비워 둬요. */
export function sampleValue(label: string): string {
  if (/승인\s*번호/.test(label)) return "12345678";
  if (/카드\s*(?:번호|끝)/.test(label)) return "0000";
  if (/연락처|전화|휴대\s*폰/.test(label)) return "010-0000-0000";
  if (/이메일/.test(label)) return "minji@example.com";
  if (infoHint(label)) return "";
  if (/카드사/.test(label)) return "떼돈카드 고객센터"; // "예시·가상"은 서버가 막는 말이에요
  if (/주소/.test(label)) return "서울 마포구 연남동";
  if (/부서|담당자/.test(label)) return "고객센터";
  if (/성명|이름|신청인/.test(label)) return "민지";
  if (/회원\s*번호/.test(label)) return "0001";
  return "";
}

/** 복사할 글: 본문 뒤에 사용자가 채운 값을 붙여요. 본문만 복사하면 적은 연락처가 빠져요. */
export function letterText(draft: Draft): string {
  const info = providedInfo(draft);
  return info.length ? `${draft.body}\n\n${info.map((x) => `${x.label}: ${x.value}`).join("\n")}` : draft.body;
}
