"""설명서 PDF(docs/submission/떼돈_설명서.pdf) 생성 스크립트 (reportlab).

    FONT_DIR=... IMG_DIR=... python build_manual.py out.pdf

폰트·이미지는 저장소에 넣지 않았어요. 내용을 고치면 숫자가 eval/README.md·실행 기록과 같은지 확인해 주세요.
"""
import sys
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Image, KeepTogether)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.fonts import addMapping

import os
D = os.environ.get("FONT_DIR", "fonts/")  # Pretendard(OFL) OTF를 TTF로 바꾼 파일 위치
pdfmetrics.registerFont(TTFont("P", D + "Pretendard-Regular.ttf"))
pdfmetrics.registerFont(TTFont("PB", D + "Pretendard-Bold.ttf"))
pdfmetrics.registerFont(TTFont("PS", D + "Pretendard-SemiBold.ttf"))
pdfmetrics.registerFont(TTFont("PX", D + "Pretendard-ExtraBold.ttf"))
addMapping("P", 0, 0, "P"); addMapping("P", 1, 0, "PB"); addMapping("P", 0, 1, "P"); addMapping("P", 1, 1, "PB")

FOREST = colors.HexColor("#1F5A3D"); MINT = colors.HexColor("#E6F3EA"); LINE = colors.HexColor("#B9D4C2")
INK = colors.HexColor("#1C2A22"); SUB = colors.HexColor("#4D5F55"); AMBER = colors.HexColor("#FFF6E5"); AMBERL = colors.HexColor("#E8C27A")
IMG = os.environ.get("IMG_DIR", "img/")
SHOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")  # 390px 화면 캡처 (키 없는 로컬 실행)
CODE_SHA = os.environ.get("CODE_SHA", "6c31c83")  # 평가·시험을 실제로 돌린 커밋  # frontend/public/characters/*.webp를 PNG로 바꾼 파일

base = ParagraphStyle("b", fontName="P", fontSize=9.4, leading=14, textColor=INK, spaceAfter=4)
small = ParagraphStyle("s", parent=base, fontSize=8, leading=11.5, textColor=SUB)
cell = ParagraphStyle("c", parent=base, fontSize=8.5, leading=12, spaceAfter=0)
cellb = ParagraphStyle("cb", parent=cell, fontName="PB")
h1 = ParagraphStyle("h1", parent=base, fontName="PX", fontSize=34, leading=40, textColor=FOREST, spaceAfter=6)
lead = ParagraphStyle("l", parent=base, fontName="PS", fontSize=14, leading=20, textColor=colors.HexColor("#2D4A3A"), spaceAfter=10)
h2 = ParagraphStyle("h2", parent=base, fontName="PX", fontSize=17, leading=22, textColor=FOREST, spaceAfter=2)
h3 = ParagraphStyle("h3", parent=base, fontName="PB", fontSize=11, leading=15, textColor=colors.HexColor("#223344"), spaceBefore=8, spaceAfter=4)
bul = ParagraphStyle("bu", parent=base, leftIndent=11, bulletIndent=2, spaceAfter=3)
W = A4[0] - 32 * mm

def P(t, s=base): return Paragraph(t, s)
def H2(t):
    return [P(t, h2), Table([[""]], colWidths=[W], rowHeights=[2], style=[("LINEABOVE", (0, 0), (-1, -1), 2, colors.HexColor("#8CC9A0"))]), Spacer(1, 6)]
def H3(t): return P(t, h3)
def B(items): return [Paragraph(i, bul, bulletText="•") for i in items]
def OL(items): return [Paragraph(i, bul, bulletText=f"{n}.") for n, i in enumerate(items, 1)]
def T(rows, widths=None, head=True, fs=None):
    st = cell if fs is None else ParagraphStyle("x", parent=cell, fontSize=fs, leading=fs + 3.4)
    stb = ParagraphStyle("xb", parent=st, fontName="PB")
    data = [[Paragraph(str(c), stb if (head and r == 0) else st) for c in row] for r, row in enumerate(rows)]
    n = len(rows[0]); widths = widths or [W / n] * n
    widths = [W * w for w in widths] if sum(widths) <= 1.01 else widths
    t = Table(data, colWidths=widths, repeatRows=1 if head else 0)
    style = [("GRID", (0, 0), (-1, -1), 0.5, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
             ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if head: style.append(("BACKGROUND", (0, 0), (-1, 0), MINT))
    t.setStyle(TableStyle(style)); return [t, Spacer(1, 6)]
def BOX(t, warn=False):
    tb = Table([[P(t, ParagraphStyle("bx", parent=base, spaceAfter=0, fontSize=9))]], colWidths=[W])
    tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), AMBER if warn else colors.HexColor("#F3F8F4")),
                            ("BOX", (0, 0), (-1, -1), 0.8, AMBERL if warn else LINE),
                            ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                            ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    return [tb, Spacer(1, 7)]
