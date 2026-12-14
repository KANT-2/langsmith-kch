import sys

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

OUT = sys.argv[1]
pdfmetrics.registerFont(TTFont("Malgun", "C:/Windows/Fonts/malgun.ttf"))
pdfmetrics.registerFont(TTFont("MalgunBd", "C:/Windows/Fonts/malgunbd.ttf"))

INK = colors.HexColor("#1f2430")
MUTED = colors.HexColor("#5b6272")
LINE = colors.HexColor("#d9dde5")
HEAD = colors.HexColor("#eef1f6")
ACCENT = colors.HexColor("#2f5bd3")
OK = colors.HexColor("#e3f4e8")
PART = colors.HexColor("#fff4d6")
NO = colors.HexColor("#f6f7f9")

base = dict(fontName="Malgun", textColor=INK, leading=14, fontSize=9.5, alignment=TA_LEFT)
S = {
    "title": ParagraphStyle("title", **{**base, "fontName": "MalgunBd", "fontSize": 20, "leading": 26}),
    "sub": ParagraphStyle("sub", **{**base, "textColor": MUTED, "fontSize": 10}),
    "h1": ParagraphStyle("h1", **{**base, "fontName": "MalgunBd", "fontSize": 14, "leading": 20, "textColor": ACCENT, "spaceBefore": 8, "spaceAfter": 6}),
    "h2": ParagraphStyle("h2", **{**base, "fontName": "MalgunBd", "fontSize": 11, "leading": 16, "spaceBefore": 8, "spaceAfter": 4}),
    "p": ParagraphStyle("p", **base),
    "small": ParagraphStyle("small", **{**base, "fontSize": 8.5, "leading": 12, "textColor": MUTED}),
    "cell": ParagraphStyle("cell", **{**base, "fontSize": 8.5, "leading": 11.5}),
    "cellb": ParagraphStyle("cellb", **{**base, "fontName": "MalgunBd", "fontSize": 8.5, "leading": 11.5}),
    "bul": ParagraphStyle("bul", **{**base, "leftIndent": 10, "bulletIndent": 0}),
}


def P(t, s="p"):
    return Paragraph(t, S[s])


def bullets(items):
    return [Paragraph(t, S["bul"], bulletText="•") for t in items]


