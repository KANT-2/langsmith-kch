import type { ButtonHTMLAttributes, ReactNode } from "react";
import { DECISION_LABEL, type Decision } from "@/lib/copy";
import { Icon, type IconName } from "./Icon";

const cx = (...c: (string | false | undefined)[]) => c.filter(Boolean).join(" ");

/* ---------- Button ---------- */
type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "outline" | "text";
  size?: "md" | "sm";
  block?: boolean;
  icon?: IconName;
};

/** 행동 버튼. 라벨은 동사로("카드사 요청서 검토하기"). 화면당 주 버튼은 하나. */
export function Button({
  variant = "primary",
  size = "md",
  block,
  icon,
  className,
  children,
  type = "button",
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      className={cx(
        "sj-btn",
        variant !== "primary" && `sj-btn--${variant}`,
        size === "sm" && "sj-btn--sm",
        block && "sj-btn--block",
        className,
      )}
      {...rest}
    >
      {icon && <Icon name={icon} />}
      {children}
    </button>
  );
}

/* ---------- Chip ---------- */
export type ChipTone = "action" | "silent" | "hold" | "due";

export function Chip({ tone, children }: { tone: ChipTone; children: ReactNode }) {
  return <span className={`sj-chip sj-chip--${tone}`}>{children}</span>;
}

const DECISION_TONE: Record<Decision, ChipTone> = {
  ACTION: "action",
  SILENT: "silent",
  HOLD: "hold",
};

/** 판정 칩. 내부 이름(ACTION 등)을 화면 문구로 바꿔 보여줍니다. */
export function DecisionChip({ decision }: { decision: Decision }) {
  return <Chip tone={DECISION_TONE[decision]}>{DECISION_LABEL[decision]}</Chip>;
}

/* ---------- SectionHeader ---------- */
/** 소제목(번호 / 이름) · 결론 제목 · 설명문. 화면 맨 위는 level="display". */
export function SectionHeader({
  eyebrow,
  title,
  lead,
  level = "title",
  action,
}: {
  eyebrow?: string;
  title: ReactNode;
  lead?: ReactNode;
  level?: "display" | "title";
  action?: ReactNode;
}) {
  const Heading = level === "display" ? "h1" : "h2";
  const head = (
    <div>
      {eyebrow && <span className="sj-eyebrow">{eyebrow}</span>}
      <Heading className={level === "display" ? "sj-display" : "sj-title"}>{title}</Heading>
      {lead && <p className="sj-lead">{lead}</p>}
    </div>
  );
  if (!action) return level === "title" ? <div className="sj-sec">{head}</div> : head;
  return (
    <div className="sj-sec" style={level === "display" ? { marginTop: 0 } : undefined}>
      {head}
      {action}
    </div>
  );
}

/* ---------- Stat ---------- */
export function Stats({ children }: { children: ReactNode }) {
  return <div className="sj-stats">{children}</div>;
}

/** 큰 숫자 하나 + 기준 설명. 기준이 다른 금액을 더한 숫자는 만들지 않습니다.
 *  unit은 회·일처럼 짧은 단위만. 금액은 formatMoney 결과를 value에 통째로 넣습니다("192만 원"). */
export function Stat({
  value,
  unit,
  label,
  tone = "brand",
}: {
  value: ReactNode;
  unit?: string;
  label: string;
  tone?: "brand" | "due";
}) {
  return (
    <div className={cx("sj-stat", tone === "due" && "sj-stat--due")}>
      <b>
        {value}
        {unit && <small>{unit}</small>}
      </b>
      <span>{label}</span>
    </div>
  );
}

/** 진행 막대. ratio 0~1 */
export function Bar({ ratio, label }: { ratio: number; label: string }) {
  const pct = Math.max(0, Math.min(1, ratio)) * 100;
  return (
    <div
      className="sj-bar"
      role="progressbar"
      aria-label={label}
      aria-valuenow={Math.round(pct)}
      aria-valuemin={0}
      aria-valuemax={100}
    >
      <i style={{ width: `${pct}%` }} />
    </div>
  );
}

/* ---------- Callout & Banner ---------- */
/** "알아두세요." 강조 박스. 숫자·판단의 기준을 설명할 때. */
export function Callout({ lead = "알아두세요.", children }: { lead?: string; children: ReactNode }) {
  return (
    <div className="sj-callout">
      <b>{lead}</b> {children}
    </div>
  );
}

