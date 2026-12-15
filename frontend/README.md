# 프론트엔드 — 선결제 지킴이 화면

담당: UX/UI 역할 (파트 ui) · Next.js 16 (App Router) · React 19 · Tailwind 4

> 이 Next.js는 버전이 새로워 예전 자료와 다른 점이 있습니다. 코드를 쓰기 전에 [`AGENTS.md`](AGENTS.md) 안내대로 `node_modules/next/dist/docs/`를 먼저 확인하세요.

## 화면 기준

- 화면·문구 기준: 팀 기획안 v1.2의 10~12쪽 (상담 테이블, 사건 분석 보고서 8블록, 상태별 화면, 문구 원칙)
- 클릭형 시안: 팀이 만든 프로토타입 (팀 채널 공유 링크). 공개 레포라서 링크는 여기 적지 않습니다
- 화면에는 ACTION · SILENT · HOLD 대신 **준비했어요 · 조용히 확인했어요 · 확인이 더 필요해요**를 씁니다
- 요청서 발송은 **모의 발송함**입니다. 실제로 보내는 것처럼 보이지 않게 발송 확인 창과 기록에 표시합니다

## 폴더 (예정)

지금은 `app/page.tsx`에 샘플 화면만 있습니다. 아래 구조로 채워 갑니다.

```
app/
  page.tsx               홈 · 확인할 일
  cases/[id]/page.tsx    사건 상세: 상담 테이블 · 분석 보고서 · 요청서 탭
  passes/page.tsx        내 이용권 (계약서 · 결제 · 이용 기록, 결제 방식 바꾸기 = S05)
  notices/page.tsx       공지함 · 공지 전달하기
  records/page.tsx       처리 기록 (조용히 확인한 일 · 확인이 더 필요한 일 · 보낸 요청)
components/              상담 테이블, 보고서 블록, 요청서 편집기, 공용 UI
lib/
  api.ts                 백엔드 호출 (NEXT_PUBLIC_API_URL)
  types.ts               backend/app/schemas 와 같은 필드 이름
```

- 진행 단계 표시(SSE) 이벤트 이름은 백엔드와 1:1로 맞춥니다: `event.received`, `precheck.done`, `contract.read`, `rules.search`, `verify.done`, `draft.ready`
- 백엔드가 붙기 전에는 `data/fixtures/`의 가상 데이터로 화면을 만들어도 됩니다

## 디자인 시스템

- 스타일 가이드: `/design` 페이지 · 규칙: [`docs/design/design-system.md`](../docs/design/design-system.md)
- 컴포넌트는 `components/ui`에서 가져와 씁니다 (`import { Button, DataTable } from "@/components/ui"`). 레이아웃만 Tailwind로 잡습니다
- 색은 토큰 이름으로: `bg-brand`, `text-ink-sub`, `border-line` (원본 `styles/tokens.css`)
- 흰 종이 톤 고정입니다. 다크 모드를 따로 두지 않습니다

## 실행

```bash
cp .env.example .env.local   # NEXT_PUBLIC_API_URL=http://localhost:8000
npm install
npm run dev                  # http://localhost:3000
npm run lint && npm run build
```
