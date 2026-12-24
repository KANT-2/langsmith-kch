"use client";

/**
 * 공통 입력 부품: 날짜(DateField) · 금액(AmountField) · 숫자(CountField).
 *
 * - 날짜: 칸 어디를 눌러도 달력이 열립니다. 브라우저 기본 달력 대신 떼돈 달력을 칸 바로 아래에 펼쳐서
 *   확인창(시트) 안에서도 잘리거나 가려지지 않습니다. 직접 입력(2027.01.25 · 20270125)도 받습니다.
 *   ←↑→↓ 하루·한 주, PageUp/PageDown 한 달, Home/End 주의 처음·끝, Enter 선택, Esc 닫기.
 * - 금액: 숫자 키패드, 천 단위 쉼표, 입력 중 커서 위치 유지, 최대값 검사. 빈칸은 '모름'이고 0원과 다릅니다.
 * - 값은 모두 문자열로 주고받습니다(날짜 'YYYY-MM-DD', 금액 쉼표 없는 숫자). 기존 화면의 상태 모양을 바꾸지 않으려는 거예요.
 * - name을 주면 숨은 input을 함께 그려 FormData로 보내는 폼에서도 그대로 동작합니다.
 */
import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import { CrayonCircle } from "@/components/td/crayon";
import { WEEK, addDays, addMonths, amountOf, daysIn, dateProblem, digitsOf, longDate, shortDate, parseIso, parseTyped, toIso, todayKst, typedWon, weekday, withCommas, type Ymd } from "@/lib/fields";
export { amountOf, dateProblem, longDate, parseIso, parseTyped, toIso, todayKst, withCommas } from "@/lib/fields";