def table(rows, widths, header=True, fills=None):
    data = [[c if not isinstance(c, str) else P(c, "cellb" if (header and i == 0) else "cell") for c in r] for i, r in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    st = [
        ("GRID", (0, 0), (-1, -1), 0.5, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        st.append(("BACKGROUND", (0, 0), (-1, 0), HEAD))
    for (r, color) in fills or []:
        st.append(("BACKGROUND", (0, r), (-1, r), color))
    t.setStyle(TableStyle(st))
    return t


W = A4[0] - 36 * mm


def footer(c, d):
    c.saveState()
    c.setFont("Malgun", 8)
    c.setFillColor(MUTED)
    c.drawString(18 * mm, 10 * mm, "langsmith-kch · 진행 요약 · 2026-12-14")
    c.drawRightString(A4[0] - 18 * mm, 10 * mm, f"{d.page}")
    c.restoreState()


story = []

# ---------- 1. 한눈에 보기
story += [
    P("langsmith-kch 진행 요약", "title"),
    P("Advanced RAG 기반 Personal AI Agent · 수업 프로젝트(4) + 2026 LangChain Personal Agent Hackathon", "sub"),
    P("2026-12-14(월) 기준 · github.com/KANT-2/langsmith-kch", "sub"),
    Spacer(1, 10),
    P("한눈에 보기", "h1"),
]
story.append(table([
    ["항목", "상태"],
    ["레포 · 팀원 접근", "완료. KANT-2/langsmith-kch (Public). 팀원 2명 이미 조직 멤버라 바로 clone·push 가능"],
    ["앱 뼈대", "완료. 백엔드(FastAPI + LangGraph 샘플), 프론트(Next.js 샘플 화면), CI 통과"],
    ["AI 협업 체계", "완료. Claude ↔ GPT 상호 검토(ai-review 브랜치, main과 분리). 리뷰 2건, 결정 11건"],
    ["PR #1 (샘플 버그 수정)", "GPT APPROVE. 사용자 머지 대기"],
    ["수업 실습 로드맵 20단계", "완료 0 · 일부 5 · 미착수 15 — 지금까지는 20단계 이전의 공통 인프라"],
    ["가장 급한 결정", "① 주제 한 문장 ② OpenAI·LangSmith 키 (12/16 오전까지) ③ 배포처"],
], [38 * mm, W - 38 * mm]))
story += [
    Spacer(1, 8),
    P("주요 마감", "h2"),
]
story.append(table([
    ["날짜", "내용"],
    ["12/16 (수)", "원문 인용이 있는 첫 답변 + 첫 LangSmith Trace"],
    ["12/17 (목)", "최소 기능 공개 배포"],
    ["12/21 (월) 20:00", "공모전 제출 마감 (수업보다 빠름)"],
    ["12/24 (목) 15:00", "최종 발표 — 배포 서비스 라이브 데모"],
], [38 * mm, W - 38 * mm]))

# ---------- 2. 한 일
story += [P("오늘 한 일", "h1")]
story.append(table([
    ["#", "작업", "결과"],
    ["1", "로컬 폴더 · GitHub 레포 생성", "로컬 dev/langsmith-kch, KANT-2/langsmith-kch (Public). 라벨(영역별·S01~S07), 이슈·PR 템플릿, 토픽"],
    ["2", "백엔드 뼈대", "Python 3.12 + FastAPI + uv. LangChain 1.6 · LangGraph 1.3 · Deep Agents 0.7 · LangSmith · langchain-openai · Postgres 패키지 설치. /health, 샘플 이벤트 API"],
    ["3", "샘플 판단 그래프", "LLM 없이 규칙으로 ACTION / SILENT / HOLD 분기. 중복·이전 버전 차단. 테스트 5개 → 8개"],
    ["4", "프론트 뼈대", "Next.js 16 샘플 화면: 사건 보내기 → 판단 배지. 브라우저에서 백엔드 연결 확인"],
    ["5", "Docker · CI", "pgvector Postgres + 백엔드 compose, Dockerfile. GitHub Actions(ruff · pytest · eslint · build) 통과"],
    ["6", "README", "기술 스택, 실행 방법(WSL 우회 포함), 협업 규칙, 일정, 시나리오 결과표 양식"],
    ["7", "Claude ↔ GPT 검토 체계", "ai-review 브랜치: 규칙, 작업 점유표, 리뷰 스레드, 결정 기록, 사용자 판단 요청, GPT 인수인계·프롬프트 모음"],
    ["8", "샘플 버그 수정 (PR #1)", "중복으로 SILENT가 한 번 나온 뒤 새 버전도 SILENT가 되던 버그. 회귀 테스트로 재현 후 수정. GPT 3라운드 끝에 APPROVE"],
    ["9", "팀원 노트 · 로드맵 판단", "‘타이리 + Deep Agents’ 노트 판단(GPT와 교차 검토), 실습 로드맵 20단계 대비 진행 점검"],
], [8 * mm, 40 * mm, W - 48 * mm]))

story.append(PageBreak())

# ---------- 3. 구조와 환경
story += [P("기술 스택과 구조", "h1")]
story.append(table([
    ["영역", "사용", "상태"],
    ["백엔드", "Python 3.12 · FastAPI · uv", "뼈대 완료"],
    ["에이전트", "LangChain · LangGraph · Deep Agents (LLM: OpenAI)", "설치·샘플 그래프만"],
    ["추적·평가", "LangSmith", "키 미연결"],
    ["DB", "Postgres + pgvector (검색·체크포인트·이력·모의 발송함)", "compose 파일만, 미검증"],
    ["프론트", "Next.js → Vercel", "뼈대 완료, 미배포"],
    ["백엔드 배포", "Docker 이미지 → Render / Railway / Fly.io", "미정"],
], [24 * mm, 90 * mm, W - 114 * mm]))
story += [Spacer(1, 6), P("레포 구조 (발제 STEP과 대응)", "h2")]
story.append(table([
    ["폴더", "역할"],
    ["backend/app/events", "STEP 1 이벤트 수신 · 버전 비교 · 중복 방지 (빈 자리)"],
    ["backend/app/rag", "STEP 2–3 적재 · 분할 · 색인 · 검색 도구 (빈 자리)"],
    ["backend/app/graph", "STEP 4 상태 · ACTION/SILENT/HOLD 분기 (샘플 있음)"],
    ["backend/app/agents", "STEP 5 Deep Agents (빈 자리)"],
    ["backend/app/approval", "STEP 7 승인·거절 · 모의 발송함 (빈 자리)"],
    ["frontend", "공개 체험 화면 (샘플 있음)"],
    ["data · eval · docs", "원문 자료·예제 이벤트 / LangSmith 데이터셋·실험 / 설계·실행 기록·기여 기록"],
], [38 * mm, W - 38 * mm]))
story += [Spacer(1, 6), P("로컬 환경 주의사항", "h2")]
story += bullets([
    "이 PC는 Windows 스마트 앱 컨트롤이 LangGraph 의존성(meteorjson) DLL을 차단 → <b>백엔드는 WSL(Ubuntu)에서 실행</b>. 보안 설정은 건드리지 않음",
    "Docker Desktop이 켜지자마자 종료됨 → docker compose 미검증",
    "GPT 실행 환경은 WSL 접근이 막혀 있음 → 리뷰 시 GitHub CI 로그를 독립 증거로 사용(D-010, D-011)",
    "작업 폴더 분리: main(기준, 작업 금지) / langsmith-kch-claude / langsmith-kch-gpt / langsmith-kch-review",
])

# ---------- 4. AI 협업
story += [P("Claude ↔ GPT 상호 검토", "h1")]
story += bullets([
    "검토 기록은 <b>ai-review 브랜치</b>(main과 히스토리 분리, main에 머지 금지)",
    "흐름: 작업 점유 등록 → 브랜치·PR → 리뷰 요청서 → 상대 AI가 실행·반례·증거로 리뷰 → 답변 → 2라운드 안에 합의 못 하면 사용자 판단 → <b>머지는 사용자</b>",
    "판정: APPROVE / REQUEST_CHANGES / BLOCK(실제 결함) / 보류(미검증)",
])
story += [Spacer(1, 6), P("리뷰 결과", "h2")]
story.append(table([
    ["리뷰", "대상", "진행", "현재 판정"],
    ["001", "초기 스캐폴드", "R1 BLOCK(검증 불가) → R2 REQUEST_CHANGES", "세션 키 충돌·guest 공유는 공개 배포 전 샘플 삭제로 처리 (BOARD #3)"],
    ["002", "PR #1 버그 수정", "R1 BLOCK → R2 보류(미검증) → 규칙 개정 → R3", "APPROVE · 사용자 머지 대기"],
    ["노트", "팀원 ‘타이리’ 노트", "Claude 판단 → GPT 의견 → Claude 재답변", "합의 완료 (공모전 공식 페이지 GPT가 확인)"],
], [14 * mm, 30 * mm, 62 * mm, W - 106 * mm]))
story += [Spacer(1, 6)]
story.append(KeepTogether([P("결정 기록 (DECISIONS.md)", "h2"), table([
    ["ID", "결정"],
    ["D-001~003", "백엔드 Python+FastAPI+uv · 프론트 Next.js→Vercel · DB는 Postgres+pgvector 하나로"],
    ["D-004~005", "LLM은 OpenAI(키는 마지막) · 백엔드는 컨테이너 호스팅(배포처 미정)"],
    ["D-006", "이 PC에서 백엔드는 WSL 실행"],
    ["D-007", "이력은 Postgres 테이블(유일성·트랜잭션), 실행 흐름·승인 대기는 Postgres 체크포인트"],
    ["D-008", "서버 발급 게스트 세션 ID, 문자열 결합 키 금지, 두 브라우저 격리 테스트 필수"],
    ["D-009", "같은 사건이라도 사용자 상태가 바뀌면 다시 판단 (S05 개인화)"],
    ["D-010~011", "리뷰 판정에 보류(미검증) 추가, GitHub CI(PR 병합 커밋 포함)를 독립 증거로 인정"],
], [22 * mm, W - 22 * mm])]))

story.append(Spacer(1, 4))

# ---------- 5. 로드맵
story += [
    P("수업 실습 로드맵 20단계 대비 진행", "h1"),
    P("SafetyMate 20단계 실습(SS01 Lab Map)은 발제 STEP 1~7과 1:1로 대응한다. 우리 주제에 같은 순서로 적용하면 된다. "
      "✅ 완료 · 🟡 일부(준비 또는 샘플 수준) · ❌ 미착수", "small"),
    Spacer(1, 4),
]
rm = [
    ("STAGE 1 근거 검색 준비", None),
    ("01 공공 PDF 수집", "❌", "주제 미정. 자료 출처표 양식만"),
    ("02 문서 로딩", "❌", ""),
    ("03 청킹 (문서 ID·쪽 번호 보존)", "❌", ""),
    ("04 임베딩", "❌", "OpenAI 키 필요"),
    ("05 벡터 색인 (pgvector)", "🟡", "compose·패키지만, 실행 미검증"),
    ("06 유사도 검색", "❌", ""),
    ("STAGE 2 Deep Agent 조립", None),
    ("07 RAG 도구 만들기", "❌", ""),
    ("08 Deep Agent 생성 · Trace", "🟡", "설치·import 확인. 코드·Trace 없음, LangSmith 키 필요"),
    ("09 근거 기록 도구", "❌", ""),
    ("10 조립 (모델·도구 연결)", "❌", ""),
    ("STAGE 3 개인화와 판단", None),
    ("11 이벤트 사전 판단 (중복·정정·이전 버전)", "🟡", "샘플이 중복·이전 버전 차단. 정정 없음, 메모리 저장"),
    ("12 프로필 조회", "❌", "샘플의 ‘이미 신청 완료’ 플래그뿐"),
    ("13 전문 에이전트 위임", "❌", ""),
    ("14 판단 확정 ACTION/SILENT/HOLD", "🟡", "샘플 규칙 분기만 (근거·LLM 없음)"),
    ("STAGE 4 승인과 통합 검증", None),
    ("15 HITL 재개 값 구성", "❌", "저장 방식만 결정(D-007)"),
    ("16 SSE 스트리밍", "❌", ""),
    ("17 승인·거절 API", "❌", "Mock Outbox 없음"),
    ("18 보고서 출처 작성", "❌", ""),
    ("19 통합 화면 시연 (E01 승인·E08 거절)", "🟡", "샘플 화면만, 세션 격리 없음"),
    ("20 Single-call 비교", "❌", "LangSmith 비교 실험 소재"),
]
rows = [["단계", "판정", "근거 / 남은 것"]]
fills = []
for item in rm:
    if item[1] is None:
        rows.append([P(f"<b>{item[0]}</b>", "cell"), "", ""])
        fills.append((len(rows) - 1, HEAD))
    else:
        mark = {"✅": "완료", "🟡": "일부", "❌": "미착수"}[item[1]]
        rows.append([item[0], mark, item[2]])
        fills.append((len(rows) - 1, {"완료": OK, "일부": PART, "미착수": NO}[mark]))
t = table(rows, [70 * mm, 16 * mm, W - 86 * mm], fills=fills)
story.append(t)
story += [Spacer(1, 6), P("<b>합계: 완료 0 · 일부 5 · 미착수 15.</b> 지금까지 한 일은 20단계 이전의 공통 인프라(레포, CI, 앱 뼈대, 검토 체계)다.", "p")]

story.append(PageBreak())

# ---------- 6. 앞으로
story += [P("일정 배치 제안", "h1")]
story.append(table([
    ["날짜", "로드맵 단계", "발제 목표", "막는 것"],
    ["12/15 (화)", "01 자료 수집, 데이터·이벤트 설계, 평가 사례 초안", "아키텍처, 상태·분기", "주제 확정, 검색 대상 자료"],
    ["12/16 (수)", "02–08", "원문 인용 첫 답변, 첫 Trace", "OpenAI · LangSmith 키"],
    ["12/17 (목)", "06–07 결과를 공개 URL에", "최소 기능 공개 배포", "배포처·클라우드 DB"],
    ["12/18 (금)", "09–13", "Deep Agents 통합", ""],
    ["12/19–20", "11·14 실제 구현 (샘플 교체)", "자율 보완", ""],
    ["12/21 (월)", "15–19, 시나리오 S01–S07", "승인·예외 검증 · 공모전 마감 20:00", ""],
    ["12/22 (화)", "20 + LangSmith 비교 실험", "검색 품질 개선", ""],
], [22 * mm, 56 * mm, 52 * mm, W - 130 * mm]))
story += [Spacer(1, 6), P("주의: API 키 시점", "h2"),
          P("키 연결은 ‘마지막’으로 미뤄 두었지만, 로드맵상 04(임베딩)와 08(Trace)부터 키가 필요하다. "
            "<b>늦어도 12/16 오전</b>에는 OpenAI · LangSmith 키가 있어야 일정이 맞는다.", "p")]

story += [P("사용자 결정이 필요한 것", "h1")]
story.append(table([
    ["#", "결정", "비고"],
    ["1", "주제 한 문장", "팀원 노트 기준 ‘취준 비서’가 유력(기존 자산 있음 → 기존/신규 구분 필요)"],
    ["2", "팀원별 역할 · 담당 시나리오", "발제: 1인당 시나리오 1개 이상"],
    ["3", "OpenAI 모델 · 키, LangSmith 키", "12/16 오전까지"],
    ["4", "배포처 (Render / Railway / Fly.io), 클라우드 Postgres (Neon / Supabase)", "12/17 배포 목표"],
    ["5", "PR #1 머지", "GPT APPROVE 완료"],
    ["6", "main 브랜치 보호, 조직 권한 정리", "‘나중에’로 보류 중"],
], [8 * mm, 80 * mm, W - 88 * mm]))

story += [P("남은 위험", "h2")]
story += bullets([
    "팀원 PC 환경 미확인 — Windows면 같은 DLL 차단 가능 (README에 WSL 우회 안내)",
    "docker compose 미검증 — 로컬 DB 대안: WSL에 직접 설치 또는 클라우드 Postgres",
    "공개 배포 전 샘플 API 삭제 필수 (세션 격리 없음, D-008)",
    "ai-review 브랜치도 Public 레포라 외부에서 열람 가능",
])

doc = SimpleDocTemplate(OUT, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                        title="langsmith-kch 진행 요약 2026-12-14", author="langsmith-kch")
doc.build(story, onFirstPage=footer, onLaterPages=footer)
print("written", OUT)
