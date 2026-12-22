"use client";
// A2-1 촬영·문서 → A2-2 원문↔추출 항목 비교·확인·수정 → DONE(AI 관리 시작).
// - 모바일 카메라 직접 촬영(capture="environment")과 갤러리·파일 선택을 따로 둔다.
// - POST /api/passes/intake/uploads (초안만 만들고 원본은 저장 안 함, 외부 전송 전 동의 게이트)
// - 실제 OCR이 실행되지 않았으면 "실제 OCR 미실행/규칙 추출"로 정직하게 표시한다.
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { OcrCompare } from "@/components/ocr-compare";
import { ProductShell } from "@/components/product-shell";
import { RegisterDone } from "@/components/td/pass-form";
import { TdIcon } from "@/components/td/icon";
import { Chip, Guard, Hdr } from "@/components/td/ui";
import { ApiError, errorMessage, p0b, wave, type Intake, type OcrCapability } from "@/lib/api";
import { fieldLabel, formErrors, fromDraft, missingKeys, toPayload, type PassForm } from "@/lib/pass-form";
import { ocrStatusInfo, qualitySummary } from "@/lib/ocr-compare";
import type { Pass } from "@/lib/types";

const ACCEPT = "image/jpeg,image/png,image/webp,application/pdf,.jpg,.jpeg,.png,.webp,.pdf";

