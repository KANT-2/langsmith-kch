"use client";

import { useState } from "react";
import {
  AppHeader,
  Banner,
  Bar,
  Button,
  Callout,
  Checklist,
  Chip,
  ConsultTable,
  DataTable,
  DecisionChip,
  Dropdown,
  ICON_NAMES,
  Icon,
  ProgressSteps,
  RequirementRow,
  SectionHeader,
  Sheet,
  Stat,
  Stats,
  TabPanel,
  Tabs,
  TextArea,
  TextField,
  Timeline,
  Toast,
  Upload,
} from "@/components/ui";
import { type Decision, MOCK_SEND_NOTICE, formatMoney } from "@/lib/copy";

// 살아 있는 스타일 가이드. 화면을 만들 때 여기서 컴포넌트를 골라 씁니다.
// 아래 숫자·업체는 모두 가상 예제(사용자 A, A필라테스 연남점)입니다.

const COLORS = [
  ["brand", "브랜드 초록", "주 버튼, 현재 메뉴, 소제목, 큰 숫자"],
  ["brand-tint", "초록 바탕", "준비했어요·충족 칩, 완료 배너"],
  ["surface-2", "회색 초록 바탕", "표 머리칸, 상담 테이블 판, 강조 박스"],
  ["ink", "본문 검정", "제목, 본문, 표 윗줄"],
  ["ink-sub", "보조 글자", "설명문, 비활성 탭"],
  ["ink-mute", "흐린 글자", "시각·쪽 번호·보조 설명 (흰 바탕 대비 5.2:1)"],
  ["line", "괘선", "행 구분, 테두리"],
  ["highlight", "형광펜", "근거 문장에만"],
  ["due", "기한·주의", "청구일, 확인 필요"],
  ["due-tint", "주의 바탕", "확인이 더 필요해요 칩, 정정 배너"],
  ["quiet", "침묵 회색", "조용히 확인했어요 칩"],
  ["quiet-tint", "회색 바탕", "보조 버튼, 해당 없음"],
] as const;

const TYPE = [
  ["sj-display", "화면 제목 · 32px 700", "사용자 A 님, 확인할 일이 1건 있어요."],
  ["sj-title", "섹션 제목 · 19px 700", "종료 하루 전에 공지했어요"],
  ["sj-subtitle", "카드 제목 · 16px 700", "환급 조항이 있어요"],
  ["sj-lead", "설명문 · 15.5px", "새 공지가 오면 내 계약서와 결제 방식을 대조해 둘게요."],
  ["sj-eyebrow", "소제목 · 13px 600", "01 / 확인할 일"],
  ["sj-caption", "보조 · 13px", "12월 14일 17:48"],
] as const;

type Rec = { at: string; title: string; state: Decision; reason: string };
const RECORDS: Rec[] = [
  { at: "12월 13일 21:31", title: "연남점 운영 종료 소문", state: "HOLD", reason: "센터가 보낸 공지 원문이 없어 요청서를 만들지 않았어요." },
  { at: "12월 14일 18:02", title: "같은 공지 재수신 (문자)", state: "SILENT", reason: "이미 확인한 공지와 내용이 같아 알리지 않았어요." },
];

const DESTS = [
  { value: "card", label: "카드사 고객센터" },
  { value: "center", label: "A필라테스 연남점" },
  { value: "agency", label: "소비자 상담 기관" },
];

const DRAFTS: Rec2[] = [
  { to: "카드사 고객센터", kind: "할부 항변 요청서", state: "모의 발송함", at: "12월 14일 18:20" },
  { to: "A필라테스 연남점", kind: "환급 요청서", state: "작성 중", at: "12월 14일 18:12" },
];
type Rec2 = { to: string; kind: string; state: string; at: string };

const PAYMENTS = [
  { value: "A", label: "신용카드 6개월 할부", description: "8회 이용 · 2회 납부" },
  { value: "B", label: "신용카드 2개월 할부", description: "8회 이용 · 1회 납부" },
  { value: "C", label: "계좌이체 일시 납부", description: "8회 이용 · 완납" },
  { value: "D", label: "신용카드 6개월 할부 · 모두 이용", description: "40회 모두 이용" },
];

function Section({ id, eyebrow, title, children }: { id: string; eyebrow: string; title: string; children: React.ReactNode }) {
  return (
    <section id={id} style={{ marginTop: 44 }}>
      <SectionHeader eyebrow={eyebrow} title={title} />
      {children}
    </section>
  );
}