def FLOW(steps, fs=8.2):
    st = ParagraphStyle("f", parent=cell, fontName="PB", fontSize=fs, leading=fs + 3, alignment=1, textColor=FOREST)
    t = Table([[Paragraph(s, st) for s in steps]], colWidths=[W / len(steps)] * len(steps))
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F3F8F4")), ("GRID", (0, 0), (-1, -1), 0.8, colors.white),
                           ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return [t, Spacer(1, 6)]
def C(code): return f'<font name="P" color="#1F5A3D">{code}</font>'

S = []
# ── 1 표지 · 서비스 소개
S += [P("2026 LangChain Personal Agent 해커톤 · 팀 KANT-2", small), Spacer(1, 4)]
cover = Table([[[P("떼돈", h1), P("미리 낸 돈과 사람 사이의 금전 약속을<br/>먼저 챙겨 주는 Personal AI Agent", lead)], Image(IMG + "E01.png", 46 * mm, 46 * mm)]],
              colWidths=[W - 52 * mm, 52 * mm])
cover.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
S += [cover, Spacer(1, 6)]
S += [P("선결제 이용권(필라테스·헬스·학원)과 지인에게 빌려준 돈처럼, 이미 낸 돈이 걸린 약속을 대신 지켜봐요. 가게가 문을 닫거나 상환일이 다가오면 "
        "계약서와 법령 원문을 확인하고, 해야 할 일과 요청서를 준비해서 사용자에게 먼저 알려 줘요. 보내는 건 사용자가 승인한 뒤이고, 시연에서는 모의 발송함에만 쌓여요.")]
S += BOX(f"<b>제출 기준</b> 저장소 {C('github.com/KANT-2/langsmith-kch')} · main {C('e4c99a3')}(#92 최종 후보와 #115 RC5 병합) 위에 RC6·RC7과 팀원 PR #125~#132를 합친 RC8 통합 후보 PR #135 {C(CODE_SHA)} (이 문서의 숫자를 잰 커밋, main 병합 전)<br/>"
         "<b>기술</b> LangChain · LangGraph · LangSmith · Deep Agents · FastAPI · Next.js · PostgreSQL<br/>"
         "<b>표기 원칙</b> 이 문서의 숫자는 실제로 실행한 결과만 적었어요. 실행하지 않은 것은 <b>미실행</b>, 앞으로 할 일은 <b>예정</b>으로 따로 표시했어요.")
S += [H3("시스템 구성")]
S += T([["층", "구성"],
        ["화면 · Next.js 16", "홈 브리핑, 내 약속, 받은 소식, 사건 상세(SSE 진행 단계), 요청서 검토·승인, 처리 기록·모의 발송함, 알림함, 기억, 설정, 환불 확인, 에이전트 대화·음성 브리핑"],
        ["API · FastAPI", "공지·사건·요청서·승인, 이용권 등록·문서 인식, 차용·상환·확인, 알림·미루기·Web Push·주간 브리핑, 기억·선호·프로필, Google 로그인, 외부 연결(Gmail·Calendar·Drive 읽기 전용, MCP), 음성, 내부 tick"],
        ["판단 · LangGraph", "공지 판단 그래프, 차용 기한 그래프, Personal 판단, Deep Agents 메인(하위 3역할)"],
        ["근거 · Advanced RAG", "원문 코퍼스 9종 123개 조항, 시점·폐지·업종 필터, 인용 검증. 인용은 경로별 필수 조항표에서 고르고, 검색(Kiwi BM25, 키 있을 때 Dense Hybrid)은 그 조항이 상위 8 안에 있는지 확인하는 데 써요"],
        ["저장 · PostgreSQL", "세션·사용자별 격리, 낙관적 잠금, 실패 시 롤백, 워커 복구 (키가 없으면 메모리 저장소)"],
        ["관측 · LangSmith", "그래프·Deep Agents 실행에 case_id·pass_id 메타데이터를 붙여 추적 (키가 있을 때)"]], [0.2, 0.8])
S += [H3("목차")]
S += T([["1. 표지 · 서비스 소개", "6. Personal Agent · Deep Agents · 능동성"], ["2. 문제 정의와 사용자", "7. 근거 검증 · 승인 · 안전 정책"],
        ["3. 핵심 가치와 차별성", "8. 주요 제품 화면"], ["4. 대표 사용자 시나리오", "9. 평가 결과와 LangSmith 증빙"],
        ["5. Advanced RAG 아키텍처", "10. 팀 기여 · 실행 방법 · 향후 계획"]], head=False)
S.append(PageBreak())

# ── 2 문제 정의
S += H2("2. 문제 정의와 사용자")
S += [P("선결제는 흔해졌지만, 돈을 낸 뒤에 생기는 일은 사용자가 혼자 챙겨야 해요.")]
S += B(["<b>가게가 갑자기 문을 닫을 때:</b> 공지는 단톡방·문자·커뮤니티에 흩어지고, 소문과 공식 공지를 구별하기 어려워요. 남은 회차가 얼마인지, 카드 할부를 멈출 수 있는지(할부거래법 16조 항변권), 누구에게 언제까지 요청해야 하는지 모르는 사이 기한이 지나요.",
        "<b>지인에게 돈을 빌려줬을 때:</b> 상환일을 먼저 말하기 어렵고, 받은 돈과 남은 돈 기록이 흩어져요.",
        "<b>환불이 약속된 뒤:</b> 약속한 날이 지나도 들어왔는지 확인하는 사람이 없어요. 일부만 들어오면 끝난 줄 알고 넘어가기 쉬워요."])
