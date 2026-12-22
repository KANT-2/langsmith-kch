"use client";

import { useState } from "react";
import { Fold } from "@/components/td/flow";
import { Button, Sheet } from "@/components/ui";
import { request, type Goal } from "@/lib/api";
import { DateFieldUncontrolled, todayKst } from "@/components/ui/fields";

const labels = { read: "계약서와 기억 읽기", search: "근거 찾기", prepare: "요청서 초안 준비", track: "날짜와 입금 챙기기", notify: "알려 주기", retry: "실패하면 한 번 더 해 보기" };
type Scope = Record<keyof typeof labels, boolean> & {until:string|null};
type Extended = Goal & { limits?: Scope };

export function GoalControls({g, update}: {g:Extended; update:(next:Goal)=>void}) {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState<Record<string, unknown> | null>(null);
  if (["completed", "cancelled"].includes(g.status)) return null;
  const until = g.limits?.until;
  async function save() {
    if (!pending) return;
    setBusy(true);
    try {
      const next = await request<Goal>(`/api/goals/${encodeURIComponent(g.goal_id)}/limits`, { method: "PUT", body: JSON.stringify({ ...pending, version: g.version, confirmed: true }) });
      update(next); setMessage(next.status === "paused" ? "저장했어요. 지금은 멈춰 있어요." : "저장했어요.");
    } catch { setMessage("저장하지 못했어요. 새로고침 후 다시 시도해 주세요."); }
    finally { setBusy(false); setPending(null); }
  }
  return <Fold title="맡긴 범위" sub={until ? `${until.replaceAll("-", ".")}까지` : "언제까지, 어디까지 맡길지"}>
    <form key={g.version} onSubmit={(e) => {
      e.preventDefault();
      const form = new FormData(e.currentTarget);
      setMessage("");
      setPending({ ...Object.fromEntries(Object.keys(labels).map((k) => [k, form.has(k)])), until: form.get("until") || null });
    }}>
      <p className="sub">끈 일이 필요해지면 거기서 멈추고, 나머지는 계속해요. 다시 켜면 이어서 해요.</p>
      {(Object.keys(labels) as (keyof typeof labels)[]).map((k) => <label key={k} className="ck"><input type="checkbox" name={k} defaultChecked={g.limits?.[k] ?? true} /><span><b>{labels[k]}</b></span></label>)}
      <DateFieldUncontrolled id="gl-until" className="mt-12" label="언제까지 맡길까요? (선택)" name="until" optional defaultValue={until} min={todayKst()} help="이날이 지나면 모두 멈춰요. 이미 승인한 요청서는 그대로예요." />
      <button className="btn sec sm mt-12" disabled={busy}>맡긴 범위 저장하기</button>
      <p className="cap mt-8" role="status">{message}</p>
    </form>
    <div className="sj"><Sheet open={!!pending} title="이 범위로 바꿀까요?" onClose={() => { if (!busy) setPending(null); }}
      footer={<><Button variant="outline" disabled={busy} onClick={() => setPending(null)}>돌아가기</Button><Button disabled={busy} onClick={save}>{busy ? "저장 중…" : "바꾸기"}</Button></>}>
      {pending && <div className="td">{(Object.keys(labels) as (keyof typeof labels)[]).map((k) => <div className="kv" key={k}><span className="k">{labels[k]}</span><span className="v">{pending[k] ? "맡김" : "안 맡김"}</span></div>)}
        <div className="kv"><span className="k">맡기는 기간</span><span className="v">{pending.until ? `${String(pending.until).replaceAll("-", ".")}까지` : "정하지 않음"}</span></div></div>}
    </Sheet></div>
  </Fold>;
}
