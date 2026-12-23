"use client";
// 요청서의 필수 빈칸을 채우는 칸. 다 채워야 승인할 수 있어요. 값 검사는 서버가 하고, 틀린 칸에 이유를 보여 줘요.
import { useState } from "react";
import { TextField } from "@/components/ui";
import { Needs } from "@/components/td/flow";
import { ApiError } from "@/lib/api";
import { fillable, infoHint, sampleValue, type ProvidedInfo } from "@/lib/draft-info";
import { missingLabel } from "@/lib/presentation";

export function DraftBlanks({ labels, busy, sample, onSave }: {
  labels: string[]; busy: boolean; sample: boolean; onSave: (items: ProvidedInfo[]) => Promise<unknown>;
}) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const open = labels.filter(fillable), blocked = labels.filter((x) => !fillable(x));
  const ready = open.every((x) => values[x]?.trim());
  async function save() {
    setErrors({});
    // 틀린 칸의 이유는 여기서, 다른 실패는 위쪽 안내에서 보여 줘요.
    const e = await onSave(open.map((label) => ({ label, value: values[label].trim() })));
    if (e instanceof ApiError && e.data.errors) setErrors(Object.fromEntries(e.data.errors.map((x) => [x.label, x.reason])));
  }
  return <section aria-label="채워야 할 것">
    <h3 className="lbl-s">채워야 할 것</h3>
    {blocked.length > 0 && <Needs items={blocked.map(missingLabel)} />}
    {open.length > 0 && <form className="sj" onSubmit={(e) => { e.preventDefault(); if (ready && !busy) save(); }}>
      <p className="cap">다 적으면 승인할 수 있어요.{sample && " 예제라서 실제 정보 대신 가상 값을 써도 돼요."}</p>
      {open.map((label) => <div className="mt-12" key={label}><TextField label={missingLabel(label)} value={values[label] ?? ""} error={errors[label]}
        placeholder={infoHint(label)} maxLength={100} autoComplete="off" disabled={busy}
        onChange={(e) => setValues((old) => ({ ...old, [label]: e.target.value }))} /></div>)}
      <div className="btn-row mt-12">
        {sample && <button type="button" className="btn sec" disabled={busy} onClick={() => setValues((old) => Object.fromEntries(open.map((x) => [x, (!errors[x] && old[x]?.trim()) || sampleValue(x)])))}>가상 값 넣기</button>}
        <button type="submit" className="btn pri" disabled={busy || !ready}>{busy ? "저장 중…" : "저장하기"}</button>
      </div>
    </form>}
  </section>;
}