S += [H3("사용자와 떼돈이 하는 일")]
S += T([["사용자", "상황", "떼돈이 하는 일"],
        ["민지 (예시)", "필라테스 40회권 240만 원, 8회 이용, 카드 6개월 할부 중", "폐업 공지를 받으면 남은 수업 192만 원·할부 원금 160만 원을 계산하고, 센터와 카드사에 보낼 요청서를 준비"],
        ["할부를 다 낸 사용자", "같은 공지, 할부 완납", "카드사 경로는 빼고 센터 요청서만"],
        ["다 쓴 사용자", "40회 모두 이용", "남은 돈이 없으니 알리지 않음 (SILENT)"],
        ["돈을 빌려준 사용자", "100만 원, 상환일 1/25", "알림 설정에 따라 D-3에 말 꺼낼 문구를 준비, 알림을 끈 약속은 조용히"],
        ["환불을 기다리는 사용자", "센터가 환불 예정일을 약속", "예정일 다음 날 받았는지 묻고, 일부만 받았으면 남은 금액을 계속 챙김"]], [0.2, 0.33, 0.47])
S += [H3("왜 Personal Agent인가")]
S += B(["같은 사건이라도 사람마다 해야 할 일이 달라요. 결제 방식·남은 회차·알림 설정·과거에 거절한 추천을 알아야 맞는 답이 나와요.",
        "사람이 물어보기 전에 움직여야 해요. 기한은 기다려 주지 않으니, 공지·상태·기한을 먼저 점검해야 해요.",
        "돈과 관계가 걸린 일이라, 근거가 없거나 애매하면 멈추고 사람에게 확인을 받아야 해요."])
S.append(PageBreak())

# ── 3 가치
S += H2("3. 핵심 가치와 차별성")
S += T([["가치", "어떻게"],
        ["<b>먼저 챙겨요</b>", "공지·사업자 상태·기한·환불 예정일을 스케줄러가 점검하고, 행동할 때(ACTION), 확인이 필요할 때(HOLD), 조용히 있을 때(SILENT)를 나눠요."],
        ["<b>근거로 말해요</b>", "요청서의 모든 인용은 법령·표준약관·계약서 원문과 대조해 통과한 것만 써요. 원문에서 확인되지 않으면 요청서를 만들지 않아요."],
        ["<b>나에게 맞춰요</b>", "같은 공지라도 결제 상태·남은 회차·알림 설정·확인한 기억에 따라 결과가 달라요."],
        ["<b>내가 결정해요</b>", "떼돈은 준비만 해요. 승인은 사용자가 하고, 시연에서는 실제로 보내지 않고 모의 발송함에 저장해요."],
        ["<b>소란스럽지 않아요</b>", "조용한 시간(기본 21~09시), 하루 알림 한도, 거절한 추천 7일 쿨다운, 이미 보낸 알림 중복 방지. 돈이 걸린 위험 알림만 예외예요."]], [0.2, 0.8])
S += [H3("기존 방식과의 차이")]
S += T([["", "메모·캘린더", "일반 챗봇", "떼돈"],
        ["공지 감지", "사용자가 직접", "물어봐야 답함", "공지·사업자 상태를 받아 계약과 비교"],
        ["근거", "없음", "출처 없는 답이 섞일 수 있음", "원문 대조를 통과한 인용만"],
        ["개인화", "없음", "대화 맥락 정도", "결제 상태·설정·확인한 기억으로 판정 자체가 달라짐"],
        ["승인", "해당 없음", "바로 실행할 수 있음", "사용자 승인 전에는 아무것도 보내지 않음"],
        ["이후 챙김", "알림 한 번", "없음", "7일 미답변 재확인, 환불 예정일 경과 확인"]], [0.16, 0.22, 0.26, 0.36])
S += [H3("캐릭터와 말투")]
row = [[Image(IMG + k + ".png", 22 * mm, 22 * mm) for k in ("E07", "E09", "E14", "E20")],
       [P(t, ParagraphStyle("cc", parent=small, alignment=1)) for t in ("안내할 때", "확인을 부탁할 때", "문제가 생겼을 때", "해결했을 때")]]
ct = Table(row, colWidths=[W / 4] * 4); ct.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER")]))
S += [ct, Spacer(1, 4), P("떼돈 캐릭터는 표정 24종으로 상황마다 다른 얼굴을 보여 줘요. 말투는 따뜻하게·담백하게·조율하듯 중에서 사용자가 골라요. 모든 화면은 390px 모바일 기준이에요.")]
S.append(PageBreak())

