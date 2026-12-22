"use client";
// 계약서 원문 ↔ 추출 항목 나란히 비교 (데스크톱 2단 · 모바일 전환 탭).
// 불확실 필드(누락·저신뢰·규칙 추출)를 오른쪽 폼에서 강조하고, 왼쪽 원문에서 해당 문자 범위와
// 좌표(bbox)를 강조해 대조할 수 있게 한다.
import { useState } from "react";
import { PassFields } from "@/components/td/pass-form";
import type { Intake } from "@/lib/api";
import type { PassForm } from "@/lib/pass-form";
import {
  evidenceForPath, FIELD_TITLE, FORM_TO_FIELD, ocrStatusInfo, percentBox, splitHighlight,
  uncertainFormKeys, uncertainFormNotes, uncertainSummary, type FieldEvidence,
} from "@/lib/ocr-compare";
import { Chip } from "@/components/td/ui";

type Errors = { [key in keyof PassForm]?: string };

function Highlighted({ text, ev }: { text: string; ev: FieldEvidence | null }) {
  if (!ev) return <>{text}</>;
  const { before, hit, after } = splitHighlight(text, ev.char_start, ev.char_end);
  if (!hit) return <>{text}</>;
  return <>{before}<mark className="ocr-hit">{hit}</mark>{after}</>;
}