/* ───────────── 달력 ───────────── */
function Calendar({ id, value, min, max, onPick, onClose, dialogLabel }: {
  id: string; value: string; min?: string; max?: string; onPick: (iso: string) => void; onClose: () => void; dialogLabel: string;
}) {
  const today = todayKst();
  const start = parseIso(value) ?? parseIso(clamp(today, min, max)) ?? parseIso(today)!;
  const [cursor, setCursor] = useState<Ymd>(start);
  const [mode, setMode] = useState<"days" | "months">("days");
  const [typed, setTyped] = useState(value ? value.replace(/-/g, ".") : "");
  const [typedErr, setTypedErr] = useState("");
  const grid = useRef<HTMLDivElement>(null);
  const focusCursor = useRef(false);

  useEffect(() => {
    if (!focusCursor.current) return;
    focusCursor.current = false;
    grid.current?.querySelector<HTMLButtonElement>(`[data-iso="${toIso(cursor)}"]`)?.focus();
  }, [cursor]);

  const off = (iso: string) => (!!min && iso < min) || (!!max && iso > max);
  const first = { y: cursor.y, m: cursor.m, d: 1 };
  const lead = weekday(first);
  const cells: (Ymd | null)[] = [...Array(lead).fill(null), ...Array.from({ length: daysIn(cursor.y, cursor.m) }, (_, i) => ({ y: cursor.y, m: cursor.m, d: i + 1 }))];
  while (cells.length % 7) cells.push(null);
  const prevOk = !min || toIso({ y: cursor.y, m: cursor.m, d: 1 }) > min;
  const nextOk = !max || toIso({ y: cursor.y, m: cursor.m, d: daysIn(cursor.y, cursor.m) }) < max;

  const move = (to: Ymd) => { focusCursor.current = true; setCursor(to); };
  const onGridKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const k = e.key;
    const map: Record<string, () => Ymd> = {
      ArrowLeft: () => addDays(cursor, -1), ArrowRight: () => addDays(cursor, 1),
      ArrowUp: () => addDays(cursor, -7), ArrowDown: () => addDays(cursor, 7),
      PageUp: () => addMonths(cursor, e.shiftKey ? -12 : -1), PageDown: () => addMonths(cursor, e.shiftKey ? 12 : 1),
      Home: () => addDays(cursor, -weekday(cursor)), End: () => addDays(cursor, 6 - weekday(cursor)),
    };
    if (map[k]) { e.preventDefault(); move(map[k]()); return; }
    if (k === "Escape") { e.preventDefault(); e.stopPropagation(); onClose(); }
  };
  const commitTyped = () => {
    const iso = parseTyped(typed);
    if (!iso) { setTypedErr("날짜 형식을 확인해 주세요. 예: 2027.01.25"); return; }
    const p = dateProblem(iso, min, max);
    if (p) { setTypedErr(p); return; }
    onPick(iso);
  };

  return (
    <div className="dp" id={id} role="dialog" aria-modal="false" aria-label={dialogLabel}
      onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); onClose(); } }}>
      <div className="dp-head">
        <button type="button" className="dp-nav" aria-label="이전 달" disabled={!prevOk || mode === "months"} onClick={() => setCursor(addMonths(cursor, -1))}>‹</button>
        <button type="button" className="dp-title" aria-live="polite" aria-expanded={mode === "months"} onClick={() => setMode(mode === "days" ? "months" : "days")}>
          {cursor.y}년 {cursor.m}월<span aria-hidden> ▾</span><span className="sr-only">, 월 바꾸기</span>
        </button>
        <button type="button" className="dp-nav" aria-label="다음 달" disabled={!nextOk || mode === "months"} onClick={() => setCursor(addMonths(cursor, 1))}>›</button>
      </div>
      {mode === "months" ? (
        <div className="dp-months">
          <div className="dp-years">
            <button type="button" className="dp-nav" aria-label="이전 해" onClick={() => setCursor({ ...cursor, y: cursor.y - 1 })}>‹</button>
            <b>{cursor.y}년</b>
            <button type="button" className="dp-nav" aria-label="다음 해" onClick={() => setCursor({ ...cursor, y: cursor.y + 1 })}>›</button>
          </div>
          <div className="dp-mgrid">
            {Array.from({ length: 12 }, (_, i) => {
              const m = i + 1;
              const lo = toIso({ y: cursor.y, m, d: daysIn(cursor.y, m) }), hi = toIso({ y: cursor.y, m, d: 1 });
              const dis = (!!min && lo < min) || (!!max && hi > max);
              return <button key={m} type="button" disabled={dis} aria-pressed={m === cursor.m}
                onClick={() => { setCursor({ y: cursor.y, m, d: Math.min(cursor.d, daysIn(cursor.y, m)) }); setMode("days"); }}>{m}월</button>;
            })}
          </div>
        </div>
      ) : (
        <div ref={grid} role="grid" aria-label={`${cursor.y}년 ${cursor.m}월`} className="dp-grid" onKeyDown={onGridKey}>
          <div role="row" className="dp-row dp-wk">{WEEK.map((w, i) => <span role="columnheader" key={w} className={i === 0 ? "sun" : i === 6 ? "sat" : ""} aria-label={`${w}요일`}>{w}</span>)}</div>
          {Array.from({ length: cells.length / 7 }, (_, r) => (
            <div role="row" className="dp-row" key={r}>
              {cells.slice(r * 7, r * 7 + 7).map((c, i) => {
                if (!c) return <span role="gridcell" key={i} aria-hidden className="dp-empty" />;
                const iso = toIso(c), dis = off(iso), sel = iso === value, isToday = iso === today, focus = iso === toIso(cursor);
                return <span role="gridcell" key={i} aria-selected={sel || undefined}>
                  <button type="button" data-iso={iso} tabIndex={focus ? 0 : -1} disabled={dis}
                    className={`dp-day${sel ? " sel" : ""}${isToday ? " today" : ""}${i === 0 ? " sun" : i === 6 ? " sat" : ""}`}
                    aria-label={`${longDate(iso)}${isToday ? ", 오늘" : ""}${dis ? ", 고를 수 없음" : ""}`}
                    aria-current={isToday ? "date" : undefined}
                    onFocus={() => { if (!focus) setCursor(c); }}
                    onClick={() => onPick(iso)}>{isToday && !sel && <CrayonCircle />}<i>{c.d}</i></button>
                </span>;
              })}
            </div>
          ))}
        </div>
      )}
      <div className="dp-type">
        <label className="dp-type-l">
          <span className="sr-only">날짜 직접 입력</span>
          <input className="inp num" inputMode="numeric" placeholder="직접 입력 · 예: 2027.01.25" value={typed} aria-invalid={!!typedErr || undefined}
            onChange={(e) => { setTyped(e.target.value); setTypedErr(""); }}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); commitTyped(); } }} />
        </label>
        <button type="button" className="btn sec sm" onClick={commitTyped}>적용</button>
      </div>
      {typedErr && <p className="help err dp-err" role="alert">{typedErr}</p>}
      <div className="dp-foot">
        <button type="button" className="btn text sm" disabled={off(today)} onClick={() => onPick(today)}>오늘</button>
        <button type="button" className="btn text sm" onClick={onClose}>닫기</button>
      </div>
    </div>
  );
}
const clamp = (iso: string, min?: string, max?: string) => (min && iso < min ? min : max && iso > max ? max : iso);