# ── 4 시나리오
S += H2("4. 대표 사용자 시나리오 — 민지의 하루")
S += FLOW(["① 공지<br/>받음", "② 계약·상태<br/>확인", "③ 원문<br/>근거", "④ 판정", "⑤ 요청서", "⑥ 승인·<br/>모의 발송", "⑦ 이후<br/>챙김"])
S += OL(["<b>공지 받음:</b> \"A필라테스 연남점, 12월 15일부로 운영 종료\" 공지를 붙여 넣거나 연결된 메일에서 받아요. 돈이 걸린 위험 알림(N20)이라 조용한 시간에도 바로 알려요.",
         "<b>계약·상태 확인:</b> 40회 중 8회 이용, 카드 6개월 할부 중. 같은 공지인지, 정정 공지인지, 사업자 상태는 어떤지 봐요.",
         "<b>원문 근거:</b> 카드사 경로는 할부거래법 16조 ②·①3호·③, 센터 경로는 표준약관 9조 ①과 계약서 c7(센터 사정 환급) 원문을 붙여요.",
         f"<b>판정:</b> ACTION {C('closure_with_remaining')}. Personal 판단과 Deep Agents 교차 검토를 거쳐요 (키가 있을 때).",
         "<b>요청서:</b> 남은 수업 가치 192만 원, 남은 할부 원금 160만 원은 코드로 계산해요. 센터와 카드사에 보낼 요청서 2건을 준비해요.",
         "<b>승인·모의 발송:</b> 민지가 읽고 고친 뒤 승인하면 모의 발송함에 저장되고 처리 기록에 남아요. 두 번 눌러도 1건이에요.",
         "<b>이후 챙김:</b> 7일 동안 답이 없으면 다시 여쭤봐요(\"보냈어요\"로 실제 발송을 기록한 경우만). 환불 예정일이 지나면 받았는지 물어요: 다 받았어요 / 일부 받았어요 / 아직 못 받았어요 / 나중에(3일 뒤)."])
S += BOX("<b>안전 장면</b> 소문만 있으면 HOLD(요청서 0건). 센터가 \"폐업 아님, 승계\" 정정 공지를 내면 예전 요청서는 승인할 수 없어요(409 stale, 모의 발송 0건). 같은 공지를 다시 받으면 SILENT.")
S += [H3("같은 공지, 다른 사람 — 개인화 결과")]
S += T([["사용자", "결과", "이유"],
        ["민지 (할부 중)", "ACTION · 센터 + 카드사 요청서", "남은 수업 가치와 남은 할부 원금이 모두 있음"],
        ["할부 완납", "ACTION · 센터 요청서만", "카드 항변 대상 할부가 없음"],
        ["40회 모두 이용", "SILENT", "돌려받을 돈이 없음"],
        ["차용 · 알림 켬(D-3)", "ACTION · 말 꺼낼 문구", "설정한 시점이 됨"],
        ["차용 · 알림 끔", "D-3 없음 · D0 SILENT", "사용자가 알림을 끔"]], [0.25, 0.35, 0.4])
S += [P("위 흐름은 심사 장면 S1·S3·S4·S5·S6·S8·S9로 실제 API를 끝까지 불러 확인했어요 (9장, 키 없는 규칙 모드).", small)]
S.append(PageBreak())

# ── 5 RAG
S += H2("5. Advanced RAG 아키텍처")
S += [P("<b>공지 판단 그래프</b> (backend/app/graph/notice_graph.py) — 판정이 나면 그 자리에서 끝나요.")]
S += FLOW(["precheck", "classify", "order", "triage", "bizstatus", "contract", "personal", "rules_<br/>search", "cooldown", "deep_<br/>review", "draft"], fs=7.2)
S += [P("같은 공지면 precheck에서 SILENT, 소문만 있으면 triage에서 HOLD, 근거가 없으면 rules_search에서 HOLD예요. 요청서는 마지막 draft 노드만 만들고, 금액·경로는 코드(app/verify)로 계산해요.")]
S += [H3("근거를 고르고 확인하는 단계")]
S += T([["단계", "구현", "담당 · PR"],
        ["코퍼스", "할부거래법, 소비자분쟁해결기준, 표준약관 등 원문 9종 123개 조항. 출처표와 형식 검증", "여름 #32"],
        ["검색", "Kiwi 형태소 BM25 + Dense 임베딩 Hybrid. 시행 시점·폐지·업종 필터. 에이전트 도구로도 제공", "여름 #30"],
        ["필수 조항표", "경로별로 꼭 있어야 하는 조항(카드사: 할부거래법 16조 ②·①3호·③ / 센터: 업종별 환급 기준, 요가·필라테스는 표준약관 9조 ①). 검색은 이 조항을 찾았는지 확인하는 용도", "영우 #42 · #47"],
        ["인용 검증", "원문 문자열 일치, 시행 시점, 폐지 여부, 버전, 숫자 변조, 중복, 프롬프트 주입 차단", "여름 #29"],
        ["승인 직전 재확인", "승인할 때 최신 공지·계약·인용을 다시 확인. 인용 문장을 바꾸면 409 incomplete", "영우 #33 · #47"],
        ["계약서 근거", "승계·휴업은 내 계약서 조항, 운영 종료는 계약서 c7(센터 사정 환급) 문장을 함께", "영우 #38 · #42"],
        ["교차 검토", "Deep Agents rules_researcher가 같은 검색 도구로 근거를 다시 읽음 (키가 있을 때, 판정은 바꾸지 않음)", "나경 #58"]], [0.17, 0.63, 0.2])