export function OcrCompare({ intake, f, setF, errors, show, missing, disabled }: {
  intake: Intake; f: PassForm; setF: (f: PassForm) => void; errors: Errors; show: boolean;
  missing: (keyof PassForm)[]; disabled?: boolean;
}) {
  const [activePath, setActivePath] = useState<string | null>(null);
  const [view, setView] = useState<"source" | "fields">("fields");
  const status = ocrStatusInfo(intake);
  const meta = intake.field_meta ?? null;
  const summary = uncertainSummary(meta);
  const unc = uncertainFormKeys(meta);
  const notes = uncertainFormNotes(meta);
  const pages = intake.pages ?? [];
  const clauses = intake.clauses ?? [];
  const evidence = intake.field_evidence ?? [];
  const activeEv = evidenceForPath(activePath ?? undefined, evidence);
  const activeMeta = activePath ? meta?.[activePath] : null;
  const activeLabel = activePath ? FIELD_TITLE[activePath] ?? activePath : null;

  const pick = (path: string) => setActivePath((cur) => (cur === path ? null : path));

  return <div className="ocr-compare" data-view={view}>
    <div className="ocr-tabs" role="tablist" aria-label="계약서 원문과 추출 항목 전환">
      <button type="button" role="tab" aria-selected={view === "source"} onClick={() => setView("source")}>계약서 원문</button>
      <button type="button" role="tab" aria-selected={view === "fields"} onClick={() => setView("fields")}>추출 항목{summary.length ? ` · 확인 ${summary.length}` : ""}</button>
    </div>
    <div className="ocr-grid">
      <section className="ocr-col ocr-source" aria-label="계약서 원문">
        <div className="ocr-col-h">
          <h3>계약서 원문</h3>
          <Chip tone={status.tone} sm>{status.label}</Chip>
        </div>
        <p className="cap">{status.honest}</p>
        {intake.privacy?.masked ? <p className="cap ocr-masked-note">개인정보(주민번호·전화·계좌 등)는 <b>***</b>로 가린 뒤 보여요. 원본 파일은 저장하지 않아요.</p> : null}
        {pages.length === 0
          ? <p className="td-empty">보존된 원문 텍스트가 없어요. 직접 입력하거나 다시 읽어 주세요.</p>
          : pages.map((page) => {
            const showMap = Boolean(page.width && page.height && (page.lines?.length ?? 0) > 0);
            const lowLines = (page.lines ?? []).filter((l) => typeof l.confidence === "number" && l.confidence < 0.75).length;
            const evHere = activeEv && activeEv.page === page.page ? activeEv : null;
            return <article className="ocr-page" key={`${page.page}-${page.source ?? ""}`} data-page={page.page}>
              <div className="ocr-page-h">
                <b>{page.page}쪽</b>
                <span>{page.ocr_status === "recognized" ? "실제 OCR" : page.ocr_status === "text_layer" ? "PDF 글자층" : page.ocr_status === "failed" ? "인식 실패" : "글자 없음"}</span>
                {page.width && page.height ? <span>{page.width}×{page.height}</span> : null}
                {lowLines > 0 ? <span className="ocr-low">신뢰 낮은 줄 {lowLines}개</span> : null}
              </div>
              {showMap ? <div className="ocr-boxmap" style={{ aspectRatio: `${page.width} / ${page.height}` }} aria-label={`${page.page}쪽 원문 영역 좌표`}>
                {(page.lines ?? []).map((ln, i) => {
                  const st = percentBox(ln.bbox, page.width, page.height);
                  const low = typeof ln.confidence === "number" && ln.confidence < 0.75;
                  return st ? <span key={i} className={`ocr-box ${low ? "low" : ""}`} style={st} title={`${ln.text}${typeof ln.confidence === "number" ? ` (${ln.confidence})` : ""}`} /> : null;
                })}
                {evHere?.bbox ? <span className="ocr-box active" style={percentBox(evHere.bbox, page.width, page.height) ?? undefined} title="선택한 필드 위치" /> : null}
              </div> : null}
              <pre className="ocr-text"><Highlighted text={page.text} ev={evHere} /></pre>
            </article>;
          })}
        {clauses.length > 0 ? <div className="ocr-clauses">
          <p className="cap"><b>조항 {clauses.length}개</b>{intake.page_count ? ` · ${intake.page_count}쪽 문서` : ""}</p>
          <ul>{clauses.map((c) => <li key={c.clause_id}>
            <div className="ocr-clause-h"><b>{c.title}</b><span className="cap">{c.page_known && c.page != null ? `${c.page}쪽` : "쪽 미상"}{c.bbox ? ` · 영역 (${c.bbox.map((v) => Math.round(v)).join(", ")})` : " · 좌표 없음"}</span></div>
            <p className="cap">{c.text}</p>
          </li>)}</ul>
        </div> : null}
      </section>

      <section className="ocr-col ocr-fields" aria-label="추출 항목">
        <div className="ocr-col-h">
          <h3>추출 항목</h3>
          {summary.length > 0 ? <Chip tone="amber" sm>확인 필요 {summary.length}개</Chip> : <Chip tone="forest" sm>확인 필요 없음</Chip>}
        </div>
        {activeLabel ? <p className="cap ocr-active-note">왼쪽에서 <b>{activeLabel}</b> 위치를 강조하고 있어요{activeMeta?.confidence != null ? ` · 신뢰도 ${activeMeta.confidence}` : ""}.
          {activeEv ? ` ${activeEv.page}쪽 문자 ${activeEv.char_start}–${activeEv.char_end}` : " 원문에서 위치를 찾지 못했어요."}</p> : <p className="cap">칸을 누르면 계약서 원문에서 해당 부분을 표시해요.</p>}
        {summary.length > 0 ? <div className="ocr-uncertain-list" aria-label="확인 필요한 항목">
          {summary.map((s) => <button key={s.path} type="button" className={`ocr-uncertain-item ${activePath === s.path ? "on" : ""}`} onClick={() => { pick(s.path); setView("fields"); }}>
            <b>{s.label}</b><span>{s.note}</span>
          </button>)}
        </div> : null}
        <PassFields f={f} set={setF} errors={errors} show={show} missing={missing} disabled={disabled}
          uncertain={unc} notes={notes}
          onFocusField={(key) => { const path = FORM_TO_FIELD[key]; if (path && meta?.[path]) setActivePath(path); }} />
      </section>
    </div>
  </div>;
}
