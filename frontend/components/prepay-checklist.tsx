"use client";
// 02-08 선결제 전 체크리스트 — 결제 전에 확인할 항목을 질문과 이유로 보여 준다. GET /api/prepay/checklist.
// 계약 조건을 판단하거나 결제를 권하지 않고, 물어볼 질문만 챙겨요.
import { useEffect, useState } from "react";
import { Fold } from "@/components/td/flow";
import { p0b } from "@/lib/api";

type Item = { id: string; required: boolean; question: string; why: string };
type List = { count: number; items: Item[]; note: string };

function useChecklist(price?: number) {
  const [d, setD] = useState<List | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const ac = new AbortController();
    p0b.prepayChecklist(price ? { price } : {}, ac.signal).then(setD).catch(() => { if (!ac.signal.aborted) setFailed(true); });
    return () => ac.abort();
  }, [price]);
  return { d, failed };
}

export function PrepayChecklist({ price }: { price?: number }) {
  const { d } = useChecklist(price);
  if (!d) return null;
  return <Fold title={`결제 전에 확인할 것 ${d.count}가지`}>
    {d.items.map((i) => <div className="ev" key={i.id}><b>{i.question}</b>{!i.required && <span className="cap"> 있으면 좋아요</span>}<p className="sub">{i.why}</p></div>)}
    <p className="cap mt-8">{d.note}</p>
  </Fold>;
}

/** 계약 전 검토: 확인한 것과 물어볼 질문을 나눠 봐요. 체크는 이 화면에서만 쓰고 서버에 보내지 않아요. */
export function PrepayReview({ onNext }: { onNext: () => void }) {
  const { d, failed } = useChecklist();
  const [known, setKnown] = useState<string[]>([]);
  if (failed) return <div className="td-err mt-12" role="alert">질문 목록을 불러오지 못했어요. 바로 이용권을 적을 수도 있어요.<button type="button" className="btn sec sm mt-12" onClick={onNext}>이용권 적기</button></div>;
  if (!d) return <p className="sub" role="status">물어볼 질문을 모으고 있어요.</p>;
  const ask = d.items.filter((i) => !known.includes(i.id));
  function save() {
    const url = URL.createObjectURL(new Blob([`계약 전에 가게에 물어볼 질문\n\n${ask.map((i, n) => `${n + 1}. ${i.question}\n   이유: ${i.why}`).join("\n\n")}\n`], { type: "text/plain;charset=utf-8" }));
    const a = document.createElement("a"); a.href = url; a.download = "계약전_물어볼_질문.txt"; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <>
    <h2 className="lbl-s">이미 확인한 것은 눌러 주세요</h2>
    {d.items.map((i) => { const on = known.includes(i.id); return <label className="ck" key={i.id}><input type="checkbox" checked={on} onChange={() => setKnown(on ? known.filter((x) => x !== i.id) : [...known, i.id])} />
      <span><b>{i.question}</b><small>{i.why}</small></span></label>; })}
    <p className="cap mt-12">{d.note}</p>
    <p className="lbl-s" role="status">{ask.length ? `물어볼 질문 ${ask.length}개가 남았어요` : "다 확인했어요"}</p>
    <button type="button" className="btn sec" disabled={!ask.length} onClick={save}>질문 목록 저장하기</button>
    <button type="button" className="btn pri mt-8" onClick={onNext}>확인하고 등록</button>
  </>;
}
