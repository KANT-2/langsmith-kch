"use client";
// 선택지 비교 (추가 기획 05). 선택지마다 계약서 조항이 있는지 보여 주고, 고른 것만 '확인한 선호'로 기억해요.
// 계약 해석이나 결정은 대신하지 않아요. 조항이 없으면 없다고 말해요.
import { useState } from "react";
import { Fold } from "@/components/td/flow";
import { errorMessage, wave } from "@/lib/api";
import type { Closing } from "@/lib/closing";
import { formatDate } from "@/lib/copy";
import type { Pass } from "@/lib/types";

const OPTIONS = [
  { key: "keep", label: "계속 이용하기", find: null, plain: "추가 비용 없이 지금 계약 그대로예요", goal: "continue_using" as const },
  { key: "pause", label: "휴회 조건 확인", find: /휴회|일시 ?정지|휴업/, goal: null },
  { key: "extend", label: "연장·이월 확인", find: /연장|이월/, goal: null },
  { key: "refund", label: "환불 알아보기", find: /환불|환급|해지/, goal: "want_to_end" as const },
];

export function PassOptions({ p, left, today, closing = null }: { p: Pass; left: number; today: string; closing?: Closing | null }) {
  const [pick, setPick] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [fail, setFail] = useState("");
  // 문 닫는 센터에는 휴회·연장을 권하지 않고, 닫은 뒤에는 계속 이용하기도 빼요.
  const closed = !!closing?.on && closing.on < today;
  const rows = OPTIONS.filter((o) => !closing || o.key === "refund" || (o.key === "keep" && !closed)).map((o) => {
    const c = o.find ? p.contract.clauses?.find((x) => o.find!.test(x.title)) ?? p.contract.clauses?.find((x) => o.find!.test(x.text)) : undefined;
    return { ...o, basis: closing && o.key === "keep" ? `${closing.on ? formatDate(closing.on) : "문 닫는 날"}까지만 쓸 수 있어요` : o.plain ?? (c ? `계약서 ‘${c.title}’ 조항이 있어요` : "계약서에서 찾지 못했어요 · 문의 필요"), missing: !o.plain && !c };
  });
  async function save() {
    const o = rows.find((x) => x.key === pick);
    if (!o || busy) return;
    setBusy(true); setMsg(""); setFail("");
    try {
      if (o.goal) { const cur = await wave.passPreference(p.pass_id); await wave.savePassGoal(p.pass_id, o.goal, cur.version); }
      await wave.addMemory({ scope: "pass", pass_id: p.pass_id, kind: "goal", content: `남은 ${left}회는 '${o.label}' 쪽으로 정했어요`, confirmed: true });
      setMsg(`‘${o.label}’로 기억했어요. 기억하는 것에서 지울 수 있어요.`);
    } catch (e) { setFail(errorMessage(e)); } finally { setBusy(false); }
  }
  return <Fold id="options" title={`남은 ${left}회, 어떻게 할까요?`} sub={closed ? "환불 알아보기" : closing ? "문 닫을 때까지 쓰기 · 환불 비교" : "계속 이용 · 휴회 · 연장 · 환불 비교"}>
    <div role="radiogroup" aria-label="남은 횟수 선택지">{rows.map((o) => <label key={o.key} className="rowlink" style={{ cursor: "pointer" }}>
      <input type="radio" name="pass-option" checked={pick === o.key} disabled={busy} onChange={() => setPick(o.key)} style={{ width: 20, height: 20 }} />
      <span className="t"><b>{o.label}</b><span style={o.missing ? { color: "var(--amber-ink)" } : undefined}>{o.basis}</span></span></label>)}</div>
    <button type="button" className="btn sec mt-12" disabled={!pick || busy} onClick={save}>{busy ? "기억하는 중…" : "이 선택 기억하기"}</button>
    <p className="help mt-8">고른 것만 확인한 선호로 기억해요. 센터에 대신 연락하거나 신청하지 않아요.</p>
    {msg && <p className="sub mt-8" role="status">{msg}</p>}{fail && <div className="td-err mt-8" role="alert">{fail}</div>}
  </Fold>;
}
