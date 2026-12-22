// 내 약속 카드 (프로토타입 promiseCard). 이용권은 /api/passes, 빌려준 돈은 /api/loans 값 그대로 그려요.
import Link from "next/link";
import type { LoanView } from "@/lib/api";
import type { Pass } from "@/lib/types";
import { TdIcon } from "./icon";
import { Bar, Chip, man } from "./ui";

export function daysUntil(iso?: string | null) {
  if (!iso) return null;
  const today = new Date(new Date().toLocaleString("en-US", { timeZone: "Asia/Seoul" }));
  today.setHours(0, 0, 0, 0);
  return Math.round((new Date(`${iso}T00:00:00`).getTime() - today.getTime()) / 86400000);
}
export const dLabel = (d: number | null) => d == null ? "기한 미확인" : d > 0 ? `D-${d}` : d === 0 ? "D-DAY" : `${-d}일 지남`;

export function PassCard({ p, alert }: { p: Pass; alert?: "closure" | "hold" }) {
  const total = p.contract.total_sessions, used = p.usage.used_sessions;
  const left = total != null && used != null ? total - used : null;
  const unit = total && p.contract.price ? p.contract.price / total : null;
  const inst = p.payment.installment;
  const instLeft = inst ? inst.months - inst.paid_count : 0;
  return <Link className="card press pcard" href={`/passes/${encodeURIComponent(p.pass_id)}`}>
    <div className="top"><span className={`pic ${alert === "closure" ? "coral" : alert === "hold" ? "amber" : ""}`}><TdIcon name="ticket" /></span>
      <span className="nm"><b>{p.business.name} {p.business.branch ?? ""}</b><span>{p.contract.product_name} · {total ?? "?"}회 중 {used ?? "?"}회 사용</span></span>
      {alert === "closure" ? <Chip tone="coral">운영 종료</Chip> : alert === "hold" ? <Chip tone="amber">확인 필요</Chip> : <Chip tone="forest">이용 중</Chip>}</div>
    <div className="fig"><span className="l">남은 이용권</span><span className="r num">{left ?? "미확인"}회 {left != null && unit != null && <small>· {man(Math.round(left * unit))}</small>}</span></div>
    {total && used != null ? <Bar ratio={used / total} /> : null}
    <div className="foot">{inst ? <Chip tone="line">{instLeft ? `할부 ${instLeft}회 남음` : "할부 완납"}</Chip> : <Chip tone="line">일시 납부</Chip>}</div>
  </Link>;
}

export function LoanCard({ v }: { v: LoanView }) {
  const L = v.loan, d = daysUntil(L.due_on);
  const got = L.principal != null && v.balance != null ? L.principal - v.balance : 0;
  const done = L.status === "completed";
  return <Link className="card press pcard" href={`/loans/${encodeURIComponent(L.loan_id)}`}>
    <div className="top"><span className="pic"><TdIcon name="coins" /></span>
      <span className="nm"><b>{L.counterparty_ref}에게 {L.role === "lender" ? "빌려준" : "빌린"} 돈</b><span>{L.due_on ? `상환일 ${L.due_on.replaceAll("-", ".")}` : "상환일 미확인"}</span></span>
      {done ? <Chip tone="forest">완료</Chip> : L.status === "pending_review" ? <Chip tone="amber">검토 대기</Chip> : <Chip tone="coral">{dLabel(d)}</Chip>}</div>
    <div className="fig"><span className="l">남은 금액</span><span className="r num">{man(v.balance)} <small>/ {man(L.principal)}</small></span></div>
    {L.principal ? <Bar ratio={got / L.principal} /> : null}
    <div className="foot"><Chip tone="forest">{man(got)} 받음</Chip><Chip tone="line">약속 v{L.terms_version}</Chip></div>
  </Link>;
}
