"use client";
// 등록된 이용권의 OCR 기록: 엔진 상태(실제 OCR 여부)·품질·수정 이력·보존 원문/좌표.
// GET /api/passes/{id}/ocr-record (원문은 서버에서 이미 마스킹된 것만 온다).
import { useEffect, useState } from "react";
import { p0b, type OcrRecord } from "@/lib/api";
import { Fold } from "@/components/td/flow";
import { Chip } from "@/components/td/ui";
import { FIELD_TITLE, ocrStatusInfo, qualitySummary } from "@/lib/ocr-compare";

const showVal = (v: unknown) => (v === null || v === undefined || v === "" ? "비어 있음" : String(v));
const fmtAt = (iso?: string) => { try { return iso ? new Date(iso).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" }) : ""; } catch { return iso ?? ""; } };

export function OcrRecordPanel({ passId }: { passId: string }) {
  const [rec, setRec] = useState<OcrRecord | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const ac = new AbortController();
    p0b.ocrRecord(passId, ac.signal).then((r) => { if (!ac.signal.aborted) setRec(r); }).catch(() => setRec(null));
    return () => ac.abort();
  }, [passId]);
  if (!rec || !rec.has_record) return null;
  const st = ocrStatusInfo({ ocr_status: rec.ocr?.status, ocr_engine: rec.ocr?.engine, ocr_measured: rec.ocr?.measured, ocr: rec.ocr as never });
  const quality = qualitySummary(rec.quality);
  const edits = rec.edits ?? [];
  return <Fold title="계약서 읽기 기록" sub={edits.length ? `고친 값 ${edits.length}건` : undefined}>
    <div className="row between" style={{ gap: 8, flexWrap: "wrap" }}>
      <Chip tone={st.tone} sm>{st.label}</Chip>
    </div>
    <p className="cap mt-8">{st.honest}</p>
    {rec.page_count ? <p className="cap mt-4">{rec.page_count}쪽 · 좌표 있는 줄 {rec.pages.reduce((n, p) => n + (p.lines?.filter((l) => l.bbox).length ?? 0), 0)}개 · 조항 {rec.clauses.length}개</p> : null}
    {quality.length > 0 ? <p className="cap mt-4">사진 보정: {quality.join(" · ")}</p> : null}
    {rec.privacy && rec.privacy.masked ? <p className="cap mt-4">개인정보는 가린 뒤 저장했어요.</p> : null}

    <div className="mt-12">
      <p className="cap" style={{ fontWeight: 700 }}>수정 이력 {edits.length}건</p>
      {edits.length === 0
        ? <p className="cap">추출된 값을 사용자가 고친 기록은 없어요.</p>
        : <ul className="ocr-edits">{edits.map((e, i) => <li key={`${e.field}-${i}`}>
          <b>{FIELD_TITLE[e.field] ?? e.field}</b>
          <span className="cap"> {showVal(e.before)} → <b>{showVal(e.after)}</b></span>
          <span className="cap"> · {e.via === "pass_patch" ? "등록 후 수정" : "초안 확인 때 수정"}{e.at ? ` · ${fmtAt(e.at)}` : ""}</span>
        </li>)}</ul>}
    </div>

    <button type="button" className="btn text mt-8" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
      {open ? "계약서 원문·좌표 접기" : "계약서 원문·좌표 보기"}
    </button>
    {open ? <div className="mt-8">
      {(rec.pages ?? []).map((page) => <article className="ocr-page" key={page.page}>
        <div className="ocr-page-h"><b>{page.page}쪽</b>
          <span>{page.ocr_status === "recognized" ? "실제 OCR" : page.ocr_status === "text_layer" ? "PDF 글자층" : "글자 없음"}</span>
          {page.width && page.height ? <span>{page.width}×{page.height}</span> : null}
          <span>{(page.lines ?? []).length}줄</span>
        </div>
        <pre className="ocr-text">{page.text}</pre>
      </article>)}
      {rec.clauses.filter((c) => c.bbox).length > 0 ? <p className="cap mt-8">조항 좌표: {rec.clauses.filter((c) => c.bbox).map((c) => `${c.title} (${c.bbox!.map((v) => Math.round(v)).join(", ")})`).join(" · ")}</p> : null}
    </div> : null}
  </Fold>;
}
