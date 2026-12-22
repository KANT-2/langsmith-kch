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
// 아래 숫자·업체는 모두 가상 예제(민지, A필라테스 연남점)입니다.

// RC5 공통 토큰은 styles/rc5.css에서 최종 적용합니다.
const COLORS = [
  ["forest-700", "Forest 700", "브랜드 · 주요 버튼"],
  ["forest-950", "Forest 950", "다크 카드"],
  ["forest-500", "Forest 500", "진행 · 확인"],
  ["mint-100", "Mint 100", "면 · 칩"],
  ["mint-50", "Mint 50", "선택 배경"],
  ["lime", "Lime", "캐릭터 · 강조점"],
  ["coral", "Coral", "기한 · 주의"],
  ["coral-ink", "Coral ink", "주의 글자 (AA)"],
  ["amber", "Amber", "보류 · HOLD"],
  ["amber-ink", "Amber ink", "보류 글자 (AA)"],
  ["red", "Red", "오류 · P0"],
   ["bg", "Background", "앱 배경"],
  ["bg-2", "보조 배경", "요약 · 입력 영역"],
  ["line", "구분선", "목록 · 섹션"],
  ["amber-100", "보류 배경", "확인 대기"],
  ["ink", "Ink", "본문"],
  ["ink-3", "Ink 3", "보조 글자"],
] as const;

// 기존 화면이 쓰는 이름 → v1.5 값. 이름은 그대로라 화면 코드는 고치지 않아도 돼요.
const ALIASES = [
  ["--brand", "--forest-700", "주 버튼 · 현재 메뉴 · 큰 숫자"],
  ["--brand-strong", "--forest-800", "주 버튼 hover"],
  ["--brand-tint", "--mint-100", "준비했어요 칩 · 완료 배너"],
  ["--surface", "--card (#FFFFFF)", "카드 · 표"],
  ["--surface-2", "--bg-2 (#F7F8F5)", "표 머리칸 · 강조 박스"],
  ["--ink-sub", "--ink-3", "설명문 · 비활성 탭"],
  ["--ink-mute", "--ink-4", "시각 · 쪽 번호"],
  ["--line", "#E6E9E3", "괘선 · 테두리"],
  ["--due / --due-tint", "--coral-ink / --coral-100", "기한 · 위험"],
  ["--hold / --hold-tint", "--amber-ink / --amber-100", "보류 · 확인 필요 (새 이름)"],
  ["--quiet / --quiet-tint", "--ink-3 / --bg-2", "조용히 확인했어요 칩"],
  ["--danger", "--red", "오류"],
  ["--highlight", "#FFE3A3", "근거 문장 형광펜"],
  ["--radius-sm · md · lg · xl · sheet", "4 · 4 · 8 · 8 · 8px", "목록은 구분선으로 나눠요"],
  ["--shadow-pop / --shadow-sheet", "--sh-2 / --sh-3", "드롭다운 · 시트"],
] as const;

const RADII = [
  ["--r-xs", "4px", "작은 칩 · 입력 안 요소"],
  ["--r-sm", "4px", "작은 카드"],
  ["--r-md", "8px", "버튼 · 원문 종이"],
  ["--r-lg", "8px", "카드 · 목록"],
  ["--r-xl", "8px", "바텀시트 위 모서리"],
] as const;

const SHADOWS = [
  ["--sh-1", "카드 기본"],
  ["--sh-2", "누를 수 있는 카드 hover · 드롭다운"],
  ["--sh-3", "시트 · 떠 있는 패널"],
] as const;

const SPACING = [
  ["4px 그리드", "모든 간격은 4의 배수"],
  ["화면 좌우 20", "--g"],
  ["카드 안 16", "--sp"],
  ["카드 사이 12", "--gap"],
  ["섹션 사이 28", "--section-gap"],
  ["주 버튼 높이 52", "--btn-h · 작은 버튼 최소 44"],
  ["하단 고정 버튼", "홈 인디케이터 위 34"],
] as const;

