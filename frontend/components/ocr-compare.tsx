"use client";
// 계약서 원문 ↔ 추출 항목 나란히 비교 (데스크톱 2단 · 모바일 전환 탭).
// 불확실 필드(누락·저신뢰·규칙 추출)를 오른쪽 폼에서 강조하고, 왼쪽 원문에서 해당 문자 범위와
// 좌표(bbox)를 강조해 대조할 수 있게 한다.
import { useId, useState, type ReactNode } from "react";
import { PassFields } from "@/components/td/pass-form";
import type { Intake } from "@/lib/api";
import type { PassForm } from "@/lib/pass-form";
import {
  evidenceForPath, FORM_TO_FIELD, percentBox, splitHighlight,
  uncertainFormKeys, uncertainFormNotes, uncertainSummary, type FieldEvidence,
} from "@/lib/ocr-compare";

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
  const tabs = useId();
  const [view, setView] = useState<"source" | "fields">("fields");
  const meta = intake.field_meta ?? null;
  const summary = uncertainSummary(meta);
  const unc = uncertainFormKeys(meta);
  const notes = uncertainFormNotes(meta);
  const pages = intake.pages ?? [];
  const clauses = intake.clauses ?? [];
  const evidence = intake.field_evidence ?? [];
  const activeEv = evidenceForPath(activePath ?? undefined, evidence);

  // 칸마다 원문 위치를 붙여요. 누르면 원문에서 그 글자를 칠해 보여 줘요.
  const sources: { [key in keyof PassForm]?: ReactNode } = {};
  for (const [key, path] of Object.entries(FORM_TO_FIELD) as [keyof PassForm, string][]) {
    const ev = evidenceForPath(path, evidence);
    if (ev) sources[key] = <button type="button" className="src-link" onClick={() => { setActivePath(path); setView("source"); }}>원문 {ev.page}쪽 “{ev.matched_text.slice(0, 24)}”</button>;
  }

  return <div className="ocr-compare" data-view={view}>
    <div className="ocr-tabs" role="tablist" aria-label="계약서 원문과 추출 항목 전환"
      onKeyDown={(event) => {
        if (!["Home", "End", "ArrowLeft", "ArrowRight"].includes(event.key)) return;
        event.preventDefault();
        const fields = event.key === "Home" || (event.key !== "End" && view === "source");
        setView(fields ? "fields" : "source");
        event.currentTarget.querySelectorAll("button")[fields ? 0 : 1]?.focus();
      }}>
      <button type="button" role="tab" aria-controls={`${tabs}-fields`} tabIndex={view === "fields" ? 0 : -1} aria-selected={view === "fields"} onClick={() => setView("fields")}>읽은 내용{summary.length ? ` · 확인 ${summary.length}` : ""}</button>
      <button type="button" role="tab" aria-controls={`${tabs}-source`} tabIndex={view === "source" ? 0 : -1} aria-selected={view === "source"} onClick={() => setView("source")}>계약서 원문</button>
    </div>
    <div className="ocr-grid">
      <section id={`${tabs}-source`} className="ocr-col ocr-source" aria-label="계약서 원문">
        <div className="ocr-col-h">
          <h3>계약서 원문</h3>
        </div>
        {intake.privacy?.masked ? <p className="cap ocr-masked-note">주민번호·전화·계좌는 <b>***</b>로 가렸어요.</p> : null}
        {pages.length === 0
          ? <p className="td-empty">보존된 원문 텍스트가 없어요. 직접 입력하거나 다시 읽어 주세요.</p>
          : pages.map((page) => {
            const showMap = Boolean(page.width && page.height && (page.lines?.length ?? 0) > 0);
            const lowLines = (page.lines ?? []).filter((l) => typeof l.confidence === "number" && l.confidence < 0.75).length;
            const evHere = activeEv && activeEv.page === page.page ? activeEv : null;
            return <article className="ocr-page" key={`${page.page}-${page.source ?? ""}`} data-page={page.page}>
              <div className="ocr-page-h">
                <b>{page.page}쪽</b>
                {lowLines > 0 ? <span className="ocr-low">흐려서 다시 볼 줄 {lowLines}개</span> : null}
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
            <div className="ocr-clause-h"><b>{c.title}</b><span className="cap">{c.page_known && c.page != null ? `${c.page}쪽` : "쪽 미상"}</span></div>
            <p className="cap">{c.text}</p>
          </li>)}</ul>
        </div> : null}
      </section>

      <section id={`${tabs}-fields`} className="ocr-col ocr-fields" aria-label="읽은 내용">
        <PassFields f={f} set={setF} errors={errors} show={show} missing={missing} disabled={disabled}
          uncertain={unc} notes={notes} sources={sources}
          onFocusField={(key) => { const path = FORM_TO_FIELD[key]; if (path && meta?.[path]) setActivePath(path); }} />
      </section>
    </div>
  </div>;
}