const BANNER_ICON = { warn: "alert", done: "check", quiet: "eye" } as const;

/** 상태 배너. warn=정정·보류, done=준비·발송 완료, quiet=조용히 확인·보내지 않음 */
export function Banner({
  tone = "warn",
  title,
  children,
}: {
  tone?: "warn" | "done" | "quiet";
  title: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div
      className={cx("sj-banner", tone !== "warn" && `sj-banner--${tone}`)}
      // alert는 화면을 열 때마다 끼어들어 읽혀서, 모두 status(차례 기다려 읽기)로 둡니다.
      role="status"
    >
      <Icon name={BANNER_ICON[tone]} />
      <div>
        <b>{title}</b>
        {children && <div className="sj-caption">{children}</div>}
      </div>
    </div>
  );
}

/* ---------- RequirementRow ---------- */
const REQ = {
  ok: { icon: "check", tone: "action", label: "충족" },
  no: { icon: "minus", tone: "silent", label: "해당 없음" },
  ask: { icon: "question", tone: "hold", label: "확인 필요" },
} as const;

/** 요건 판정 행: 충족 · 해당 없음 · 확인 필요. 두 번째 줄에는 반드시 근거. */
export function RequirementRow({
  status,
  title,
  basis,
}: {
  status: keyof typeof REQ;
  title: ReactNode;
  basis: ReactNode;
}) {
  const r = REQ[status];
  return (
    <div className={`sj-req sj-req--${status}`}>
      <span className="sj-req__ic">
        <Icon name={r.icon} />
      </span>
      <div>
        <b>{title}</b>
        <div className="sj-caption">{basis}</div>
      </div>
      <Chip tone={r.tone}>{r.label}</Chip>
    </div>
  );
}

/* ---------- Timeline ---------- */
export type TimelinePoint = {
  date: string;
  label: string;
  state?: "done" | "due" | "none";
};

/** 다섯 점 가로 타임라인. 날짜는 데이터 필드에서 만듭니다. */
export function Timeline({ points }: { points: TimelinePoint[] }) {
  return (
    <ol className="sj-timeline">
      {points.map((p) => (
        <li key={p.date + p.label} data-state={p.state === "none" ? undefined : p.state}>
          {p.date}
          <br />
          {p.state === "due" ? (
            <b style={{ color: "var(--due)" }}>{p.label}</b>
          ) : (
            <span className="sj-mute">{p.label}</span>
          )}
        </li>
      ))}
    </ol>
  );
}

/* ---------- ProgressSteps ---------- */
export type Step = { event: string; label: string; state: "wait" | "run" | "done" };

// 아이콘·색만으로 구분하지 않도록 스크린리더에 상태를 함께 읽힙니다.
const STEP_STATE = { done: " (완료)", run: " (진행 중)", wait: " (대기)" } as const;

/** SSE 진행 단계. event 이름은 백엔드 SSE 이벤트와 1:1. 사전 차단이면 남은 단계를 채우지 않습니다. */
export function ProgressSteps({ steps }: { steps: Step[] }) {
  return (
    <ol className="sj-steps" aria-live="polite">
      {steps.map((s) => (
        <li key={s.event} data-state={s.state === "wait" ? undefined : s.state} aria-current={s.state === "run" ? "step" : undefined}>
          <i aria-hidden>{s.state === "done" && <Icon name="check" />}</i>
          <span>
            {s.label}
            <span className="sj-sr">{STEP_STATE[s.state]}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}

/* ---------- Checklist ---------- */
export type CheckItem = { label: string; checked: boolean; meta?: string; action?: ReactNode };

export function Checklist({ items }: { items: CheckItem[] }) {
  return (
    <div>
      {items.map((it) => (
        <div key={it.label} className="sj-check" data-on={it.checked || undefined}>
          <i>{it.checked && <Icon name="check" />}</i>
          <span className="sj-check__label">
            {it.label}
            <span className="sj-sr">{it.checked ? " (준비됨)" : " (필요)"}</span>
          </span>
          {it.meta && <span className="sj-check__meta">{it.meta}</span>}
          {it.action}
        </div>
      ))}
    </div>
  );
}

/* ---------- Toast ---------- */
/** 2.6초 알림. 보이고 숨기는 타이밍은 화면에서 관리합니다. */
export function Toast({ children }: { children: ReactNode }) {
  return (
    <span className="sj-toast" role="status">
      {children}
    </span>
  );
}