export default function UploadPass() {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState("");
  const [intake, setIntake] = useState<Intake | null>(null);
  const [f, setF] = useState<PassForm | null>(null);
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState<"" | "upload" | "save">("");
  const [error, setError] = useState("");
  const [done, setDone] = useState<Pass | null>(null);
  const [cap, setCap] = useState<OcrCapability | null>(null);
  const [consent, setConsent] = useState(false);
  const [inputKey, setInputKey] = useState(0);
  const lock = useRef(false);
  const previewRef = useRef("");

  useEffect(() => {
    const ac = new AbortController();
    p0b.capability(ac.signal).then((c) => { if (!ac.signal.aborted) setCap(c); }).catch(() => {});
    return () => ac.abort();
  }, []);

  useEffect(() => () => { if (previewRef.current) URL.revokeObjectURL(previewRef.current); }, []);

  async function job(kind: "upload" | "save", work: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true; setBusy(kind); setError("");
    try { await work(); } catch (e) {
      const detail = e instanceof ApiError && typeof e.data.detail === "string" && [400, 413, 415, 422, 428].includes(e.status) ? e.data.detail : "";
      setError(detail || errorMessage(e));
    } finally { lock.current = false; setBusy(""); }
  }

  const doorClosed = Boolean(cap?.external) && !consent;
  const makePreview = (next: File | null) => {
    if (previewRef.current) URL.revokeObjectURL(previewRef.current);
    previewRef.current = next && next.type.startsWith("image/") ? URL.createObjectURL(next) : "";
    setPreview(previewRef.current);
  };
  const pick = (next: File | null) => {
    makePreview(next); setFile(next); setError(""); setIntake(null); setF(null); setShow(false);
  };
  const reset = () => { makePreview(null); setFile(null); setIntake(null); setF(null); setShow(false); setError(""); setInputKey((k) => k + 1); };
  const upload = () => file && !doorClosed && job("upload", async () => {
    const r = await wave.upload(file, { consentExternal: consent });
    setIntake(r); setF(fromDraft(r.draft)); setShow(false);
  });
  const errors = f ? formErrors(f) : {};
  const save = () => { setShow(true); if (!intake || !f || Object.keys(errors).length) return; return job("save", async () => setDone(await wave.confirmIntake(intake.intake_id, toPayload(f)))); };

  if (done) return <ProductShell current="/passes" back="/passes" title="등록 완료 · AI 관리 시작"><RegisterDone passId={done.pass_id} title={`${done.business.name} ${done.contract.product_name}`} /></ProductShell>;

  if (intake && f) {
    const st = ocrStatusInfo(intake);
    const quality = qualitySummary(intake.quality);
    const warnings = Array.from(new Set([...(intake.warnings ?? []), ...(intake.quality_warnings ?? [])]));
    const uncertainCount = Object.values(intake.field_meta ?? {}).filter((m) => m.uncertain).length;
    return <ProductShell current="/passes" back="/register" title="읽은 내용 확인"
      cta={<button type="button" className="btn pri" disabled={!!busy} onClick={save}>{busy === "save" ? "저장하고 있어요…" : "확인했어요, 저장하고 AI 관리 시작"}</button>}>
      <Hdr face="E07" eyebrow={`자료 읽기 · ${intake.filename}`} title={<>원문과 읽은 값을<br />나란히 보고 고쳐 주세요</>} sub="맞지 않는 칸은 고쳐 주세요. 확인한 값만 저장하고, 고친 이력도 남겨요." sm />
      <div className="row mt-12" style={{ gap: 6, flexWrap: "wrap" }}>
        <Chip tone={st.tone}>{st.label}</Chip>
        {intake.missing_fields.length ? <Chip tone="amber">못 읽은 칸 {intake.missing_fields.length}개</Chip> : <Chip tone="forest">필수 칸 다 읽음</Chip>}
        {uncertainCount ? <Chip tone="amber">확인 필요 {uncertainCount}개</Chip> : null}
        {intake.page_count ? <Chip tone="line">{intake.page_count}쪽</Chip> : null}
      </div>
      {!(intake.ocr_measured ?? intake.ocr?.measured) ? <Guard tone="amber" icon="alert">{st.honest}</Guard> : null}
      {intake.missing_fields.length > 0 && <Guard tone="amber" icon="alert">못 읽은 칸: {intake.missing_fields.map(fieldLabel).join(" · ")}. 직접 채워 주세요.</Guard>}
      {warnings.map((w) => <Guard key={w} tone="amber" icon="alert">{w}</Guard>)}
      {quality.length > 0 && <p className="cap mt-8">사진 보정: {quality.join(" · ")}</p>}
      {intake.privacy?.masked ? <Guard tone="amber" icon="lock">개인정보 {intake.privacy.masked}곳을 가리고 저장했어요. 원본 파일은 남기지 않아요.</Guard> : null}
      {error && <div className="td-err mt-12" role="alert">{error}</div>}
      <OcrCompare intake={intake} f={f} setF={setF} errors={errors} show={show} missing={missingKeys(intake.missing_fields)} disabled={!!busy} />
      <div className="row mt-12" style={{ gap: 8, flexWrap: "wrap" }}>
        <button type="button" className="btn text" disabled={!!busy} onClick={reset}>다른 사진·파일로 다시 읽기</button>
        <Link className="btn text" href="/register/pass">직접 입력으로 바꾸기</Link>
      </div>
    </ProductShell>;
  }

  return <ProductShell current="/passes" back="/register" title="사진·문서로 등록"
    cta={<button type="button" className="btn pri" disabled={!file || !!busy || doorClosed} onClick={upload}>{busy === "upload" ? "읽고 있어요…" : doorClosed ? "외부 전송 동의가 필요해요" : "이 파일 읽기"}</button>}>
    <Hdr face="E06" eyebrow="이용권 · 촬영·사진·문서" title={<>계약서를<br />찍거나 골라 주세요</>} sub="읽은 값은 초안이에요. 저장 전에 원문과 대조해 꼭 확인해 주세요." sm />
    {error && <div className="td-err mt-12" role="alert">{error}</div>}
    <div className="field mt-16"><span className="lbl" id="doc-label">계약서 사진·PDF (10MB 이하)</span>
      <div className="ocr-pick-grid">
        {/* 모바일 카메라 직접 촬영: capture="environment" → 후면 카메라가 바로 열려요 */}
        <label className={`file-pick ${file ? "has" : ""}`} aria-disabled={!!busy}>
          <input key={`cam-${inputKey}`} id="doc-camera" type="file" accept="image/*" capture="environment" disabled={!!busy}
            aria-label="카메라로 계약서 촬영" onChange={(e) => pick(e.target.files?.[0] ?? null)} />
          <span className="fp-btn"><TdIcon name="camera" />카메라로 촬영</span>
          <span className="fp-name">휴대폰 후면 카메라로 바로 찍어요</span>
        </label>
        {/* 갤러리·파일 선택: 촬영 강제 없음 */}
        <label className={`file-pick ${file ? "has" : ""}`} aria-disabled={!!busy}>
          <input key={`gal-${inputKey}`} id="doc" type="file" accept={ACCEPT} disabled={!!busy}
            aria-label="갤러리나 파일에서 선택" onChange={(e) => pick(e.target.files?.[0] ?? null)} />
          <span className="fp-btn"><TdIcon name="clip" />갤러리·파일 선택</span>
          <span className="fp-name">{file ? `${file.name} · ${(file.size / 1024).toFixed(0)}KB` : "사진이나 PDF를 골라요"}</span>
        </label>
      </div>
      <p className="help">JPG·PNG·WEBP·PDF를 읽을 수 있어요. 사진은 방향(EXIF)을 바로잡고, 흐리거나 잘렸으면 다시 찍도록 알려 드려요.</p>
    </div>
    {preview && <div className="ocr-preview-wrap mt-12">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img className="ocr-preview" src={preview} alt="고른 사진 미리보기" />
      <p className="cap">사진이 흐리면 초점을 맞춰 다시 찍는 게 좋아요. 잘린 부분이 없는지도 봐 주세요.</p>
    </div>}
    {cap?.external ? <Guard tone="amber" icon="lock">
      <b>외부 AI로 원본 사진이 전송돼요.</b> 이 설정은 {cap.model ?? "OpenAI Vision"}로 사진 원본을 보내 글자를 읽어요(파일명·사용자 정보는 함께 보내지 않아요). 보내기 전에 동의가 필요해요.
      <label className="ocr-consent"><input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} disabled={!!busy} />
        <span>원본 사진을 외부 AI({cap.model ?? "OpenAI Vision"})로 보내 OCR 하는 것에 동의해요</span></label>
    </Guard> : cap ? <Guard icon="lock">
      {cap.parser === "rule"
        ? "지금은 실제 OCR 엔진이 설정되지 않아 PDF 글자층만 규칙으로 읽어요. 사진은 읽지 못해요(직접 입력으로 이어져요)."
        : `이 서버 안에서 처리하는 OCR(${cap.paddleocr.installed ? "PaddleOCR · 로컬" : cap.parser})을 써요. 외부로 보내지 않아요.`}
      {" "}개인정보는 ***로 가려 저장하고 원본 파일은 남기지 않아요.
    </Guard> : <Guard icon="lock">원본 파일은 서버에 남기지 않아요. 주민번호·계좌·전화번호는 가려서 저장해요.</Guard>}
  </ProductShell>;
}