const TYPE = [
  ["sj-display", "히어로 제목 · 28px 700(원본 800)", "약속은 제가 챙길게요"],
  ["sj-title", "섹션 제목 · 20px 700", "남은 이용권 32회"],
  ["sj-subtitle", "카드 제목 · 17px 700", "환급 조항이 있어요"],
  ["sj-lead", "본문 · 15px", "확인된 숫자만 보여 드려요. 미확인은 0원이라는 뜻이 아니에요."],
  ["sj-eyebrow", "소제목 · 13px 600", "01 / 확인할 일"],
  ["sj-caption", "캡션 · 13px", "12월 14일 17:48 · 출처 · 시간"],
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
  { to: "카드사 고객센터", kind: "할부 항변 요청서", state: "모의 보낸 편지함", at: "12월 14일 18:20" },
  { to: "A필라테스 연남점", kind: "환급 요청서", state: "작성 중", at: "12월 14일 18:12" },
];
type Rec2 = { to: string; kind: string; state: string; at: string };

const PAYMENTS = [
  { value: "A", label: "신용카드 6개월 할부", description: "8회 이용 · 2회 납부" },
  { value: "B", label: "신용카드 2개월 할부", description: "8회 이용 · 완납" },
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
        userName="민지 님"
        today="2026.12.14 월요일"
        current="/"
        action={<Button variant="outline" size="sm">+ 공지 전달하기</Button>}
      />
      <main style={{ maxWidth: 1120, margin: "0 auto", padding: "32px 24px 64px" }}>
        <SectionHeader
          level="display"
          eyebrow="디자인 시스템 / v1.5 · RC5"
          title="떼돈 디자인 시스템"
          lead="흰 바탕에 중요한 행동만 진한 녹색으로 표시해요. 코랄은 기한·위험에만, 앰버는 보류에만, 빨강은 오류에만 써요. 본문·보조·주의·보류 글자색은 흰 바탕과 앱 바탕에서 모두 대비 4.5:1 이상이에요. 토큰은 styles/tokens.css와 styles/rc5.css, 컴포넌트는 components/ui, 규칙은 docs/design/design-system.md에 있어요."
        />

        <Section id="color" eyebrow="01 / 색" title="색은 의미로만 씁니다">
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill,minmax(160px,1fr))", gap: 12 }}>
            {COLORS.map(([v, n, u]) => (
              <div key={v} className="sj-stat" style={{ padding: 0, overflow: "hidden", borderRadius: "var(--r-md)" }}>
                <div style={{ height: 56, background: `var(--${v})`, borderBottom: "1px solid var(--line)" }} />
                <div style={{ padding: "10px 12px" }}>
                  <div style={{ fontWeight: 700, fontSize: 14 }}>{n}</div>
                  <div className="sj-caption">--{v}</div>
                  <div className="sj-caption sj-mute">{u}</div>
                </div>
              </div>
            ))}
          </div>
        </Section>

        <Section id="alias" eyebrow="02 / 이름 연결" title="기존 이름은 그대로, 값만 v1.5로">
          <DataTable
            columns={[
              { key: "old", header: "화면이 쓰는 이름", width: 260, render: (r: (typeof ALIASES)[number]) => <code>{r[0]}</code> },
              { key: "new", header: "v1.5 값", width: 260, render: (r) => <code>{r[1]}</code> },
              { key: "use", header: "쓰는 곳", render: (r) => <span className="sj-caption">{r[2]}</span> },
            ]}
            rows={[...ALIASES]}
            rowKey={(r) => r[0]}
          />
        </Section>

        <Section id="type" eyebrow="03 / 글자" title="Pretendard, 본문 500 · 라벨 600~700 · 제목 700~800">
          <DataTable
            columns={[
              { key: "spec", header: "규격", width: 200, render: (r: (typeof TYPE)[number]) => <span className="sj-caption">{r[1]}</span> },
              { key: "ex", header: "예시", render: (r) => <span className={r[0]}>{r[2]}</span> },
            ]}
            rows={[...TYPE]}
            rowKey={(r) => r[0]}
          />
        </Section>

        <Section id="space" eyebrow="04 / 여백 · 모서리 · 그림자" title="4px 그리드와 구분선 중심의 화면">
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(min(300px,100%),1fr))", gap: 24 }}>
            <DataTable
              columns={[
                { key: "k", header: "여백", render: (r: (typeof SPACING)[number]) => <b>{r[0]}</b> },
                { key: "v", header: "토큰", render: (r) => <span className="sj-caption">{r[1]}</span> },
              ]}
              rows={[...SPACING]}
              rowKey={(r) => r[0]}
            />
            <div style={{ display: "grid", gap: 12 }}>
              {RADII.map(([t, v, u]) => (
                <div key={t} style={{ display: "flex", alignItems: "center", gap: 14 }}>
                  <div style={{ width: 64, height: 44, flex: "none", background: "var(--mint-100)", border: "1.5px solid var(--mint-300)", borderRadius: `var(${t})` }} />
                  <div>
                    <div style={{ fontWeight: 700, fontSize: 14 }}><code>{t}</code> · {v}</div>
                    <div className="sj-caption sj-mute">{u}</div>
                  </div>
                </div>
              ))}
            </div>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(min(200px,100%),1fr))", gap: 20, marginTop: 24, padding: 24, background: "var(--bg)", borderRadius: "var(--r-lg)" }}>
            {SHADOWS.map(([t, u]) => (
              <div key={t} style={{ background: "var(--card)", borderRadius: "var(--r-lg)", padding: 20, boxShadow: `var(${t})` }}>
                <div style={{ fontWeight: 700, fontSize: 14 }}><code>{t}</code></div>
                <div className="sj-caption sj-mute">{u}</div>
              </div>
            ))}
          </div>
        </Section>

        <Section id="actions" eyebrow="05 / 버튼 · 칩" title="행동은 동사로, 상태는 칩으로">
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
            <Chip tone="hold">보류</Chip>
            <Chip tone="silent">모의 보낸 편지함</Chip>
          </div>
        </Section>

        <Section id="numbers" eyebrow="06 / 숫자 · 강조" title="큰 숫자는 기준과 함께">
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
            <Banner tone="done" title="모의 보낸 편지함에 저장했어요.">{MOCK_SEND_NOTICE}</Banner>
            <Banner tone="quiet" title="알릴 일이 없어 조용히 확인했어요.">남은 회차가 없어 준비할 일이 없었어요.</Banner>
          </div>
        </Section>

        <Section id="table" eyebrow="07 / 표 · 탭" title="목록은 문서의 표로">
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

        <Section id="forms" eyebrow="08 / 입력 · 드롭다운" title="열린 상태도 같은 규격">
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(min(280px,100%),1fr))", gap: 16 }}>
            <TextField label="받는 곳" defaultValue="카드사 고객센터 · 할부 항변 접수" />
            <Dropdown label="보낼 곳 · 한 줄형" options={DESTS} value={dest} onChange={setDest} />
            <TextField label="결제 금액" defaultValue="1,600,00" error="금액을 다시 확인해 주세요." />
            <Dropdown label="결제 방식 · 두 줄형" options={PAYMENTS} value={pay} onChange={setPay} />
            <TextArea label="내용 · 직접 고칠 수 있어요" value={body} onChange={(e) => setBody(e.target.value)} />
          </div>
        </Section>

        <Section id="consult" eyebrow="09 / 상담 테이블" title="서류를 내 쪽으로 돌려놓고 짚어 주는 화면">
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

        <Section id="report" eyebrow="10 / 요건 · 타임라인" title="조사한 흔적을 보여 주는 블록">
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

        <Section id="progress" eyebrow="11 / 진행 · 체크리스트" title="지금 무엇을 읽고 있는지">
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(min(300px,100%),1fr))", gap: 24 }}>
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

        <Section id="overlay" eyebrow="12 / 시트 · 토스트 · 업로드" title="외부로 나가는 행동은 시트를 거칩니다">
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <Button onClick={() => setSheet(true)} icon="send">모의 발송 확인 창 열기</Button>
            <Button variant="secondary" onClick={() => showToast("모의 보낸 편지함에 저장했어요.")}>토스트 보기</Button>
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
                    showToast("모의 보낸 편지함에 저장했어요. 처리 기록에서 확인할 수 있어요.");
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

        <Section id="icons" eyebrow="13 / 아이콘" title="24px 격자 · 선 1.75px · 둥근 끝">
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