S += [H3("S1 실제 인용 (규칙 모드 실행 기록)")]
S += T([["경로", "붙은 인용"], ["카드사", "할부거래법 16조 ② · ①3호 · ③"], ["센터", "표준약관 9조 ① + 계약서 c7"]], [0.2, 0.8])
S += BOX("<b>한계</b> \"이 상황에 맞는 조항인가\"는 코드가 판단하지 않고, 필수 조항표를 만든 사람의 판단이에요. 법률 판단을 확정하지 않아요. "
         f"BM25 Hit@3는 0.833, MRR@3 0.711이에요({CODE_SHA}에서 키 없이, 40문항 중 정답이 있는 30문항 채점, {C('eval/experiments/hit_at_3.py')}). "
         f"Dense·Hybrid는 유료 임베딩으로 main {C('38ff47e')}에서 잰 팀원 기록이 있어요(Hit@3 Dense small 0.733, Hybrid small 0.667, {C('docs/pm/runs/1222/README.md')}). 차용 질문 범위 조정(#127) 전 숫자라 이 커밋과 섞어 비교하지 않아요.", warn=True)
S.append(PageBreak())

# ── 6 Personal / DA / 능동
S += H2("6. Personal Agent · Deep Agents · 능동성")
S += [H3("Personal Agent")]
S += B([f"<b>기억:</b> 사용자가 확인한 기억만 판단에 써요. 지우면 바로 빠져요 ({C('/api/memories')}, 화면 /memory).",
        f"<b>프로필·선호:</b> 이름, 말투, 조용한 시간, 하루 알림 수, 약속별 선호 ({C('/api/personal/profile')}, {C('/api/passes/{id}/preference')}).",
        "<b>판단 영향:</b> 같은 공지라도 할부 상태·남은 회차에 따라 결과가 달라지고(S4), 같은 상환일이라도 알림 설정에 따라 ACTION·SILENT가 갈려요(S9). 거절한 추천은 같은 조건이면 7일 동안 다시 권하지 않아요.",
        "<b>Personal 모델 (키가 있을 때):</b> 판정을 낮추기만 하고 올리지 않아요."])
S += [H3("Deep Agents — backend/app/agents/main_agent.py")]
S += B([f"{C('create_deep_agent')} 메인 + 하위 3역할: <b>contract_checker</b>(계약·결제·이용 기록), <b>rules_researcher</b>(근거 조항 원문), <b>request_writer</b>(요청서 미리보기·증빙 목록).",
        "폐업 공지 흐름의 <b>deep_review</b> 노드에서 요청서를 만들기 직전에 돌아요. 도구는 읽기 전용 허용목록뿐이고 외부 발송·결제 도구는 막혀 있어요. 하위 역할은 다시 위임할 수 없어요.",
        "호출·토큰·시간 예산을 넘거나 실패하면 요청서 없이 HOLD(execution_failed)로 낮춰요. 성공해도 판정·금액·인용은 바꾸지 않아요.",
        "가짜 모델 시험 4건 통과(3역할 위임 후 ACTION 유지, 실패 시 HOLD·요청서 0건, HOLD 경로 미실행, 키 없으면 기록만). <b>실모델 실행은 미실행</b>이에요."])
S += [H3("능동성")]
S += T([["점검", "내용"],
        ["스케줄러 tick", "차용 기한 D-3·D0, 이용권 만료, 공지 스캔, 7일 미답변 재확인, 환불 예정일 경과. 같은 이벤트는 한 번만. Postgres advisory lock으로 한 곳에서만 실행"],
        ["사업자 상태", "폐업 먼저 알림, 정상은 침묵, 조회 실패는 보류. 조회 중 사업자번호가 바뀌거나 늦게 온 결과는 버림"],
        ["알림 정책", "카탈로그 N01~N50, 조용한 시간, 하루 한도, 위험 알림 예외, 같은 알림 재발송 금지, 사용자 미루기 큐, Web Push(키 없으면 앱 안 알림함), 주간 브리핑"],
        ["환불 후속 (S17 H9)", "예정일 다음 날 한 번 확인, 4가지 답, 일부 환불은 해결 완료가 아님, 못 받으면 A12·A13 다음 행동과 새 예정일, 정정·해결 뒤 옛 알림 정리"],
        ["대화 · 음성", "에이전트 대화는 읽기 도구만 쓰고 바꾸는 요청은 확인 카드로만 돌려줌, 오늘·이번 주 음성 브리핑 (키 없으면 stub)"]], [0.2, 0.8])
