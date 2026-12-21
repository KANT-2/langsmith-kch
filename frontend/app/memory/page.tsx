// M1 기억하는 것 (v1.5 미리보기). 기억 목록 API가 아직 없어 프로토타입의 예시를 보여 줘요.
import { ProductShell } from "@/components/product-shell";
import { TdIcon } from "@/components/td/icon";
import { Guard, Hdr, Preview } from "@/components/td/ui";

const MEMORY = [
  { k: "이용 목표", v: "B필라테스는 계속 다니고 싶어요", at: "1/19", scope: "B필라테스", fx: "환불 대신 연장·이월 조건을 먼저 보여 드림" },
  { k: "거절한 추천", v: "환불 알아보기 · 같은 조건이면 다시 권하지 않기", at: "1/19", scope: "B필라테스 · 7일", fx: "1/27 환불 추천을 다시 보내지 않음" },
  { k: "말투", v: "담백하게", at: "12/18", scope: "전체", fx: "알림 제목을 담백하게 씀 (위험 알림은 원래 농담 없음)" },
];

export default function Memory() {
  return <ProductShell current="/" back="/" title="기억하는 것">
    <Preview what="기억을 저장·삭제하는 API가 아직 없어요. 예시 기억이고, 지우기 버튼도 아직 동작하지 않아요." />
    <Hdr face="E20" eyebrow="기억" title="제가 기억하고 있는 것" sub="알림을 고를 때 이 기억을 써요. 틀린 건 지워 주세요." />
    <div className="set mt-16">{MEMORY.map((m) => <div key={m.k} className="mem"><div className="tx"><b>{m.k}</b><p>{m.v}</p><span>{m.scope} · {m.at}에 들음</span>
      <span style={{ display: "block", marginTop: 4, color: "var(--forest-700)" }}>바뀐 판단 · {m.fx}</span></div>
      <button type="button" className="ib" aria-label="지우기 (준비 중)" disabled><TdIcon name="trash" /></button></div>)}</div>
    <Guard>기억은 이 계정 안에서만 써요. 다른 곳에 보내지 않아요.</Guard>
  </ProductShell>;
}
