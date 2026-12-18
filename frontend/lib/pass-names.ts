// 이용권 API를 못 쓸 때 업체 표시 이름을 찾는 마지막 자리. 같은 연습용 이용권 자료(fixtures/pass_user_*.json)에서 찾습니다.
import a from "../fixtures/pass_user_a.json" with { type: "json" };
import b from "../fixtures/pass_user_b.json" with { type: "json" };
import c from "../fixtures/pass_user_c.json" with { type: "json" };
import d from "../fixtures/pass_user_d.json" with { type: "json" };

const PASSES = [a, b, c, d];
export function localBusinessName(passId: string): string | null {
  const p = PASSES.find((x) => x.pass_id === passId);
  return p ? [p.business.name, p.business.branch].filter(Boolean).join(" ") : null;
}
