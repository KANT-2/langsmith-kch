import type { CSSProperties } from "react";
// 선 아이콘 16종 — 24px 격자, 선 1.75px, 둥근 끝. 색은 currentColor.
const PATHS = {
  home: <path d="M4 10.5 12 4l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5.5h-5V20H5a1 1 0 0 1-1-1z" />,
  ticket: (
    <>
      <path d="M3.5 7.5h17v3a2 2 0 0 0 0 4v3h-17v-3a2 2 0 0 0 0-4z" />
      <path d="M14.5 7.5v10" strokeDasharray="1.6 2.2" />
    </>
  ),
  inbox: (
    <>
      <path d="M4 13.5 6.2 5.8a1 1 0 0 1 1-.8h9.6a1 1 0 0 1 1 .8l2.2 7.7V19a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1z" />
      <path d="M4 13.5h4.5l1 2h5l1-2H20" />
    </>
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="8" />
      <path d="M12 7.5V12l3 2" />
    </>
  ),
  "chevron-right": <path d="m9.5 6 6 6-6 6" />,
  "chevron-down": <path d="m6 9.5 6 6 6-6" />,
  "chevron-left": <path d="m14.5 6-6 6 6 6" />,
  check: <path d="m5 12.5 4.5 4.5L19 7.5" />,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  plus: <path d="M12 5v14M5 12h14" />,
  upload: (
    <>
      <path d="M12 15.5V4.5M7.5 9 12 4.5 16.5 9" />
      <path d="M4.5 15v3.5a1 1 0 0 0 1 1h13a1 1 0 0 0 1-1V15" />
    </>
  ),
  doc: (
    <>
      <path d="M6.5 3.5h7l4 4v12a1 1 0 0 1-1 1h-10a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1z" />
      <path d="M13.5 3.5v4h4M9 12.5h6M9 16h4" />
    </>
  ),
  alert: (
    <>
      <path d="M12 4.5 20.5 19h-17z" />
      <path d="M12 10v4M12 16.6v.1" />
    </>
  ),
  send: <path d="M20 4 10.5 13.5M20 4l-6 16-3.5-6.5L4 10z" />,
  eye: (
    <>
      <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z" />
      <circle cx="12" cy="12" r="2.8" />
    </>
  ),
  minus: <path d="M7 12h10" />,
  question: (
    <>
      <circle cx="12" cy="12" r="8" />
      <path d="M9.8 9.6a2.3 2.3 0 0 1 4.4.9c0 1.6-2.2 1.9-2.2 3.3M12 16.8v.1" />
    </>
  ),
} as const;

export type IconName = keyof typeof PATHS;
export const ICON_NAMES = Object.keys(PATHS) as IconName[];

/**
 * size·strokeWidth를 넘기면 그 값이 CSS보다 우선합니다(인라인 스타일).
 * 넘기지 않으면 자리별 CSS 기본값을 따릅니다(본문 20px·1.75, 체크리스트 13px 등).
 */
export function Icon({
  name,
  size,
  strokeWidth,
  label,
}: {
  name: IconName;
  size?: number;
  strokeWidth?: number;
  /** 의미가 있는 아이콘이면 읽어 줄 이름. 장식이면 비워 둡니다. */
  label?: string;
}) {
  const style: CSSProperties = {};
  if (size !== undefined) {
    style.width = size;
    style.height = size;
  }
  if (strokeWidth !== undefined) style.strokeWidth = strokeWidth;
  return (
    <svg
      className="sj-icon"
      width={size ?? 20}
      height={size ?? 20}
      viewBox="0 0 24 24"
      style={size !== undefined || strokeWidth !== undefined ? style : undefined}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      {PATHS[name]}
    </svg>
  );
}

/** 로고: 초록 둥근 사각 안에 이용권(티켓) 윤곽과 체크. 로고 확정 전 임시 마크. */
export function Logo({ size = 26 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 28 28" aria-hidden>
      <rect x="1" y="1" width="26" height="26" rx="8" fill="var(--brand)" />
      <path
        d="M7 9.5h14v3a1.8 1.8 0 0 0 0 3.6v3H7v-3a1.8 1.8 0 0 0 0-3.6z"
        fill="none"
        stroke="var(--on-brand)"
        strokeWidth="1.8"
        strokeLinejoin="round"
      />
      <path
        d="M11 14.3l2 2 4-4"
        fill="none"
        stroke="var(--on-brand)"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
