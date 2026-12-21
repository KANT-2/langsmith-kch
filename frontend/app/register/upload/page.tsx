"use client";
// A2-1 사진·문서 → A2-2 읽은 값 확인 → DONE.
// POST /api/passes/intake/uploads (초안만 만들고 원본은 저장 안 함) → 사용자가 칸을 확인·수정 → POST /api/passes/intake/{id}/confirm.
import { useRef, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { PassFields, RegisterDone } from "@/components/td/pass-form";
import { Chip, Guard, Hdr } from "@/components/td/ui";
import { ApiError, errorMessage, wave, type Intake } from "@/lib/api";
import { fieldLabel, formErrors, fromDraft, missingKeys, toPayload, type PassForm } from "@/lib/pass-form";
import type { Pass } from "@/lib/types";

const ACCEPT = "image/jpeg,image/png,image/webp,application/pdf,.jpg,.jpeg,.png,.webp,.pdf";

export default function UploadPass() {
  const [file, setFile] = useState<File | null>(null);
  const [intake, setIntake] = useState<Intake | null>(null);
  const [f, setF] = useState<PassForm | null>(null);
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState<"" | "upload" | "save">("");
  const [error, setError] = useState("");
  const [done, setDone] = useState<Pass | null>(null);
  const lock = useRef(false);
  async function job(kind: "upload" | "save", work: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true; setBusy(kind); setError("");
    try { await work(); } catch (e) {
      const detail = e instanceof ApiError && typeof e.data.detail === "string" && (e.status === 422 || e.status === 400 || e.status === 413 || e.status === 415) ? e.data.detail : "";
      setError(detail || errorMessage(e));
    } finally { lock.current = false; setBusy(""); }
  }
  const upload = () => file && job("upload", async () => { const r = await wave.upload(file); setIntake(r); setF(fromDraft(r.draft)); setShow(false); });
  const errors = f ? formErrors(f) : {};
  const save = () => { setShow(true); if (!intake || !f || Object.keys(errors).length) return; return job("save", async () => setDone(await wave.confirmIntake(intake.intake_id, toPayload(f)))); };

  if (done) return <ProductShell current="/passes" back="/passes" title="등록 완료"><RegisterDone passId={done.pass_id} title={`${done.business.name} ${done.contract.product_name}`} /></ProductShell>;
  if (intake && f) return <ProductShell current="/passes" back="/register" title="읽은 내용 확인"
    cta={<button type="button" className="btn pri" disabled={!!busy} onClick={save}>{busy === "save" ? "저장하고 있어요…" : "확인했어요, 저장하기"}</button>}>
    <Hdr face="E07" eyebrow={`자료 읽기 · ${intake.filename}`} title={<>읽은 내용이<br />맞는지 봐 주세요</>} sub="맞지 않는 칸은 고쳐 주세요. 확인한 값만 저장해요." sm />
    <div className="row mt-12" style={{ gap: 6, flexWrap: "wrap" }}>
      <Chip tone="line">{intake.parser === "rule" || intake.parser === "rule_pdf" ? "규칙으로 읽음 (AI 키 없음)" : "문서 인식으로 읽음"}</Chip>
      {intake.missing_fields.length ? <Chip tone="amber">못 읽은 칸 {intake.missing_fields.length}개</Chip> : <Chip tone="forest">필수 칸 다 읽음</Chip>}
    </div>
    {intake.missing_fields.length > 0 && <Guard tone="amber" icon="alert">못 읽은 칸: {intake.missing_fields.map(fieldLabel).join(" · ")}. 직접 채워 주세요.</Guard>}
    {intake.warnings.map((w) => <Guard key={w} tone="amber" icon="alert">{w}</Guard>)}
    {!!intake.draft.contract?.clauses?.length && <div className="card tight mt-12">
      <p className="cap" style={{ fontWeight: 700 }}>읽은 계약 규정 · 원문 그대로 저장해요</p>
      {intake.draft.contract.clauses.map((c) => <p key={c.clause_id} className="p mt-8"><Chip tone="line" sm>{c.title}</Chip> {c.text}</p>)}
      <p className="help mt-8">소식이 오면 이 규정을 근거로 판단해요. 틀린 문장이 있으면 저장 뒤 고쳐 주세요.</p>
    </div>}
    {error && <div className="td-err mt-12" role="alert">{error}</div>}
    <PassFields f={f} set={setF} errors={errors} show={show} missing={missingKeys(intake.missing_fields)} disabled={!!busy} />
    <button type="button" className="btn text mt-12" disabled={!!busy} onClick={() => { setIntake(null); setF(null); setFile(null); }}>다른 파일로 다시 읽기</button>
  </ProductShell>;

  return <ProductShell current="/passes" back="/register" title="사진·문서로 등록"
    cta={<button type="button" className="btn pri" disabled={!file || !!busy} onClick={upload}>{busy === "upload" ? "읽고 있어요…" : "이 파일 읽기"}</button>}>
    <Hdr face="E06" eyebrow="이용권 · 사진·문서" title={<>계약서나 영수증을<br />골라 주세요</>} sub="읽은 값은 초안이에요. 저장 전에 꼭 확인해 주세요." sm />
    {error && <div className="td-err mt-12" role="alert">{error}</div>}
    <div className="field mt-16"><label htmlFor="doc">파일 (10MB 이하)</label>
      <input id="doc" type="file" className="inp" accept={ACCEPT} disabled={!!busy} style={{ paddingTop: 14 }} onChange={(e) => { setFile(e.target.files?.[0] ?? null); setError(""); }} />
      <p className="help">{file ? `${file.name} · ${(file.size / 1024).toFixed(0)}KB` : "JPG·PNG·WEBP·PDF를 읽을 수 있어요."}</p></div>
    <Guard icon="lock">원본 파일은 서버에 남기지 않아요. 카드 번호·주민번호가 보이면 가리고 올려 주세요.</Guard>
  </ProductShell>;
}
