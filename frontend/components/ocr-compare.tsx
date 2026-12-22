"use client";
// 계약서 확인: 원문을 보며 하나씩 짚는 화면(DocReader)과 읽은 값을 고치는 화면을 오가요.
// 칸의 상태는 네 가지: 읽은 내용(표시 없음) · 확인 필요 · 읽지 못했어요 · 내가 고침. 모두에게 해당하는 안내는 위에서 한 번만 말해요.
import { useId, useState, type ReactNode } from "react";
import { DocReader } from "@/components/doc-reader";
import { PassFields } from "@/components/td/pass-form";
import type { Intake } from "@/lib/api";
import { fromDraft, type PassForm } from "@/lib/pass-form";
import { COMMON_REASON, FORM_TO_FIELD, evidenceForPath, uncertainFormKeys, uncertainFormNotes } from "@/lib/ocr-compare";

type Errors = { [key in keyof PassForm]?: string };
export type ReadView = "source" | "fields";

export function OcrCompare({ intake, file, preview, f, setF, errors, show, missing, disabled, view, setView }: {
  intake: Intake; file: File | null; preview: string; f: PassForm; setF: (f: PassForm) => void; errors: Errors; show: boolean;
  missing: (keyof PassForm)[]; disabled?: boolean; view: ReadView; setView: (v: ReadView) => void;
}) {
  const tabs = useId();
  const [jump, setJump] = useState<{ path: string; n: number } | null>(null);
  const meta = Object.fromEntries(Object.entries(intake.field_meta ?? {}).filter(([, m]) => m.reason !== COMMON_REASON && m.reason !== "missing"));
  const unc = uncertainFormKeys(meta), notes = uncertainFormNotes(meta), evidence = intake.field_evidence ?? [];
  const read = fromDraft(intake.draft);
  const edited = (Object.keys(read) as (keyof PassForm)[]).filter((k) => f[k].replace(/,/g, "") !== read[k].replace(/,/g, ""));

  // 칸마다 원문 위치를 붙여요. 누르면 원문에서 그 문장으로 가요.
  const sources: { [key in keyof PassForm]?: ReactNode } = {};
  for (const [key, path] of Object.entries(FORM_TO_FIELD) as [keyof PassForm, string][]) {
    const ev = evidenceForPath(path, evidence);
    if (ev) sources[key] = <button type="button" className="src-link" onClick={() => { setJump((j) => ({ path, n: (j?.n ?? 0) + 1 })); setView("source"); }}>원문 {ev.page}쪽에서 보기</button>;
  }
  const edit = (key: keyof PassForm) => { setView("fields"); setTimeout(() => { const el = document.getElementById(`pf-${key}`); el?.scrollIntoView({ block: "center" }); el?.focus({ preventScroll: true }); }, 60); };

  return <div className="ocr-compare" data-view={view}>
    <div className="ocr-tabs" role="tablist" aria-label="계약서 원문과 읽은 값 전환"
      onKeyDown={(event) => {
        if (!["Home", "End", "ArrowLeft", "ArrowRight"].includes(event.key)) return;
        event.preventDefault();
        const source = event.key === "Home" || (event.key !== "End" && view === "fields");
        setView(source ? "source" : "fields");
        event.currentTarget.querySelectorAll("button")[source ? 0 : 1]?.focus();
      }}>
      <button type="button" role="tab" id={`${tabs}-t1`} aria-controls={`${tabs}-source`} tabIndex={view === "source" ? 0 : -1} aria-selected={view === "source"} onClick={() => setView("source")}>원문 보기</button>
      <button type="button" role="tab" id={`${tabs}-t2`} aria-controls={`${tabs}-fields`} tabIndex={view === "fields" ? 0 : -1} aria-selected={view === "fields"} onClick={() => setView("fields")}>읽은 값{unc.length + missing.filter((k) => !f[k]).length ? ` · 확인 ${unc.length + missing.filter((k) => !f[k]).length}` : ""}</button>
    </div>
    <section id={`${tabs}-source`} role="tabpanel" aria-labelledby={`${tabs}-t1`} hidden={view !== "source"}>
      <DocReader file={file} preview={preview} intake={intake} f={f} onEdit={edit} jump={jump} />
    </section>
    <section id={`${tabs}-fields`} role="tabpanel" aria-labelledby={`${tabs}-t2`} hidden={view !== "fields"}>
      <PassFields f={f} set={setF} errors={errors} show={show} missing={missing} disabled={disabled} uncertain={unc.filter((k) => !edited.includes(k))} edited={edited} notes={notes} sources={sources} />
    </section>
  </div>;
}