/* ───────────── 날짜 칸 ───────────── */
/** 라벨 없는 날짜 입력(칸 + 달력). 라벨·도움말은 바깥 field가 그리는 화면(이용권 입력 등)에서 씁니다. */
export function DateInput({ id, value, onChange, min, max, disabled, invalid, optional, describedBy, clearLabel = "날짜 지우기", placeholder = "날짜 고르기", dialogLabel = "날짜 고르기", extraClass = "", compact }: {
  id: string; value: string; onChange: (iso: string) => void; min?: string; max?: string; disabled?: boolean; invalid?: boolean;
  optional?: boolean; describedBy?: string; clearLabel?: string; placeholder?: string; dialogLabel?: string; extraClass?: string;
  /** 두 칸 나란히 놓일 때: 2027.01.25 */
  compact?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const dlgId = `${id}-dlg`;

  useLayoutEffect(() => {
    if (!open) return;
    const dp = root.current?.querySelector<HTMLElement>(".dp");
    dp?.scrollIntoView?.({ block: "nearest" });
    (dp?.querySelector<HTMLButtonElement>(".dp-day.sel:not(:disabled)") ?? dp?.querySelector<HTMLButtonElement>(".dp-day[tabindex='0']:not(:disabled)"))?.focus({ preventScroll: true });
  }, [open]);
  useEffect(() => {
    if (!open) return;
    const onDoc = (e: PointerEvent) => { if (root.current && !root.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("pointerdown", onDoc);
    return () => document.removeEventListener("pointerdown", onDoc);
  }, [open]);

  const close = () => { setOpen(false); button.current?.focus(); };
  const pick = (iso: string) => { onChange(iso); close(); };

  return (
    <div className="df" ref={root} data-open={open || undefined}>
      <div className="df-row">
        <button ref={button} id={id} type="button" className={`inp df-btn ${invalid ? "err" : ""} ${value ? "" : "empty"} ${extraClass}`} disabled={disabled}
          aria-haspopup="dialog" aria-expanded={open} aria-controls={open ? dlgId : undefined} aria-describedby={describedBy}
          title={value && compact ? longDate(value) : undefined}
          onClick={() => setOpen((o) => !o)}
          onKeyDown={(e) => { if (e.key === "ArrowDown" && !open) { e.preventDefault(); setOpen(true); } }}>
          <span className="df-val">{value ? (compact ? shortDate(value) : longDate(value)) : placeholder}</span>
          <svg className="df-ic" viewBox="0 0 24 24" aria-hidden><rect x="4" y="5" width="16" height="15" rx="2" /><path d="M4 10h16M9 3v4M15 3v4" /></svg>
        </button>
        {optional && value && !disabled && <button type="button" className="df-clear" aria-label={clearLabel} onClick={() => { onChange(""); button.current?.focus(); }}>×</button>}
      </div>
      {open && <Calendar id={dlgId} value={value} min={min} max={max} dialogLabel={dialogLabel} onPick={pick} onClose={close} />}
    </div>
  );
}

export function DateField({ id, label, value, onChange, min, max, disabled, help, error, optional, name, placeholder, className = "" }: {
  id?: string; label: ReactNode; value: string; onChange: (iso: string) => void;
  min?: string; max?: string; disabled?: boolean; help?: ReactNode; error?: string; optional?: boolean;
  name?: string; placeholder?: string; className?: string;
}) {
  const auto = useId();
  const fid = id ?? `df-${auto}`;
  const problem = error || dateProblem(value, min, max);
  const text = typeof label === "string" ? label : "날짜";
  return (
    <div className={`field ${className}`}>
      <label htmlFor={fid}>{label}</label>
      <DateInput id={fid} value={value} onChange={onChange} min={min} max={max} disabled={disabled} invalid={!!problem} optional={optional}
        describedBy={problem || help ? `${fid}-h` : undefined} clearLabel={`${text} 지우기`} placeholder={placeholder} dialogLabel={`${text} 고르기`} />
      {name && <input type="hidden" name={name} value={value} />}
      {(problem || help) && <p id={`${fid}-h`} className={`help ${problem ? "err" : ""}`} role={problem ? "alert" : undefined}>{problem || help}</p>}
    </div>
  );
}

/** FormData 폼용: 내부 상태를 갖고 hidden input으로 보냅니다. */
export function DateFieldUncontrolled({ defaultValue, ...rest }: Omit<Parameters<typeof DateField>[0], "value" | "onChange"> & { defaultValue?: string | null }) {
  const [v, setV] = useState(defaultValue ?? "");
  return <DateField {...rest} value={v} onChange={setV} />;
}

/** 라벨 없는 금액 입력. 쉼표가 끼어들어도 커서가 방금 친 숫자 뒤에 남습니다. */
export function AmountInput({ id, value, onChange, disabled, invalid, placeholder = "예: 300,000", unit = "원", describedBy, extraClass = "", onFocus }: {
  id: string; value: string; onChange: (commas: string) => void; disabled?: boolean; invalid?: boolean; placeholder?: string; unit?: string; describedBy?: string; extraClass?: string; onFocus?: () => void;
}) {
  const ref = useRef<HTMLInputElement>(null);
  const caret = useRef<number | null>(null);
  // 한글을 조합하는 중("50ㅁ")이거나 소수("1.5만")를 치는 중에는 친 글을 그대로 둬요.
  // "50만"도 칸을 벗어날 때까지 그대로 둬요. 바로 500,000으로 바꾸면 이어서 친 "5000"이 뒤에 붙어 50억이 돼요.
  const [draft, setDraft] = useState<string | null>(null);
  const shown = draft ?? withCommas(digitsOf(value));
  const commit = (raw: string) => {
    const won = typedWon(raw);
    setDraft(won == null || /만/.test(raw) ? raw : null);
    onChange(won == null ? "" : withCommas(won.slice(0, 13)));
  };
  useLayoutEffect(() => {
    const el = ref.current, want = caret.current;
    if (!el || want == null || document.activeElement !== el) return;
    let seen = 0, pos = 0;
    while (pos < el.value.length && seen < want) { if (/\d/.test(el.value[pos])) seen++; pos++; }
    el.setSelectionRange(pos, pos);
    caret.current = null;
  }, [shown]);
  return (
    <div className={`af-box ${invalid ? "err" : ""}`}>
      <input ref={ref} id={id} className={`inp num ${invalid ? "err" : ""} ${extraClass}`} inputMode="numeric" autoComplete="off" placeholder={placeholder}
        value={shown} disabled={disabled} aria-invalid={invalid || undefined} aria-describedby={describedBy} onFocus={onFocus}
        onChange={(e) => {
          const el = e.target, at = el.selectionStart ?? el.value.length;
          if ((e.nativeEvent as InputEvent).isComposing) { setDraft(el.value); return; }
          caret.current = typedWon(el.value) == null || /만/.test(el.value) ? null : digitsOf(el.value.slice(0, at)).replace(/^0+(?=\d)/, "").length;
          commit(el.value);
        }}
        onCompositionEnd={(e) => { caret.current = /만/.test(e.currentTarget.value) ? null : 13; commit(e.currentTarget.value); }}
        onBlur={() => setDraft(null)} />
      <span className="af-unit" aria-hidden>{unit}</span>
    </div>
  );
}

export function AmountField({ id, label, value, onChange, max = 999_999_999_999, disabled, help, error, placeholder, name, unit = "원", className = "", describedBy }: {
  id?: string; label: ReactNode; value: string; onChange: (digitsOrCommas: string) => void;
  max?: number; disabled?: boolean; help?: ReactNode; error?: string; placeholder?: string; name?: string; unit?: string; className?: string; describedBy?: string;
}) {
  const auto = useId();
  const fid = id ?? `af-${auto}`;
  const n = amountOf(value);
  const over = n != null && n > max;
  const problem = error || (over ? `${max.toLocaleString("ko-KR")}${unit}까지 적을 수 있어요.` : "");
  return (
    <div className={`field af ${className}`}>
      <label htmlFor={fid}>{label}</label>
      <AmountInput id={fid} value={value} onChange={onChange} disabled={disabled} invalid={!!problem} placeholder={placeholder} unit={unit}
        describedBy={[problem || help ? `${fid}-h` : "", describedBy ?? ""].filter(Boolean).join(" ") || undefined} />
      {name && <input type="hidden" name={name} value={digitsOf(value)} />}
      {(problem || help) && <p id={`${fid}-h`} className={`help ${problem ? "err" : ""}`} role={problem ? "alert" : undefined}>{problem || help}</p>}
    </div>
  );
}

/** FormData 폼용 금액 칸: hidden input(name)으로 쉼표 없는 숫자를 보냅니다. */
export function AmountFieldUncontrolled({ defaultValue, ...rest }: Omit<Parameters<typeof AmountField>[0], "value" | "onChange"> & { defaultValue?: number | string | null; name: string }) {
  const [v, setV] = useState(defaultValue == null || defaultValue === "" ? "" : withCommas(String(defaultValue)));
  return <AmountField {...rest} value={v} onChange={setV} />;
}