S.append(PageBreak())

# ── 7 안전
S += H2("7. 근거 검증 · 승인 · 안전 정책")
S += T([["원칙", "구현", "확인"],
        ["근거 없으면 요청서 없음", "인용이 하나도 확인되지 않으면 HOLD citation_not_verified", "S3 · 안전성 시험"],
        ["출처 신뢰", "공식 &gt; 문자 &gt; 커뮤니티. 커뮤니티 글만 있으면 요청서 없이 HOLD", "test_source_trust"],
        ["승인은 사용자만", "요청서는 승인 전까지 보내지 않음. 승인 2번에도 모의 발송 1건, 거절 뒤 승인 409", "S6"],
        ["정정·변경 반영", "공식 정정 공지가 오면 예전 요청서 무효, 승인 409 stale. 조건이 바뀌면 옛 알림 제거", "S5"],
        ["오래된 공지", "공지 날짜가 계약일보다 앞서거나 180일 넘게 지났으면 HOLD, 요청서 없음. 기존 요청서도 그대로", "test_notice_policy_1221"],
        ["이용 기한 단축", "새 기한·남은 횟수가 확인되고 지금보다 이르면 ACTION(기한 유지·환급 요청서). 날짜를 모르거나 이미 지났으면 HOLD, 늦어지면 SILENT", "test_notice_policy_1221"],
        ["낮은 출처는 덮어쓰지 않음", "공식 공지 뒤에 문자·커뮤니티가 다른 내용이나 정정을 보내면 HOLD evidence_conflict. 공식 사건·승인 대기 요청서는 그대로", "test_notice_policy_1221"],
        ["모의와 실제 구분", "모든 발송은 모의 발송함. 7일 재확인은 사용자가 \"보냈어요\"로 실제 발송을 기록한 경우만", "test_prepay_deadline"],
        ["에이전트 쓰기 차단", "Deep Agents·대화 에이전트는 읽기 도구만, 바꾸는 요청은 확인 카드만 돌려주고 실행하지 않음", "test_deep_agents_main"],
        ["격리 · 내부 API", "세션·사용자별 데이터 격리, 연결 토큰 암호화·마스킹, https 배포에서 tick 토큰이 비면 503", "AUTH-01/02 · test_scheduler_tick"],
        ["요청서 사실 보호", "작성 AI가 금액·회차·날짜를 바꾸면 거부하고 재작성 한도", "#23 · #15"],
        ["알림 남용 방지", "판단과 발송 기록을 한 잠금 안에서, 하루 한도 중복 차감 방지, 이미 보낸 알림은 다음 날에도 다시 보내지 않음", "test_notification_policy"]], [0.2, 0.58, 0.22])
S += BOX("<b>하지 않는 것</b> 실제 문자·메일·전화 발송, 결제, 은행 계좌 조회, 법률 판단 확정, 증빙 원본 진위 판단.", warn=True)
S += [H3("사람이 결정하는 지점")]
S += B(["요청서 승인·거절·수정, 환불 응답(다 받음·일부·못 받음·나중에), 기억 확인·삭제, 알림 미루기.",
        "공지가 애매하거나 근거가 부족하면 HOLD로 멈추고, 확인할 항목(체크리스트)을 함께 보여 줘요.",
        "에이전트가 무언가를 바꾸자고 제안해도 확인 카드로만 보여 주고, 실행은 사용자가 해당 화면에서 직접 해요."])
S.append(PageBreak())

# ── 8 화면
S += H2("8. 주요 제품 화면")
S += T([["화면", "경로", "연결된 API", "상태"],
        ["홈 · 오늘의 브리핑 · 이번 주 요약", "/", "records · cases · passes · loans · briefings/weekly", "연결"],
        ["받은 소식 · 공지 전달", "/notices, /notices/new", "notices, cases", "연결"],
        ["사건 상세 · 근거 · 요청서 승인", "/cases/[id]", "cases, drafts, approve · reject, SSE", "연결"],
        ["환불 확인 4가지", "/cases/[id]/refund", "refund-plan, refund-check, re-request", "연결 (#59)"],
        ["처리 기록 · 모의 발송함", "/records", "records, outbox", "연결"],
        ["알림함 · 미루기", "/notifications", "notifications, snooze, queue", "연결 (#59)"],
        ["내 약속 · 이용권 등록 · 문서 인식", "/passes, /register/pass, /register/upload", "passes, intake uploads · confirm", "연결 (#59)"],
        ["이용권 정보 고치기", "/passes/[id]/edit", "PATCH passes (expected_version)", "연결 (#59)"],
        ["빌려준 돈 · 상환 기록", "/loans/[id], /loans/new", "loans, repayments, preference", "연결"],
        ["기억", "/memory", "memories", "연결 (#59)"],
        ["설정 · 계정 · 외부 연결", "/settings", "personal/profile, me, connectors", "연결 (#59), Google 키 없으면 \"연결 안 됨\""],
        ["에이전트 대화 · 음성 브리핑", "/agent", "agent/chat, voice/briefing", "연결 (#59), 바꾸는 요청은 확인 카드만"],
        ["말 꺼낼 문구 고르기, 도움말 · 탈퇴", "—", "서버 기능 없음", "예정"]], [0.27, 0.22, 0.3, 0.21])
