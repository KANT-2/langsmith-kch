"""알림 50종 카탈로그 (떼돈_v1.5_PM반영.html PUSH N01–N50).

PM이 정한 50종 알림을 코드·제목 템플릿·분류(risk/general)·우선순위(P0–P4)·채널·
조건부 규칙·최소 간격과 함께 한 곳에 둔다.

- 코드: N01–N50 (선결제 N01–N30, 차용 N31–N50)
- 분류: risk = 돈이 걸린 마감·위험(운영 종료·환불 신청 기한·환불 예정일 경과 → 조용한 시간·
  일일 한도 예외), general = 그 밖의 알림(조용한 시간 보류·일일 한도 적용)
- 최소 간격(min_interval_days): 같은 코드·같은 대상에 다시 알리기까지의 최소 일수.
  0 = 한 번만(상태 변화 때만) 보내거나 중복 억제를 하지 않는다
- sendable: 지금 있는 데이터로 실제 발행하는 코드. 나머지는 카탈로그만 정의하고
  해당 데이터가 생기면 `sendable_codes()`와 검증 테스트가 이어 준다

기존 알림 코드 매핑
- HOLD → N24 (확인이 필요한 소식)
- PASS_EXPIRY → N09 (유효기간 임박) / offset 0이면 N10 (기한 당일)
- N20·N28·N36·N37은 카탈로그 코드 그대로
- PREPAY_FOLLOWUP(요청서 발송 7일 미답변) → N27 (업체 답변·재확인)
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

PRIORITIES = ("P0", "P1", "P2", "P3", "P4")
CHANNELS = ("인앱", "인앱 우선", "푸시", "조건부", "선택적")


class Classification(StrEnum):
    """알림 분류. risk는 조용한 시간·일일 한도 예외 (policy.py)."""

    RISK = "risk"
    GENERAL = "general"


@dataclass(frozen=True)
class CatalogEntry:
    code: str
    area: str  # 선결제 | 차용
    situation: str
    timing: str
    priority: str
    channel: str
    title_template: str
    body_template: str
    condition: str
    min_interval_days: int
    classification: Classification
    sendable: bool = False

    def title(self, **values: object) -> str:
        return _render(self.title_template, values)

    def body(self, **values: object) -> str:
        return _render(self.body_template, values)

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "area": self.area,
            "situation": self.situation,
            "timing": self.timing,
            "priority": self.priority,
            "channel": self.channel,
            "title_template": self.title_template,
            "body_template": self.body_template,
            "condition": self.condition,
            "min_interval_days": self.min_interval_days,
            "classification": self.classification.value,
            "sendable": self.sendable,
        }


class _SafeValues(dict):
    """템플릿에 없는 자리표시자는 그대로 남긴다 (테스트·부분 값 렌더용)."""

    def __missing__(self, key: str) -> object:
        return "{" + key + "}"


def _render(template: str, values: dict) -> str:
    try:
        return template.format_map(_SafeValues(values))
    except (ValueError, IndexError):  # 템플릿의 중괄호가 잘못된 경우 원문 유지
        return template


def _e(
    code: str,
    area: str,
    situation: str,
    timing: str,
    priority: str,
    channel: str,
    title: str,
    body: str,
    condition: str,
    interval: int,
    classification: Classification = Classification.GENERAL,
    sendable: bool = False,
) -> CatalogEntry:
    return CatalogEntry(
        code=code,
        area=area,
        situation=situation,
        timing=timing,
        priority=priority,
        channel=channel,
        title_template=title,
        body_template=body,
        condition=condition,
        min_interval_days=interval,
        classification=classification,
        sendable=sendable,
    )


G = Classification.GENERAL
R = Classification.RISK

CATALOG_LIST: tuple[CatalogEntry, ...] = (
    # ── 선결제 N01–N30 ─────────────────────────────────────────────
    _e(
        "N01",
        "선결제",
        "등록 완료",
        "즉시",
        "P3",
        "인앱",
        "첫 약속, 접수했습니다.",
        "{biz} {product} {total}회를 지켜볼게요.",
        "이용권 등록 직후 1회 (이용권당 한 번)",
        0,
        G,
        sendable=True,
    ),
    _e(
        "N02",
        "선결제",
        "계약 정보 확인",
        "등록 후",
        "P1",
        "인앱 우선",
        "한 군데만 확인해 주세요",
        "{detail}",
        "등록·문서 인식 뒤 계약서에서 읽지 못한 값·흐린 조항·빠진 정보가 있을 때 1회",
        0,
        G,
        sendable=True,
    ),
    _e(
        "N03",
        "선결제",
        "등록 중단",
        "24시간 이후",
        "P4",
        "인앱",
        "하다 만 등록이 있어요",
        "어제 올린 사진, 마저 읽어 둘까요?",
        "확정하지 않은 문서 인식 초안이 24시간 이상 남아 있을 때 (초안당 한 번)",
        0,
        G,
        sendable=True,
    ),
    _e(
        "N04",
        "선결제",
        "첫 이용 기록 없음",
        "시작일 이후",
        "P2",
        "조건부",
        "아직 첫 만남 전이에요.",
        "{biz} 시작일이 지났는데 이용 기록이 없어요.",
        "이용권 시작일 이후 첫 사용 기록이 없으면 7일 간격으로 확인",
        7,
        G,
    ),
    _e(
        "N05",
        "선결제",
        "평소 이용 주기 초과",
        "개인별",
        "P2",
        "푸시",
        "요즘 뜸하시네요.",
        "평소 {usual}회였는데 {weeks}주째 기록이 없어요.",
        "평소 주간 이용 주기의 2배 이상 사용이 없을 때 7일 간격",
        7,
        G,
    ),
    _e(
        "N06",
        "선결제",
        "장기 미사용",
        "14일 이상",
        "P2",
        "푸시",
        "보고 싶다.",
        "남은 이용권 {remaining}회, {weeks}주째 그대로예요.",
        "마지막 사용 후 14일 이상 지나고 남은 횟수가 있을 때 7일 간격",
        7,
        G,
    ),
    _e(
        "N07",
        "선결제",
        "소진 위험",
        "예측 변화",
        "P2",
        "푸시",
        "몸은 가벼워지려 했는데. 통장만 먼저 가벼워졌다.",
        "지금 속도면 약 {left}회가 남을 것 같아요.",
        "이용 속도 예측에서 못 쓸 횟수가 새로 드러날 때 (7일 간격)",
        7,
        G,
    ),
    _e(
        "N08",
        "선결제",
        "예약 일정 부족",
        "확인 시",
        "P1",
        "푸시",
        "남은 기간에 수업이 모자라요",
        "기한까지 예약 가능한 수업이 {available}회뿐이에요.",
        "유효기간 안에 남은 횟수를 다 예약할 수 없을 때 7일 간격",
        7,
        G,
    ),
    _e(
        "N09",
        "선결제",
        "기한 임박",
        "D-30/14/7",
        "P1",
        "조건부",
        "우리 사이에 유효기간이 있대.",
        "{biz} 이용 기한까지 {n}일 남았어요.",
        "expires_on이 있고 D-30/14/7(또는 pass_pref.reminder_days) 도래. "
        "만료일·계약 버전당 7일 간격",
        7,
        G,
        sendable=True,
    ),
    _e(
        "N10",
        "선결제",
        "기한 당일",
        "D0",
        "P1",
        "선택적",
        "오늘이 마지막 날이에요",
        "{biz} 이용 기한이 오늘까지예요.",
        "expires_on 당일 (당일 1회)",
        0,
        G,
        sendable=True,
    ),
    _e(
        "N11",
        "선결제",
        "만료",
        "D+1",
        "P3",
        "인앱 우선",
        "기한이 지났어요",
        "남은 횟수를 이월할 수 있는지 볼까요?",
        "expires_on 다음 날, 남은 횟수가 있을 때 1회",
        0,
        G,
    ),
    _e(
        "N12",
        "선결제",
        "이월 불가 횟수",
        "조건 확인",
        "P2",
        "푸시",
        "다음 달에 보자며.",
        "이월은 {limit}회까지라 {over}회는 넘어가지 못해요.",
        "이월 한도를 넘는 남은 횟수가 있을 때 7일 간격",
        7,
        G,
    ),
    _e(
        "N13",
        "선결제",
        "연장 신청 마감",
        "D-7/1",
        "P1",
        "푸시",
        "연장 신청이 {n}일 남았어요",
        "{biz} 연장 신청 마감은 {deadline}이에요.",
        "연장 신청 마감 D-7·D-1 (건당 7일 간격)",
        7,
        G,
    ),
    _e(
        "N14",
        "선결제",
        "휴회 가능",
        "장기 미사용",
        "P2",
        "푸시",
        "우리 잠깐 시간을 갖자.",
        "{weeks}주째 쉬셨다면 휴회로 기간을 아낄 수 있어요.",
        "장기 미사용(14일 이상)이고 휴회 조건이 있을 때 7일 간격",
        7,
        G,
    ),
    _e(
        "N15",
        "선결제",
        "휴회 종료",
        "D-7/3",
        "P1",
        "푸시",
        "휴회가 {n}일 뒤에 끝나요",
        "{end}부터 이용 기간이 다시 흘러요.",
        "휴회 종료 D-7·D-3",
        7,
        G,
    ),
    _e(
        "N16",
        "선결제",
        "자동 갱신",
        "갱신 전",
        "P1",
        "푸시",
        "다음 달에도 결제돼요",
        "{biz} 자동 갱신 {n}일 전 · {amount}.",
        "자동 갱신 결제 n일 전 (갱신 건당 1회)",
        0,
        G,
    ),
    _e(
        "N17",
        "선결제",
        "갱신 취소 마감",
        "계약 기준",
        "P1",
        "푸시",
        "갱신 취소는 내일까지예요",
        "{biz} 약관 기준 결제 {n}일 전에 마감돼요.",
        "자동 갱신 취소 마감 n일 전 (건당 1회)",
        0,
        G,
    ),
    _e(
        "N18",
        "선결제",
        "환불 검토",
        "목표·미사용",
        "P2",
        "푸시",
        "안 맞으면 헤어질 수도 있죠.",
        "목표와 이용 기록을 보니 환불 조건을 볼 만해요.",
        "목표가 종료 희망이고 미사용 횟수가 있을 때. 거절하면 7일 쿨다운",
        7,
        G,
    ),
    _e(
        "N19",
        "선결제",
        "환불 신청 기한",
        "계약 기준",
        "P1",
        "푸시",
        "환불 신청 기한이 {n}일 남았어요",
        "계약서 기준 {deadline}까지예요.",
        "계약서에 환불 신청 기한이 있고 D-n 도래 (기한 건당 1회)",
        0,
        R,
    ),
    _e(
        "N20",
        "선결제",
        "운영 종료 공지",
        "검증 후",
        "P0",
        "푸시",
        "운영 종료 공지가 확인됐어요.",
        "{biz} · {when}부터 운영 종료.",
        "운영 종료 공지가 검증되어 ACTION 판정이 났을 때 (사건당 1회)",
        0,
        R,
        sendable=True,
    ),
    _e(
        "N21",
        "선결제",
        "이용 조건 변경",
        "검증 후",
        "P1",
        "푸시",
        "이용 조건이 바뀌었어요",
        "{change}",
        "검증된 이용 조건 변경 공지가 있을 때 (사건당 1회)",
        0,
        G,
    ),
    _e(
        "N22",
        "선결제",
        "예약 취소 조건 변경",
        "검증 후",
        "P1",
        "푸시",
        "예약 취소 규칙이 바뀌었어요",
        "{change}",
        "검증된 예약 취소 조건 변경 공지가 있을 때 (사건당 1회)",
        0,
        G,
    ),
    _e(
        "N23",
        "선결제",
        "공지 정정",
        "검증 후",
        "P1",
        "조건부",
        "공지가 정정됐어요",
        "{detail}",
        "정정 공지가 접수·검증되어 최신 사건이 됐을 때 (정정 사건당 1회)",
        0,
        G,
        sendable=True,
    ),
    _e(
        "N24",
        "선결제",
        "공지 상충·근거 부족",
        "확인 필요",
        "P1",
        "인앱 우선",
        "확인이 필요한 소식이 있어요",
        "{detail}",
        "판정이 HOLD(확인 필요)일 때. 같은 사건은 한 번만 (기존 HOLD 코드)",
        0,
        G,
        sendable=True,
    ),
    _e(
        "N25",
        "선결제",
        "요청서 준비",
        "생성 완료",
        "P1",
        "조건부",
        "요청서 초안을 준비했어요",
        "보내기 전에 내용을 확인해 주세요.",
        "요청서 초안이 만들어져 승인을 기다릴 때 (초안당 1회)",
        0,
        G,
        sendable=True,
    ),
    _e(
        "N26",
        "선결제",
        "요청서 무효화",
        "상태 변경",
        "P1",
        "조건부",
        "준비한 요청서를 다시 봐야 해요",
        "정정 공지로 이전 초안을 무효 처리했어요.",
        "정정·조건 변경으로 대기 중 초안이 무효가 됐고 새 초안이 아직 없을 때",
        0,
        G,
        sendable=True,
    ),
    _e(
        "N27",
        "선결제",
        "업체 답변",
        "확인 후",
        "P1",
        "푸시",
        "가게에서 답변이 왔어요",
        "제시한 환불액이 계약 기준과 맞는지 대조했어요.",
        "요청서를 보낸 뒤 7일이 지나도록 답이 없거나 업체 답변이 확인될 때",
        0,
        G,
        sendable=True,
    ),
    _e(
        "N28",
        "선결제",
        "환불 예정일 확인",
        "예정일 이후",
        "P1",
        "조건부",
        "환불 예정일이 지났어요",
        "{biz} 환불을 받으셨는지 확인해 주세요.",
        "환불 예정일이 지났고 입금 확인 기록이 없을 때 (예정일·라운드당 1회)",
        1,
        R,
        sendable=True,
    ),
    _e(
        "N29",
        "선결제",
        "일부 환불",
        "확정 시",
        "P3",
        "인앱",
        "반가운 소식, 남은 약속.",
        "{received}을 받았어요. 남은 금액은 {remaining}이에요.",
        "H9에서 일부만 받았다고 응답했을 때 (응답당 1회)",
        0,
        G,
        sendable=True,
    ),
    _e(
        "N30",
        "선결제",
        "환불·이용 완료",
        "조건 충족",
        "P3",
        "선택적",
        "제 돈이 제자리에.",
        "{biz} 환불 {amount}, 기록을 마쳤어요.",
        "환불을 다 받았거나 이용권 문제가 전부 해결됐을 때 (이용권당 1회)",
        0,
        G,
        sendable=True,
    ),
    # ── 차용 N31–N50 ───────────────────────────────────────────────
    _e(
        "N31",
        "차용",
        "차용 등록",
        "즉시",
        "P3",
        "인앱",
        "빌려준 돈, 기억해 둘게요.",
        "{name} · {amount} · {due} 상환.",
        "차용 등록 직후 1회",
        0,
        G,
    ),
    _e(
        "N32",
        "차용",
        "차용증 정보 부족",
        "확인 필요",
        "P1",
        "인앱",
        "차용증에 빈칸이 있어요",
        "{detail}",
        "차용증 필수 정보(원금·상환일 등)가 비어 있을 때",
        1,
        G,
    ),
    _e(
        "N33",
        "차용",
        "상대 확인 대기",
        "일정 경과",
        "P2",
        "조건부",
        "아직 확인 전이에요",
        "{name}가 차용증 링크를 열지 않았어요.",
        "상대 확인 요청 뒤 3일이 지나도 확인하지 않았을 때 (7일 간격)",
        7,
        G,
    ),
    _e(
        "N34",
        "차용",
        "상대 약속 확인",
        "실제 확인",
        "P3",
        "푸시",
        "약속, 둘 다 확인했어요.",
        "{name}가 차용증 v{version}을 확인했어요.",
        "상대가 차용증을 확인했을 때 (버전당 1회)",
        0,
        G,
    ),
    _e(
        "N35",
        "차용",
        "상대 수정 요청",
        "발생 시",
        "P1",
        "푸시",
        "{name}가 수정을 요청했어요",
        "상환일을 {new_due}로 바꾸고 싶대요.",
        "상대가 조건 수정을 요청했을 때 (요청당 1회)",
        0,
        G,
    ),
    _e(
        "N36",
        "차용",
        "상환 사전 안내",
        "D-3",
        "P1",
        "푸시",
        "입금은 쉽고, 입 떼기는 어렵고.",
        "{name} 상환 예정일까지 3일 남았어요.",
        "활성 차용의 상환일 D-3, 알림을 켰을 때 (기한·조건 버전당 1회)",
        1,
        G,
        sendable=True,
    ),
    _e(
        "N37",
        "차용",
        "상환 당일",
        "D0",
        "P1",
        "푸시",
        "오늘은 돈 얘기해도 되는 날.",
        "{name} 상환 예정일이 오늘이에요.",
        "활성 차용의 상환일 당일 (기한·조건 버전당 1회)",
        0,
        G,
        sendable=True,
    ),
    _e(
        "N38",
        "차용",
        "상환 기록 미확인",
        "D+3",
        "P1",
        "조건부",
        "상환 여부를 확인해 주세요.",
        "받은 기록이 아직 없어요. 받으셨다면 기록해 주세요.",
        "상환일 D+3이 지나고 상환 기록이 없을 때. '못 받았다'고 단정하지 않음",
        1,
        G,
    ),
    _e(
        "N39",
        "차용",
        "장기 상환 미확인",
        "D+7 이후",
        "P1",
        "인앱 우선",
        "상환 여부를 확인해 주세요",
        "예정일이 7일 지났어요. 못 받았다고 단정하지 않아요.",
        "상환일 D+7 이후에도 기록이 없을 때 7일 간격",
        7,
        G,
    ),
    _e(
        "N40",
        "차용",
        "분할 상환",
        "회차 D-3/0",
        "P1",
        "푸시",
        "분할 상환 {round}회차가 {n}일 남았어요",
        "이번 회차 {amount} · {due}.",
        "분할 상환 회차 D-3·D-0 (회차당 1회)",
        1,
        G,
    ),
    _e(
        "N41",
        "차용",
        "일부 상환",
        "확정 시",
        "P3",
        "인앱",
        "반가운 소식, 남은 약속.",
        "{amount}을 받았어요. 남은 금액은 {remaining}이에요.",
        "일부 상환이 확정됐을 때 (상환 기록당 1회)",
        0,
        G,
    ),
    _e(
        "N42",
        "차용",
        "잔액 변경",
        "확정 시",
        "P3",
        "인앱",
        "남은 금액을 고쳤어요",
        "합의한 대로 남은 금액을 {remaining}(으)로 바꿨어요.",
        "양측 합의로 잔액이 바뀌었을 때",
        0,
        G,
    ),
    _e(
        "N43",
        "차용",
        "상환일 변경 요청",
        "발생 시",
        "P1",
        "푸시",
        "상환일 변경 요청이 왔어요",
        "{name}가 {new_due}로 미루고 싶대요.",
        "상대가 상환일 변경을 요청했을 때",
        0,
        G,
    ),
    _e(
        "N44",
        "차용",
        "변경 합의",
        "양측 확인",
        "P3",
        "푸시",
        "새 날짜에 둘 다 동의했어요.",
        "상환일이 {new_due}로 바뀌었어요 · 차용증 v{version}.",
        "변경 요청을 양측이 확인했을 때",
        0,
        G,
    ),
    _e(
        "N45",
        "차용",
        "변경 요청 철회",
        "확인 시",
        "P1",
        "푸시",
        "변경 요청이 취소됐어요",
        "상환일은 원래대로 {due}이에요.",
        "상대가 변경 요청을 철회했을 때",
        0,
        G,
    ),
    _e(
        "N46",
        "차용",
        "증빙 불일치",
        "확인 필요",
        "P1",
        "인앱 우선",
        "기록이 서로 달라요",
        "{detail}",
        "이체 증빙과 기록 금액이 다를 때 (불일치 건당 1회)",
        0,
        G,
    ),
    _e(
        "N47",
        "차용",
        "상환 확인 요청서",
        "생성 완료",
        "P1",
        "조건부",
        "확인 요청 문구를 준비했어요",
        "보낼지는 직접 정해 주세요.",
        "상환 확인 문구 초안이 만들어졌을 때",
        0,
        G,
    ),
    _e(
        "N48",
        "차용",
        "전액 상환·확인 대기",
        "상태 변경",
        "P3",
        "인앱",
        "다 받은 것 같아요",
        "{name} 확인이 오면 완료로 정리할게요.",
        "전액 상환 기록은 있으나 상대 확인을 기다릴 때",
        0,
        G,
    ),
    _e(
        "N49",
        "차용",
        "양측 약속 완료",
        "조건 충족",
        "P3",
        "푸시",
        "돈독한 사이. 돈도 돌아온 사이.",
        "{name}와의 약속이 끝났어요.",
        "양측이 상환 완료를 확인했을 때 (약속당 1회)",
        0,
        G,
    ),
    _e(
        "N50",
        "차용",
        "상환 기록 정정",
        "확정 시",
        "P1",
        "조건부",
        "상환 기록을 정정했어요",
        "{detail}",
        "상환 기록을 정정했을 때 (정정당 1회)",
        0,
        G,
    ),
)

CATALOG: dict[str, CatalogEntry] = {e.code: e for e in CATALOG_LIST}

# 지금 데이터로 실제 발행하는 코드 (카탈로그 sendable과 같은 목록)
SENDABLE_CODES: frozenset[str] = frozenset(e.code for e in CATALOG_LIST if e.sendable)

# 기존 알림 코드 → 카탈로그 코드
LEGACY_CODE_MAP: dict[str, str] = {
    "HOLD": "N24",
    "PASS_EXPIRY": "N09",
    "N20": "N20",
    "N28": "N28",
    "N36": "N36",
    "N37": "N37",
}

RISK_CODES: frozenset[str] = frozenset(
    e.code for e in CATALOG_LIST if e.classification is Classification.RISK
)


def entry(code: str) -> CatalogEntry:
    """카탈로그에서 코드로 찾는다. 없는 코드는 KeyError."""
    return CATALOG[code]


def has(code: str) -> bool:
    return code in CATALOG


def is_risk(code: str) -> bool:
    e = CATALOG.get(code)
    return e is not None and e.classification is Classification.RISK


def title_for(code: str, **values: object) -> str:
    """코드 제목 템플릿 렌더. 모르는 코드는 코드 그대로."""
    e = CATALOG.get(code)
    return e.title(**values) if e else code


def body_for(code: str, **values: object) -> str:
    e = CATALOG.get(code)
    return e.body(**values) if e else ""


def min_interval_for(code: str) -> int:
    e = CATALOG.get(code)
    return e.min_interval_days if e else 0


def catalog_code_for_legacy(legacy_code: str, *, offset: int | None = None) -> str:
    """기존 코드(HOLD·PASS_EXPIRY 등)를 카탈로그 코드로 옮긴다."""
    if legacy_code == "PASS_EXPIRY":
        return "N10" if offset == 0 else "N09"
    return LEGACY_CODE_MAP.get(legacy_code, legacy_code)


def sendable_codes() -> frozenset[str]:
    return SENDABLE_CODES


def validate_catalog() -> list[str]:
    """카탈로그 무결성 검사. 문제 목록을 돌려준다 (비면 통과)."""
    errors: list[str] = []
    expected = [f"N{i:02d}" for i in range(1, 51)]
    codes = [e.code for e in CATALOG_LIST]
    if codes != expected:
        errors.append("N01–N50 코드가 순서대로 50개가 아님")
    if len(CATALOG) != len(CATALOG_LIST):
        errors.append("중복 코드가 있음")
    for e in CATALOG_LIST:
        if e.priority not in PRIORITIES:
            errors.append(f"{e.code}: 모르는 우선순위 {e.priority}")
        if e.channel not in CHANNELS:
            errors.append(f"{e.code}: 모르는 채널 {e.channel}")
        if not e.title_template.strip():
            errors.append(f"{e.code}: 제목 템플릿 없음")
        if not e.condition.strip():
            errors.append(f"{e.code}: 조건부 규칙 없음")
        if e.min_interval_days < 0:
            errors.append(f"{e.code}: 최소 간격이 음수")
    for code in LEGACY_CODE_MAP.values():
        if code not in CATALOG:
            errors.append(f"기존 코드 매핑 대상이 카탈로그에 없음: {code}")
    return errors
