"use client";

import {
  type InputHTMLAttributes,
  type KeyboardEvent,
  type ReactNode,
  type TextareaHTMLAttributes,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import Link from "next/link";
import { Icon, type IconName, Logo } from "./Icon";

/* ---------- Tabs ---------- */
export type TabItem = { value: string; label: ReactNode; count?: number };

/** 밑줄 탭. 탭을 바꿔도 화면을 맨 위로 올리지 않습니다. ←/→·Home/End 키로 이동하고, 초점도 함께 옮깁니다. */
export function Tabs({
  items,
  value,
  onChange,
  label,
}: {
  items: TabItem[];
  value: string;
  onChange: (v: string) => void;
  label: string;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const i = items.findIndex((t) => t.value === value);
    let n: number;
    if (e.key === "ArrowRight") n = (i + 1) % items.length;
    else if (e.key === "ArrowLeft") n = (i + items.length - 1) % items.length;
    else if (e.key === "Home") n = 0;
    else if (e.key === "End") n = items.length - 1;
    else return;
    e.preventDefault();
    onChange(items[n].value);
    // 선택과 키보드 초점을 같은 탭에 둡니다.
    refs.current[n]?.focus();
  };
  return (
    <div className="sj-tabs" role="tablist" aria-label={label} onKeyDown={onKey}>
      {items.map((t, idx) => (
        <button
          key={t.value}
          ref={(el) => {
            refs.current[idx] = el;
          }}
          type="button"
          role="tab"
          aria-selected={t.value === value}
          tabIndex={t.value === value ? 0 : -1}
          onClick={() => onChange(t.value)}
        >
          {t.label}
          {t.count !== undefined && <b>{t.count}</b>}
        </button>
      ))}
    </div>
  );
}

/* ---------- DataTable ---------- */
export type Column<T> = { key: string; header: string; width?: number | string; render: (row: T) => ReactNode };

/** 문서형 표. 행을 누르면 열리는 표는 onRowClick을 주면 키보드(Tab, Enter)로도 열립니다. 599px 이하에서는 세로로 쌓입니다. */
export function DataTable<T>({
  columns,
  rows,
  rowKey,
  onRowClick,
  rowLabel,
  empty = "아직 기록이 없어요.",
}: {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  onRowClick?: (row: T) => void;
  rowLabel?: (row: T) => string;
  empty?: string;
}) {
  if (rows.length === 0) return <p className="sj-caption">{empty}</p>;
  return (
    <table className="sj-table">
      <thead>
        <tr>
          {columns.map((c) => (
            <th key={c.key} style={c.width ? { width: c.width } : undefined}>
              {c.header}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr
            key={rowKey(r)}
            data-href={onRowClick ? "" : undefined}
            tabIndex={onRowClick ? 0 : undefined}
            aria-label={onRowClick && rowLabel ? rowLabel(r) : undefined}
            onClick={onRowClick ? () => onRowClick(r) : undefined}
            onKeyDown={
              onRowClick
                ? (e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      onRowClick(r);
                    }
                  }
                : undefined
            }
          >
            {columns.map((c) => (
              <td key={c.key}>{c.render(r)}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/* ---------- Field ---------- */
export function TextField({
  label,
  error,
  ...rest
}: InputHTMLAttributes<HTMLInputElement> & { label: string; error?: string }) {
  const id = useId();
  return (
    <label className="sj-field" htmlFor={id}>
      <span>{label}</span>
      <input
        id={id}
        className="sj-input"
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-err` : undefined}
        {...rest}
      />
      {error && (
        <div id={`${id}-err`} className="sj-field__error">
          {error}
        </div>
      )}
    </label>
  );
}

export function TextArea({
  label,
  ...rest
}: TextareaHTMLAttributes<HTMLTextAreaElement> & { label: string }) {
  const id = useId();
  return (
    <label className="sj-field" htmlFor={id}>
      <span>{label}</span>
      <textarea id={id} className="sj-textarea" {...rest} />
    </label>
  );
}

/* ---------- Dropdown ---------- */
export type Option = { value: string; label: string; description?: string };

/** 두 줄(이름 + 설명) 선택 목록. 열린 상태도 같은 규격. Esc·바깥 클릭으로 닫힘, ↑/↓로 이동. */
export function Dropdown({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: Option[];
  value: string;
  onChange: (v: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const listId = useId();
  const current = options.find((o) => o.value === value) ?? options[0];

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (root.current && !root.current.contains(e.target as Node)) setOpen(false);
    };
    const onEsc = (e: globalThis.KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onEsc);
    root.current?.querySelector<HTMLButtonElement>("li [aria-selected=true]")?.focus();
    return () => {
      document.removeEventListener("mousedown", onDoc);
      document.removeEventListener("keydown", onEsc);
    };
  }, [open]);

  const onListKey = (e: KeyboardEvent<HTMLUListElement>) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const btns = Array.from(e.currentTarget.querySelectorAll<HTMLButtonElement>("button"));
    const i = btns.indexOf(document.activeElement as HTMLButtonElement);
    const n = (i + (e.key === "ArrowDown" ? 1 : btns.length - 1)) % btns.length;
    btns[n]?.focus();
  };

  return (
    <div className="sj-field">
      <span>{label}</span>
      <div className="sj-dd" ref={root} data-open={open || undefined}>
        <button
          type="button"
          aria-haspopup="listbox"
          aria-expanded={open}
          aria-controls={listId}
          onClick={() => setOpen((o) => !o)}
        >
          <span>
            <b>{current?.label}</b>
            {current?.description && (
              <>
                <br />
                <span className="sj-caption sj-mute">{current.description}</span>
              </>
            )}
          </span>
          <Icon name="chevron-down" />
        </button>
        {open && (
          <ul role="listbox" id={listId} aria-label={label} onKeyDown={onListKey}>
            {options.map((o) => (
              <li key={o.value}>
                <button
                  type="button"
                  role="option"
                  aria-selected={o.value === value}
                  onClick={() => {
                    onChange(o.value);
                    setOpen(false);
                  }}
                >
                  <span>
                    {o.label}
                    {o.description && <small>{o.description}</small>}
                  </span>
                  <Icon name="check" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

/* ---------- Sheet ---------- */
/** 결정을 받는 대화상자. 599px 이하에서는 아래에서 올라오는 시트. 외부로 나가는 행동은 항상 이걸 거칩니다.
 *  열리면 초점이 창 안에 머물고(Tab 순환·Esc 닫기), 닫히면 연 버튼으로 돌아갑니다. */
export function Sheet({
  open,
  onClose,
  title,
  children,
  footer,
}: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  useEffect(() => {
    if (!open) return;
    // 창을 연 버튼을 기억했다가 닫힐 때 그 버튼으로 초점을 돌려줍니다.
    const opener = document.activeElement as HTMLElement | null;
    const focusables = () =>
      Array.from(
        ref.current?.querySelectorAll<HTMLElement>(
          'button:not([disabled]), [href], input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ) ?? [],
      );
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
        return;
      }
      if (e.key !== "Tab") return;
      // 초점이 창 밖으로 나가지 않게 처음과 끝을 잇습니다.
      const list = focusables();
      if (list.length === 0) {
        e.preventDefault();
        ref.current?.focus();
        return;
      }
      const first = list[0];
      const last = list[list.length - 1];
      const active = document.activeElement;
      if (e.shiftKey && (active === first || !ref.current?.contains(active))) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && (active === last || !ref.current?.contains(active))) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    (focusables()[0] ?? ref.current)?.focus();
    return () => {
      document.removeEventListener("keydown", onKey);
      if (opener && document.contains(opener)) opener.focus();
    };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div
      className="sj-scrim"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="sj-sheet" role="dialog" aria-modal="true" aria-labelledby={titleId} ref={ref} tabIndex={-1}>
        <h2 id={titleId} className="sj-title">
          {title}
        </h2>
        <div style={{ marginTop: 6 }}>{children}</div>
        {footer && <div style={{ display: "flex", gap: 8, marginTop: 16 }}>{footer}</div>}
      </div>
    </div>
  );
}

/* ---------- Upload ---------- */
/** 계약서·영수증 올리기. 실제 인식이 없으면 notice로 "미리 입력된 값" 고지를 꼭 넣습니다(리뷰 2번). */
export function Upload({
  onFiles,
  title = "계약서 사진이나 PDF를 올려 주세요",
  hint = "여러 장이면 한 번에 올려도 돼요. 결제 영수증이 있으면 함께 올려 주세요.",
  notice,
}: {
  onFiles: (files: FileList) => void;
  title?: string;
  hint?: string;
  notice?: string;
}) {
  return (
    <label className="sj-drop">
      <input
        type="file"
        accept="image/*,application/pdf"
        multiple
        className="sj-sr"
        onChange={(e) => e.target.files?.length && onFiles(e.target.files)}
      />
      <Icon name="upload" />
      <p className="sj-subtitle" style={{ marginTop: 8 }}>
        {title}
      </p>
      <p className="sj-caption" style={{ margin: "2px 0 0" }}>
        {hint}
      </p>
      {notice && (
        <p className="sj-caption" style={{ marginTop: 8, color: "var(--due)", fontWeight: 600 }}>
          {notice}
        </p>
      )}
    </label>
  );
}

/* ---------- AppHeader (머리줄 + 상단 메뉴 + 하단 탭) ---------- */
export type NavItem = { href: string; label: string; icon: IconName };

export const DEFAULT_NAV: NavItem[] = [
  { href: "/", label: "홈", icon: "home" },
  { href: "/passes", label: "내 이용권", icon: "ticket" },
  { href: "/notices", label: "공지함", icon: "inbox" },
  { href: "/records", label: "처리 기록", icon: "clock" },
];

/** 900px 이상: 머리줄 + 상단 메뉴. 899px 이하: 하단 탭 4개. 현재 메뉴는 current(href)로 지정. */
export function AppHeader({
  userName,
  today,
  current,
  nav = DEFAULT_NAV,
  action,
}: {
  userName: string;
  today: string;
  current: string;
  nav?: NavItem[];
  action?: ReactNode;
}) {
  return (
    <>
      <header className="sj-head">
        <div className="sj-runhead">
          <div>
            <span>
              <b>선결제 지킴이</b> · {userName}의 선결제 이용권
            </span>
            <span>{today}</span>
          </div>
        </div>
        <div className="sj-navbar">
          <Link className="sj-brand" href="/">
            <Logo />
            선결제 지킴이
          </Link>
          <nav className="sj-nav" aria-label="주 메뉴">
            {nav.map((n) => (
              <Link key={n.href} href={n.href} aria-current={n.href === current ? "page" : undefined}>
                {n.label}
              </Link>
            ))}
          </nav>
          {action && <div style={{ marginLeft: "auto" }}>{action}</div>}
        </div>
      </header>
      <nav className="sj-tabbar" aria-label="하단 메뉴">
        {nav.map((n) => (
          <Link key={n.href} href={n.href} aria-current={n.href === current ? "page" : undefined}>
            <Icon name={n.icon} />
            {n.label}
          </Link>
        ))}
      </nav>
    </>
  );
}

/* ---------- ConsultTable (상담 테이블) ---------- */
export type PaperBlock = { heading?: string; text: string; mark?: number; highlight?: boolean };
export type Paper = { meta: string; metaRight?: string; blocks: PaperBlock[] };
export type Note = { title: string; body: string; warn?: boolean };

/**
 * 상담 테이블: 원문(왼쪽) · 해설(가운데) · 전체 위치(오른쪽).
 * 원문 블록의 mark 번호(1부터)가 notes 순서와 짝입니다.
 * 화면을 넘기지 않고 종이 판이 이동해 활성 문장을 판 높이 28% 지점에 둡니다.
 * 마지막 근거 다음에는 "전체 보기"로 펼치고 onDone을 부릅니다. ←/→ 키 지원.
 */
export function ConsultTable({
  papers,
  notes,
  onDone,
}: {
  papers: Paper[];
  notes: Note[];
  onDone?: () => void;
}) {
  const [step, setStep] = useState(0);
  const [overview, setOverview] = useState(false);
  const cam = useRef<HTMLDivElement>(null);
  const sheet = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const s = sheet.current;
    const c = cam.current;
    if (!s || !c) return;
    if (overview) {
      s.style.transform = "none";
      return;
    }
    const el = s.querySelector<HTMLElement>(`[data-mark="${step + 1}"]`);
    if (!el) return;
    const top = el.getBoundingClientRect().top - s.getBoundingClientRect().top;
    const y = Math.max(0, Math.min(top - c.clientHeight * 0.28, s.scrollHeight - c.clientHeight));
    s.style.transform = `translateY(${-y}px)`;
  }, [step, overview]);

  const markPage = (n: number) => papers.findIndex((p) => p.blocks.some((b) => b.mark === n));
  const activePage = overview ? -1 : markPage(step + 1);
  const last = step === notes.length - 1;

  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest("input, textarea")) return;
    if (e.key === "ArrowRight" && !overview) {
      if (last) setOverview(true);
      else setStep(step + 1);
    }
    if (e.key === "ArrowLeft" && !overview && step > 0) setStep(step - 1);
  };

  return (
    <div
      className="sj-ct"
      data-overview={overview || undefined}
      onKeyDown={onKey}
      role="group"
      aria-label="상담 테이블"
    >
      <div className="sj-cam" ref={cam}>
        <div className="sj-cam__sheet" ref={sheet}>
          {papers.map((p) => (
            <div className="sj-paper" key={p.meta + (p.metaRight ?? "")}>
              <div className="sj-paper__meta">
                <span>{p.meta}</span>
                {p.metaRight && <span>{p.metaRight}</span>}
              </div>
              {p.blocks.map((b, i) => (
                <div key={i}>
                  {b.heading && <h4>{b.heading}</h4>}
                  <p
                    style={{ margin: 0 }}
                    data-mark={b.mark}
                    data-active={b.mark === step + 1 || undefined}
                  >
                    {b.mark && (
                      <span className={`sj-mark${notes[b.mark - 1]?.warn ? " sj-mark--warn" : ""}`}>
                        {b.mark}
                      </span>
                    )}
                    {b.highlight ? <span className="sj-hl">{b.text}</span> : b.text}
                  </p>
                </div>
              ))}
            </div>
          ))}
        </div>
      </div>
      <div className="sj-ct__notes">
        {overview && (
          <div className="sj-note" style={{ borderColor: "var(--brand)", marginBottom: 10 }}>
            <h3>
              <Icon name="check" /> 근거 {notes.length}곳을 모두 확인했어요
            </h3>
            <p>이 근거로 할 일과 요청서를 준비했어요.</p>
          </div>
        )}
        {notes.map((n, i) => (
          <button
            key={n.title}
            type="button"
            className="sj-note"
            aria-pressed={!overview && i === step}
            onClick={() => {
              setOverview(false);
              setStep(i);
            }}
          >
            <h3>
              <span className={`sj-mark${n.warn ? " sj-mark--warn" : ""}`}>{i + 1}</span>
              {n.title}
            </h3>
            <p>{n.body}</p>
          </button>
        ))}
        <div className="sj-ctbar" style={{ display: "flex", gap: 8, marginTop: 12 }}>
          {overview ? (
            <>
              <button
                type="button"
                className="sj-btn sj-btn--secondary"
                onClick={() => {
                  setOverview(false);
                  setStep(0);
                }}
              >
                처음부터
              </button>
              <button type="button" className="sj-btn" style={{ flex: 1 }} onClick={onDone}>
                이해했어요, 할 일 보기
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                className="sj-btn sj-btn--secondary"
                disabled={step === 0}
                onClick={() => setStep(step - 1)}
              >
                이전
              </button>
              <button
                type="button"
                className="sj-btn"
                style={{ flex: 1 }}
                onClick={() => (last ? setOverview(true) : setStep(step + 1))}
              >
                {last ? "전체 보기" : `다음 근거 보기 · ${step + 1}/${notes.length}`}
              </button>
            </>
          )}
        </div>
      </div>
      <div className="sj-minimap" aria-hidden>
        <span className="sj-caption sj-mute">전체 위치</span>
        {papers.map((p, i) => (
          <i key={p.meta + i} data-on={i === activePage || undefined} />
        ))}
      </div>
    </div>
  );
}