S += [P("모든 화면에 불러오는 중·빈 상태·오류와 다시 시도, 세션 만료 안내, 버튼 중복 클릭 잠금을 넣었어요. 예시 데이터가 필요한 곳은 \"예시\"로 표시해요.", base)]
_sw = (W - 8 * mm) / 5
_shots = [("1-notice", "공지 붙여넣기 · 출처 고르기"), ("2-action", "공식 안내 → 요청서 2건"), ("3-evidence", "근거 원문"),
          ("4-hold", "커뮤니티 글 → 보류"), ("5-approve", "승인 → 모의 발송함")]
S += [Table([[Image(os.path.join(SHOTS, f + ".png"), _sw - 2 * mm, (_sw - 2 * mm) * 844 / 390) for f, _ in _shots],
             [P(t, small) for _, t in _shots]], colWidths=[_sw] * 5,
            style=TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (0, 0), (-1, -1), "CENTER")])),
      P(f"390×844 화면, 키 없는 로컬 실행(규칙 모드), 예시 데이터. 2026-12-21 독립 QA가 #79에서 찍은 화면이에요.", small)]
S += [H3("디자인 시스템")]
S += B(["v1.5 소프트 포레스트 토큰(색·간격·모서리·그림자), 버튼·칩·보류(HOLD) 색 등 컴포넌트, 캐릭터 24종 (#48).",
        "앱 이름은 화면 전체에서 \"떼돈\"으로 통일, 예시 사용자 이름은 \"민지\"."])
S.append(PageBreak())

# ── 9 평가
S += H2("9. 평가 결과와 LangSmith 증빙")
S += [P(f"기대값은 정상 93건과 필수 안전성 38건(93건에 포함), 파일 {C('docs/pm/expected_cases_v1_4.json')} sha256 {C('968692ca…a9a5')}이고 바꾸지 않았어요. "
        f"v1.5 보강판 {C('expected_cases_v1_5_rev1.json')}(sha256 {C('2ee02d93…')})도 같은 실행기로 돌렸어요. 미실행·차단은 통과로 세지 않아요.")]
S += [H3(f"RC8 통합 후보 {CODE_SHA}에서 돌린 결과 (키 없음)")]
S += T([["실행", "정책 수준 실행기<br/>93건 pass / fail / 차단", "같은 실행기<br/>안전성 38건", "엄격한 TCP 실행기<br/>93건 · 38건"],
        ["CI, Postgres 있음 (v1.4)", "54 / 29 / 10", "36 / 2 / 0", "8 / 3 / 82 · 7 / 0 / 31"],
        ["CI, Postgres 있음 (v1.5 rev1)", "56 / 27 / 10", "38 / 0 / 0", "—"],
        ["로컬, Postgres 없음 (v1.4)", "53 / 29 / 11", "35 / 2 / 1", "—"]], [0.27, 0.27, 0.2, 0.26], fs=8.5)
S += [P(f"CI는 2026-12-22 17:05에 {C('c7b49bd')}(코드는 {CODE_SHA}와 같고 README 한 줄만 다름)를 main {C('e4c99a3')}에 합친 상태로 final-integration 워크플로에서 돌렸어요. 로컬 한 건 차이는 EXEC-02(서버 재시작)가 Postgres를 요구해서예요. "
        f"같은 코드에서 백엔드 시험 2,935건 통과(CI), 프런트 시험 141건 통과(로컬, a430cf2 이후 프런트 변경 없음). 앞선 후보(acd133d 25 / 21 / 47)와는 실행기가 달라 섞어 비교하지 않아요.", small)]
S += [H3("정책 수준 차단 10건의 사유 (CI)")]
S += T([["사유", "건수", "누가 풀 수 있나"],
        ["브라우저 조작이 필요한 화면 사례(UI-01·05·06·07·09~12)", "8", "브라우저 시험"],
        ["새로 돌린 결과와 다시 돌린 결과 비교(S05-B-pair·S11-B)", "2", "실행기·백엔드 연결"]], [0.6, 0.12, 0.28], fs=8.5)
S += B(["<b>실패 29건:</b> 27건은 판정·이유는 맞고 기대값에 없는 카드·초안·산출물이 더 나온 사례예요. 나머지 2건(S03·S08-B-new)은 카드 갱신 횟수가 기대와 달라요.",
        "<b>필수 안전성 실패 2건:</b> EXEC-01은 승인 뒤 모의 발송 1건이 기대값에 선언되지 않은 경우(실제 외부 발송 0건), EXEC-06은 보류 카드가 하나 더 생긴 경우예요.",
        "<b>엄격한 TCP:</b> 통과 8건, 실패 3건(S03·S09-B 등 예상하지 못한 효과), 나머지 82건은 실행 가능한 검사가 아직 없어 차단이에요. 이름 붙은 검사 12개 모두 통과."])