export default function DesignPage() {
  const [tab, setTab] = useState("table");
  const [pay, setPay] = useState("A");
  const [dest, setDest] = useState("card");
  const [sheet, setSheet] = useState(false);
  const [toast, setToast] = useState("");
  const [body, setBody] = useState("A필라테스 연남점 대표자님께\n\n계약서 제7조에 따라 남은 32회분 환급을 요청드립니다.");

  const showToast = (t: string) => {
    setToast(t);
    setTimeout(() => setToast(""), 2600);
  };

  return (
    <div className="sj" style={{ width: "100%" }}>
      <AppHeader
        userName="사용자 A 님"
        today="2026.12.14 월요일"
        current="/"
        action={<Button variant="outline" size="sm">+ 공지 전달하기</Button>}
      />
      <main style={{ maxWidth: 1120, margin: "0 auto", padding: "32px 24px 64px" }}>
        <SectionHeader
          level="display"
          eyebrow="디자인 시스템 / v1.2"
          title="선결제 지킴이 디자인 시스템"
          lead="흰 종이 위에 괘선과 형광펜으로 설명하는 상담 서류의 톤입니다. 컴포넌트는 components/ui, 토큰은 styles/tokens.css, 규칙은 docs/design/design-system.md에 있어요."
        />

        <Section id="color" eyebrow="01 / 색" title="색은 의미로만 씁니다">
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill,minmax(160px,1fr))", gap: 12 }}>
            {COLORS.map(([v, n, u]) => (
              <div key={v} className="sj-stat" style={{ padding: 0, overflow: "hidden" }}>
                <div style={{ height: 52, background: `var(--${v})`, borderBottom: "1px solid var(--line)" }} />
                <div style={{ padding: "10px 12px" }}>
                  <div style={{ fontWeight: 600, fontSize: 14 }}>{n}</div>
                  <div className="sj-caption">--{v}</div>
                  <div className="sj-caption sj-mute">{u}</div>
                </div>
              </div>
            ))}
          </div>
        </Section>

        <Section id="type" eyebrow="02 / 글자" title="Pretendard, 한국어 조판 기준">
          <DataTable
            columns={[
              { key: "spec", header: "규격", width: 200, render: (r: (typeof TYPE)[number]) => <span className="sj-caption">{r[1]}</span> },
              { key: "ex", header: "예시", render: (r) => <span className={r[0]}>{r[2]}</span> },
            ]}
            rows={[...TYPE]}
            rowKey={(r) => r[0]}
          />
        </Section>

        <Section id="actions" eyebrow="03 / 버튼 · 칩" title="행동은 동사로, 상태는 칩으로">
          <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
            <Button>요청서 검토하기</Button>
            <Button variant="secondary">이전</Button>
            <Button icon="send">모의 발송하기</Button>
            <Button size="sm">기록 남기기</Button>
            <Button size="sm" variant="outline">+ 공지 전달하기</Button>
            <Button size="sm" variant="text">전체 보기</Button>
            <Button disabled>비활성</Button>
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 14 }}>
            <DecisionChip decision="ACTION" />
            <DecisionChip decision="SILENT" />
            <DecisionChip decision="HOLD" />
            <Chip tone="due">12월 25일 청구 전</Chip>
            <Chip tone="silent">모의 발송함</Chip>
          </div>
        </Section>

        <Section id="numbers" eyebrow="04 / 숫자 · 강조" title="큰 숫자는 기준과 함께">
          <Stats>
            <Stat value={32} unit="회" label="A필라테스 남은 수업" />
            <Stat value={formatMoney(1920000)} label="아직 받지 못한 수업" />
            <Stat value={formatMoney(1600000)} label="앞으로 낼 할부 원금" />
            <Stat value={11} unit="일" label="다음 카드 청구일까지" tone="due" />
          </Stats>
          <div style={{ marginTop: 16 }}>
            <Bar ratio={8 / 40} label="40회 중 8회 이용" />
          </div>
          <div style={{ marginTop: 16 }}>
            <Callout>아직 받지 못한 수업 금액과 앞으로 낼 할부금은 기준이 달라 더하지 않아요.</Callout>
          </div>
          <div style={{ display: "grid", gap: 12, marginTop: 12 }}>
            <Banner title="새 공지가 들어와 준비한 내용을 다시 계산했어요.">이전 요청서는 보내지 않도록 멈췄어요.</Banner>
            <Banner tone="done" title="모의 발송함에 저장했어요.">{MOCK_SEND_NOTICE}</Banner>
            <Banner tone="quiet" title="알릴 일이 없어 조용히 확인했어요.">남은 회차가 없어 준비할 일이 없었어요.</Banner>
          </div>
        </Section>

        <Section id="table" eyebrow="05 / 표 · 탭" title="목록은 문서의 표로">
          <Tabs
            id="design-tabs"
            label="사건 보기"
            value={tab}
            onChange={setTab}
            items={[
              { value: "table", label: "상담 테이블" },
              { value: "report", label: "분석 보고서" },
              { value: "draft", label: "요청서", count: 2 },
            ]}
          />
          <div style={{ marginTop: 20 }}>
            <TabPanel id="design-tabs" value={tab}>
              {tab === "table" && (
                <DataTable
                  columns={[
                    { key: "s", header: "판단", width: 140, render: (r: Rec) => <DecisionChip decision={r.state} /> },
                    { key: "a", header: "시각", width: 140, render: (r) => <span className="sj-caption">{r.at}</span> },
                    { key: "t", header: "공지", render: (r) => <b>{r.title}</b> },
                    { key: "r", header: "이유", render: (r) => <span className="sj-caption">{r.reason}</span> },
                  ]}
                  rows={RECORDS}
                  rowKey={(r) => r.at}
                  rowLabel={(r) => `${r.title} 열기`}
                  onRowClick={(r) => showToast(`${r.title} 열기`)}
                />
              )}
              {tab === "report" && (
                <div style={{ display: "grid", gap: 16 }}>
                  <Stats>
                    <Stat value={formatMoney(1920000)} label="아직 받지 못한 수업" />
                    <Stat value={formatMoney(1600000)} label="앞으로 낼 할부 원금" />
                  </Stats>
                  <Callout>두 금액은 기준이 달라 더하지 않아요. 요청서에는 각각 따로 적어요.</Callout>
                </div>
              )}
              {tab === "draft" && (
                <DataTable
                  columns={[
                    { key: "k", header: "요청서", render: (r: Rec2) => <b>{r.kind}</b> },
                    { key: "t", header: "받는 곳", render: (r) => r.to },
                    { key: "s", header: "상태", width: 140, render: (r) => <Chip tone={r.state === "작성 중" ? "due" : "silent"}>{r.state}</Chip> },
                    { key: "a", header: "수정 시각", width: 150, render: (r) => <span className="sj-caption">{r.at}</span> },
                  ]}
                  rows={DRAFTS}
                  rowKey={(r) => r.kind}
                  rowLabel={(r) => `${r.kind} 열기`}
                  onRowClick={(r) => showToast(`${r.kind} 열기`)}
                />
              )}
            </TabPanel>
          </div>
        </Section>

        <Section id="forms" eyebrow="06 / 입력 · 드롭다운" title="열린 상태도 같은 규격">
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(280px,1fr))", gap: 16 }}>
            <TextField label="받는 곳" defaultValue="카드사 고객센터 · 할부 항변 접수" />
            <Dropdown label="보낼 곳 · 한 줄형" options={DESTS} value={dest} onChange={setDest} />
            <TextField label="결제 금액" defaultValue="1,600,00" error="금액을 다시 확인해 주세요." />
            <Dropdown label="결제 방식 · 두 줄형" options={PAYMENTS} value={pay} onChange={setPay} />
            <TextArea label="내용 · 직접 고칠 수 있어요" value={body} onChange={(e) => setBody(e.target.value)} />
          </div>
        </Section>

        <Section id="consult" eyebrow="07 / 상담 테이블" title="서류를 내 쪽으로 돌려놓고 짚어 주는 화면">
          <ConsultTable
            onDone={() => showToast("분석 보고서로 이동")}
            papers={[
              {
                meta: "센터 공지 · 센터 단톡방",
                metaRight: "12월 14일 17:48",
                blocks: [{ text: "회원님들께 안내드립니다. 당 센터는 내부 사정으로 2026년 12월 15일(화)부로 운영을 종료합니다.", mark: 1, highlight: true }],
              },
              {
                meta: "이용 계약서 · CT-A",
                metaRight: "3쪽",
                blocks: [
                  { heading: "제7조(환급)", text: "회원은 잔여 횟수에 대하여 실제 결제금액을 기준으로 환급을 요청할 수 있다.", mark: 2, highlight: true },
                  { heading: "제8조(위약금)", text: "회원의 사정으로 계약을 해지하는 경우 이용료의 10%를 위약금으로 공제한다." },
                  { heading: "제9조(휴·폐업)", text: "센터는 휴업 또는 폐업 시 예정일 7일 전까지 회원에게 통지한다.", mark: 3, highlight: true },
                ],
              },
              {
                meta: "이용 계약서 · CT-A",
                metaRight: "4쪽",
                blocks: [{ heading: "제10조(보증보험)", text: "조항 내용이 비어 있어요.", mark: 4 }],
              },
            ]}
            notes={[
              { title: "종료까지 하루 전에 알렸어요", body: "공지는 12월 14일, 종료는 12월 15일이에요. 계약서 제9조는 7일 전, 표준약관은 14일 전 통지를 정하고 있어요.", warn: true },
              { title: "환급은 실제 결제한 240만 원 기준이에요", body: "40회 중 32회가 남아 아직 받지 못한 수업은 192만 원이에요. 실제 환급액은 아직 정해지지 않았어요." },
              { title: "계약서의 통지 약속도 지키지 않았어요", body: "계약서는 7일 전 통지를 약속했어요. 요청서에 이 조항을 근거로 적어 뒀어요.", warn: true },
              { title: "보증보험은 가입 여부를 확인해야 해요", body: "계약서 제10조가 비어 있어서 가입했는지 알 수 없어요. 센터나 보증기관에 따로 확인해야 해요." },
            ]}
          />
        </Section>

        <Section id="report" eyebrow="08 / 요건 · 타임라인" title="조사한 흔적을 보여 주는 블록">
          <RequirementRow status="ok" title="신용카드 할부 거래" basis="결제 내역 2건 확인" />
          <RequirementRow status="no" title="현금 결제" basis="결제 내역은 신용카드 2건뿐이에요" />
          <RequirementRow status="ask" title="보증보험 가입 여부" basis="4쪽 제10조가 비어 있어요 · 조항이 없다고 미가입은 아니에요" />
          <RequirementRow status="ask" title="할부 기간 요건" basis="할부거래법 원문 확인 중 · 숫자로 표시하지 않아요" />
          <div style={{ marginTop: 20 }}>
            <Timeline
              points={[
                { date: "9월 20일", label: "계약", state: "done" },
                { date: "11월 25일", label: "마지막 납부", state: "done" },
                { date: "12월 14일", label: "종료 공지", state: "done" },
                { date: "12월 15일", label: "종료 예정", state: "done" },
                { date: "12월 25일", label: "다음 카드 청구", state: "due" },
              ]}
            />
          </div>
        </Section>

        <Section id="progress" eyebrow="09 / 진행 · 체크리스트" title="지금 무엇을 읽고 있는지">
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(300px,1fr))", gap: 24 }}>
            <ProgressSteps
              steps={[
                { event: "event.received", label: "A필라테스 연남점 공지를 받았어요", state: "done" },
                { event: "precheck.done", label: "이전 기록과 비교했어요", state: "done" },
                { event: "contract.read", label: "계약서 3쪽 환급·휴폐업 조항을 읽었어요", state: "done" },
                { event: "rules.search", label: "할부 거래와 환급 기준 원문을 찾았어요", state: "run" },
                { event: "verify.done", label: "금액과 요건을 다시 계산했어요", state: "wait" },
              ]}
            />
            <Checklist
              items={[
                { label: "계약서", checked: true, meta: "자동 첨부" },
                { label: "결제 내역", checked: true, meta: "자동 첨부" },
                { label: "이체 확인증", checked: false, action: <Button size="sm" variant="secondary">올리기</Button> },
              ]}
            />
          </div>
        </Section>

        <Section id="overlay" eyebrow="10 / 시트 · 토스트 · 업로드" title="외부로 나가는 행동은 시트를 거칩니다">
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <Button onClick={() => setSheet(true)} icon="send">모의 발송 확인 창 열기</Button>
            <Button variant="secondary" onClick={() => showToast("모의 발송함에 저장했어요.")}>토스트 보기</Button>
          </div>
          <div style={{ marginTop: 16 }}>
            <Upload onFiles={(f) => showToast(`${f.length}개 파일을 받았어요.`)} notice="데모: 계약서 인식 대신 미리 입력된 값이 채워져요." />
          </div>
          <Sheet
            open={sheet}
            onClose={() => setSheet(false)}
            title="카드사 할부 지급 거절 요청서를 모의 발송할까요?"
            footer={
              <>
                <Button variant="secondary" style={{ flex: 1 }} onClick={() => setSheet(false)}>다시 볼게요</Button>
                <Button
                  style={{ flex: 1 }}
                  onClick={() => {
                    setSheet(false);
                    showToast("모의 발송함에 저장했어요. 처리 기록에서 확인할 수 있어요.");
                  }}
                >
                  모의 발송하기
                </Button>
              </>
            }
          >
            <p className="sj-caption">{MOCK_SEND_NOTICE}</p>
          </Sheet>
        </Section>

        <Section id="icons" eyebrow="11 / 아이콘" title="24px 격자 · 선 1.75px · 둥근 끝">
          <div style={{ display: "flex", flexWrap: "wrap", gap: 14 }}>
            {ICON_NAMES.map((n) => (
              <div key={n} style={{ width: 76, textAlign: "center" }}>
                <div style={{ height: 44, display: "flex", alignItems: "center", justifyContent: "center", border: "1px solid var(--line)", borderRadius: 8 }}>
                  <Icon name={n} />
                </div>
                <div className="sj-caption sj-mute" style={{ marginTop: 4, fontSize: 11.5 }}>{n}</div>
              </div>
            ))}
          </div>
        </Section>
      </main>
      {toast && (
        <div style={{ position: "fixed", left: "50%", bottom: 96, transform: "translateX(-50%)", zIndex: 60 }}>
          <Toast>{toast}</Toast>
        </div>
      )}
    </div>
  );
}
