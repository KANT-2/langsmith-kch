// 첫 만남(대화형 온보딩) 도우미. 이름을 말한 문장에서 이름만 골라요. 확실하지 않으면 그대로 되물어요.
export const FIRST_KEY = "td.first-meet.skipped";
export function firstMeetDone(): boolean { try { return window.localStorage.getItem(FIRST_KEY) === "1"; } catch { return false; } }
export function finishFirstMeet() { try { window.localStorage.setItem(FIRST_KEY, "1"); } catch { /* 저장소가 막혀도 이번 화면에서는 닫혀요 */ } }
export function forgetFirstMeet() { try { window.localStorage.removeItem(FIRST_KEY); } catch { /* 없으면 그대로 */ } }

const TAIL = /(이?라고\s*(편하게\s*)?(불러|해)\s*(줘|주세요|줄래|주면\s*돼)(요)?|(으로|로)\s*(불러|해)\s*(줘|주세요)(요)?|(이에요|예요|입니다|이야|야|이요|요))$/;
/** "제 이름은 민지예요" → "민지". 20자가 넘거나 비면 null. */
export function pickName(raw: string): string | null {
  let s = raw.trim().replace(/["'“”‘’.!?~]+/g, "").replace(/\s+/g, " ").trim();
  s = s.replace(/^(안녕(하세요)?|음|어|네|응)[\s,]+/, "").replace(/^((제|내|저의|나의)\s*이름은|저는|나는|난|전)\s+/, "");
  const cut = s.replace(TAIL, "").trim();
  s = (cut || s).replace(/님$/, "").trim();
  return s && s.length <= 20 ? s : null;
}

export type FirstIntent = "pass" | "loan" | "notice" | "look" | "ask";
/** 첫 질문의 답이 어느 등록으로 이어지는지. 모르면 "ask"로 두고 대화로 넘겨요. */
export function firstIntent(raw: string): FirstIntent {
  const s = raw.replace(/\s+/g, "");
  if (/둘러|구경|나중|다음에|괜찮|없어/.test(s)) return "look";
  if (/알려줘|알려주|언제|얼마|몇번|몇회|뭐가|뭘|어때|어떻게|\?/.test(s)) return "ask"; // 묻는 말은 등록이 아니라 대화로
  if (/공지|문(을|도)?닫|폐업|휴업|문자왔|소식/.test(s)) return "notice";
  if (/빌려|빌린|꿔|갚|차용/.test(s)) return "loan";
  if (/이용권|회원권|헬스|필라테스|요가|수업|선결제|회권|개월권|학원|PT/i.test(s)) return "pass";
  return "ask";
}

/** 이름을 묻는 동안 급한 일부터 말했을 때. 이름으로 오해하지 않도록 뚜렷한 말만 골라요. 아니면 null(이름으로 봐요). */
export function urgentIntent(raw: string): FirstIntent | null {
  const s = raw.replace(/\s+/g, "");
  if (/문(을|도)?닫(는대|는데|는다|았|혔)|(폐업|휴업)(한대|한다|했|이래)|(문자|공지)(가|를)?(왔|받았)/.test(s)) return "notice";
  if (/얼마|언제|몇번|몇회|어떡|어떻게|알려줘|알려주/.test(s) && /이용권|회원권|할부|환불|돈|만료|수업|센터|알림|챙길|남았/.test(s)) return "ask";
  if (/(빌려|꿔)(줬|주었|준)/.test(s)) return "loan";
  return null;
}
