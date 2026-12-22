"use client";
// A2-1 사진·문서 → A2-2 읽은 값 확인 → DONE.
// POST /api/passes/intake/uploads (초안만 만들고 원본은 저장 안 함) → 사용자가 칸을 확인·수정 → POST /api/passes/intake/{id}/confirm.
import { useRef, useState } from "react";
import { ProductShell } from "@/components/product-shell";
import { PassFields, RegisterDone } from "@/components/td/pass-form";
import { TdIcon } from "@/components/td/icon";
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
    {(intake.clauses?.length ?? 0) > 0 && <p className="cap mt-8">문서에서 조항 {intake.clauses!.length}개{intake.page_count ? ` · ${intake.page_count}쪽` : ""}를 읽었어요. 쪽 번호는 저장한 원문으로 확인해요.</p>}
    {(intake.privacy?.masked ?? 0) > 0 && <Guard tone="amber" icon="lock">개인정보 {intake.privacy!.masked}곳을 가리고 저장했어요. 원본 파일은 남기지 않아요.</Guard>}
    {error && <div className="td-err mt-12" role="alert">{error}</div>}
    <PassFields f={f} set={setF} errors={errors} show={show} missing={missingKeys(intake.missing_fields)} disabled={!!busy} />
    <button type="button" className="btn text mt-12" disabled={!!busy} onClick={() => { setIntake(null); setF(null); setFile(null); }}>다른 파일로 다시 읽기</button>
  </ProductShell>;

  return <ProductShell current="/passes" back="/register" title="사진·문서로 등록"
    cta={<button type="button" className="btn pri" disabled={!file || !!busy} onClick={upload}>{busy === "upload" ? "읽고 있어요…" : "이 파일 읽기"}</button>}>
    <Hdr face="E06" eyebrow="이용권 · 사진·문서" title={<>계약서나 영수증을<br />골라 주세요</>} sub="읽은 값은 초안이에요. 저장 전에 꼭 확인해 주세요." sm />
    {error && <div className="td-err mt-12" role="alert">{error}</div>}
    <div className="field mt-16"><span className="lbl" id="doc-label">파일 (10MB 이하)</span>
      {/* 브라우저 기본 파일칸 대신 버튼 모양. input은 화면에서 숨기고 label로 눌러요 */}
      <label className={`file-pick ${file ? "has" : ""}`} aria-disabled={!!busy}>
        <input id="doc" type="file" accept={ACCEPT} disabled={!!busy} aria-labelledby="doc-label" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setError(""); }} />
        <span className="fp-btn"><TdIcon name="clip" />{file ? "다른 파일" : "파일 고르기"}</span>
        <span className="fp-name">{file ? `${file.name} · ${(file.size / 1024).toFixed(0)}KB` : "아직 고른 파일이 없어요"}</span>
      </label>
      <p className="help">JPG·PNG·WEBP·PDF를 읽을 수 있어요.</p></div>
    <Guard icon="lock">원본 파일은 서버에 남기지 않아요. 카드 번호·주민번호가 보이면 가리고 올려 주세요.</Guard>
  </ProductShell>;
}