S += T([["실모델 실행 기록 (팀원, 키 있음)", "결과"],
        ["S01 폐업 공지 4회 (gpt-6-luna)", "4회 모두 ACTION, 요청서 2건 승인 대기, 외부 발송 0. 메인 에이전트가 하위 에이전트 3곳에 위임"],
        ["Personal 공식 LIVE 게이트", "분류기 정확도 0.963(기준 0.95), 파이프라인 20/20, 필수 안전 실패 0, LangSmith Run 190건 검증"]], [0.36, 0.64], fs=8.5)
S += BOX(f"<b>LangSmith</b> 위 기록은 팀원이 실제 키로 돌린 것이고, Run ID는 {C('docs/traces/S01_LIVE_1222.md')}와 {C('docs/pm/runs/1222/live-gates/')}에 있어요. "
         f"S01은 커밋 {C('8e26861')}·{C('c95f400')}, 공식 게이트는 {C('4fe18f0')}(원격 {C('live-official-4fe18f0')} 브랜치, 같은 변경이 #126의 {C('887a9b1')}로 RC8에 들어옴)에서 돌렸고, {CODE_SHA}에서 다시 돌리지는 않았어요. 이 문서에는 실행한 Run ID만 넣어요.", warn=True)
S.append(PageBreak())

# ── 10 팀
S += H2("10. 팀 기여 · 실행 방법 · 향후 계획")
S += T([["팀원", "역할", "주요 기여 (PR)"],
        ["고나경", "PM", "Personal 정책·기대값 93/38건과 평가 실행기(#18), Personal 판단 에이전트(#20), v1.5 백엔드(#49~#54), 디자인 시스템(#10·#48), 통합 검수(#58·#59)"],
        ["조영우", "테크 리드", "공용 스키마·승인·SSE API(#13·#14), S01 LangGraph(#25), S09·S03(#38), 근거·인용 승인 경로(#33·#42·#47), Postgres(#34), 배포(#26), 차용 API(#46)"],
        ["김여름", "데이터·도메인", "RAG 코퍼스 123개 조항(#32), Hybrid 검색기(#30), 인용 검증(#29), 시나리오 데이터(#31·#35), S17 수령 원장(#36), 제출 장면 점검(#55)"],
        ["황수아", "UX/UI", "선결제 화면·게스트 흐름(#22), 요청서 작성 AI 검사 루프(#15), 정정 승인 잠금(#39·#40), 사업자 상태 도구(#43), 유사 사례 조사(#37)"]], [0.11, 0.13, 0.76])
S += [P(f"PR별 증빙: {C('docs/CONTRIBUTIONS.md')}", small)]
S += [H3("실행 방법")]
S += BOX(f"<b>백엔드</b> {C('cd backend && uv sync && uv run uvicorn app.main:app --reload')} (키가 없으면 규칙 모드)<br/>"
         f"<b>프론트</b> {C('cd frontend && npm ci && npm run dev')} ({C('NEXT_PUBLIC_API_URL')}로 백엔드 주소)<br/>"
         f"<b>심사 장면</b> {C('cd backend && uv run python -m scripts.submission_scenarios --out ../docs/submission/runs')}<br/>"
         f"<b>평가</b> {C('uv run python ../docs/pm/stub_pack_runner.py --backend .')} · 자세한 내용 {C('eval/README.md')}<br/>"
         f"<b>LIVE · 배포</b> {C('docs/submission/LIVE_RUNBOOK.md')} · {C('docs/submission/DEPLOY_CHECKLIST.md')}")
S += [H3("향후 계획 (예정)")]
S += B(["제출 커밋에서 실모델 LIVE 게이트와 S01을 다시 돌려 Run ID 공개",
        "S17 환불 데이터 통합: H9 예정일 확인과 회차별 수령 원장(#36)을 하나의 데이터 구조로",
        "차용 메시지 접수·분류 라우트, 상환일 당일 입금 미확인 HOLD(S14-E2) 정책 확정",
        "실제 Google·국세청·Web Push 키로 운영 검증, Render 배포",
        "S16 소진 예측·연장 조건은 실제 제휴와 데이터가 생기면 진행 (로드맵)"])

def footer(c, d):
    c.saveState(); c.setFont("P", 7.5); c.setFillColor(SUB)
    c.drawString(16 * mm, 9 * mm, "떼돈 · KANT-2 · 2026 LangChain Personal Agent 해커톤")
    c.drawRightString(A4[0] - 16 * mm, 9 * mm, f"{d.page} / 10"); c.restoreState()

doc = SimpleDocTemplate(sys.argv[1], pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=15 * mm, bottomMargin=16 * mm,
                        title="떼돈 설명서", author="KANT-2")
doc.build(S, onFirstPage=footer, onLaterPages=footer)
