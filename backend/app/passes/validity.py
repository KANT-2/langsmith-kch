"""이용권 사용 기한 규정과 계약 조항 원문 읽기 (사진·문서 인식 뒤 단계).

피부과·네일·필라테스 등 선결제 이용권에 흔한 규정을 읽는다.
- "2027.03.31까지 사용" / "유효기간 2026.01.01 ~ 2026.12.31" → 적힌 끝 날짜
- "결제일로부터 1년 이내" / "구매 후 6개월" / "등록일부터 90일" → 기준일 + 기간으로 계산
- "올해 안에" / "당해 연도 내" / "12월 31일까지"(연도 없음) → 기준일이 속한 해의 12월 31일
- "첫 시술일부터 6개월"처럼 기준일을 서버가 모르면 날짜를 비우고 확인을 요청한다

계산한 날짜는 추정이다. 항상 "확인해 주세요" 안내를 붙이고, 사용자가 등록 화면에서 고칠 수 있다.
기간 계산은 민법 157·160조(첫날 빼고, 끝 달의 같은 날)를 따른다: 3/15 + 1년 → 다음 해 3/15.
조항은 원문 문장 그대로 저장한다 (요약·추측하지 않음). 판단 근거로 인용할 수 있게.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta

_DATE = r"(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})\s*일?"
_MD = r"(\d{1,2})\s*[.\-/월]\s*(\d{1,2})\s*일?"
_USE = r"(?:사용|이용|유효|소멸|만료|시술|관리)"

# 기준일 낱말 → 어느 날짜를 쓰나
_BASE_PAY = r"결제|구매|구입|결재"
_BASE_SIGN = r"계약|등록|가입|체결|발급"
_BASE_UNKNOWN = r"첫\s*(?:시술|방문|이용|사용|관리|수업)|최초\s*(?:시술|방문|이용|사용)|개시"


@dataclass(frozen=True)
class Validity:
    expires_on: date | None  # 계산·확인된 만료일. 기준일을 모르면 None
    rule: str  # 규정 문장 원문
    basis: str  # 어떻게 정했는지 (사용자에게 보여 줌)
    computed: bool  # True면 기간을 더해 계산한 값 (확인 필요)


def _d(y: str, m: str, d: str) -> date | None:
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


def add_period(base: date, n: int, unit: str) -> date:
    """기준일 + 기간 (끝 달에 같은 날이 없으면 그 달 말일)."""
    if unit in ("일",):
        return base + timedelta(days=n)
    if unit in ("주",):
        return base + timedelta(weeks=n)
    months = n * 12 if unit in ("년",) else n
    y, m = divmod(base.month - 1 + months, 12)
    y, m = base.year + y, m + 1
    return date(y, m, min(base.day, calendar.monthrange(y, m)[1]))


def _sentences(text: str) -> list[str]:
    # 줄바꿈, 또는 한글 뒤 마침표·느낌표 다음에서 자른다 ("2026. 12. 31" 같은 날짜는 자르지 않음)
    parts = re.split(r"\n+|(?<=[가-힣][.!?])\s*|(?<=[!?。])\s+", text)
    return [re.sub(r"\s+", " ", p).strip(" -•·*※") for p in parts if p and p.strip()]


def _won_unit(u: str) -> str:
    return {"달": "개월", "개월": "개월", "년": "년", "해": "년", "일": "일", "주": "주"}.get(u, u)


def read_validity(text: str, *, signed_on: date | None, paid_on: date | None) -> Validity | None:
    """문서 글에서 사용 기한 규정을 하나 찾는다. 없으면 None."""
    for s in _sentences(text):
        # ① 기간 범위: "유효기간 2026.01.01 ~ 2026.12.31" → 끝 날짜
        m = re.search(rf"{_DATE}\s*(?:~|-|부터|〜|∼)\s*{_DATE}", s)
        if m and re.search(rf"{_USE}|기간|기한", s):
            end = _d(*m.groups()[3:6])
            if end:
                return Validity(end, s, f"적힌 기간의 끝 날짜 {end.isoformat()}", False)
        # ② 상대 기간: "결제일로부터 1년 이내", "구매 후 6개월", "첫 시술일부터 3개월"
        m = re.search(
            rf"({_BASE_PAY}|{_BASE_SIGN}|{_BASE_UNKNOWN})\s*(?:일|일자|한\s*날|당일)?\s*"
            rf"(?:로\s*)?(?:부터|후|뒤|기준|이후)?\s*(\d+)\s*(년|해|개월|달|주|일)",
            s,
        )
        if m and re.search(rf"{_USE}|이내|안에|내|까지|동안|기한|기간", s):
            word, n, unit = m.group(1), int(m.group(2)), _won_unit(m.group(3))
            label = f"{n}{unit}"
            if re.match(_BASE_UNKNOWN, word):
                return Validity(
                    None,
                    s,
                    f"'{word.strip()}'부터 {label} — 시작일을 몰라 만료일은 비워 뒀어요",
                    True,
                )
            base, base_name = (
                (paid_on or signed_on, "결제일")
                if re.match(_BASE_PAY, word)
                else (signed_on or paid_on, "계약일")
            )
            if base is None:
                return Validity(
                    None,
                    s,
                    f"{base_name}부터 {label} — {base_name}을 몰라 만료일은 비워 뒀어요",
                    True,
                )
            end = add_period(base, n, unit)
            return Validity(
                end,
                s,
                f"{base_name} {base.isoformat()} + {label} = {end.isoformat()} (계산값)",
                True,
            )
        # ③ 연말: "올해 안에", "당해 연도 내", "연내 소진"
        if re.search(
            r"올\s*해\s*(?:안|내|말|까지)|금년\s*(?:내|말|까지)|당\s*해\s*(?:연도|년도)?\s*(?:안|내|말|까지)|연\s*내|해당\s*연도\s*(?:안|내|말)",
            s,
        ) and re.search(rf"{_USE}|소진|까지|안에|내", s):
            base = paid_on or signed_on
            if base is None:
                return Validity(None, s, "'올해 안에' — 결제일을 몰라 만료일은 비워 뒀어요", True)
            end = date(base.year, 12, 31)
            return Validity(end, s, f"결제한 해({base.year}년)의 12월 31일 (계산값)", True)
        # ④ 적힌 날짜 + 까지 사용
        m = re.search(rf"{_DATE}\s*(?:까지|이전|전까지|내)", s)
        if m and re.search(rf"{_USE}|소진|기한|기간", s):
            end = _d(*m.groups()[:3])
            if end:
                return Validity(end, s, f"적힌 날짜 {end.isoformat()}", False)
        # ⑤ 연도 없는 날짜 + 까지 사용 ("12월 31일까지 사용")
        m = re.search(rf"(?<!\d)(?<![.\-/년])\s*{_MD}\s*(?:까지|이전|전까지)", s)
        if m and re.search(rf"{_USE}|소진|기한", s) and not re.search(r"\d{4}\s*[.\-/년]", s):
            base = paid_on or signed_on
            if base is None:
                return Validity(
                    None, s, "연도가 없는 날짜예요 — 결제일을 몰라 만료일은 비워 뒀어요", True
                )
            mo, dd = int(m.group(1)), int(m.group(2))
            end = _d(str(base.year), str(mo), str(dd))
            if end and end < base:
                end = _d(str(base.year + 1), str(mo), str(dd))
            if end:
                return Validity(
                    end,
                    s,
                    f"연도가 없어 결제일 다음에 오는 {end.isoformat()}로 봤어요 (계산값)",
                    True,
                )
    return None


# 조항 분류: (제목, 찾는 말). 앞에 있는 것이 먼저.
_CLAUSE_KINDS: tuple[tuple[str, str], ...] = (
    (
        "사용 기한",
        rf"{_USE}\s*기한|유효\s*기간|기한\s*(?:이\s*)?(?:지나|경과|만료)|소멸|이내\s*(?:사용|소진)|안에\s*(?:사용|소진)|까지\s*(?:사용|소진)",
    ),
    ("연장·정지", r"연장|홀딩|일시\s*정지|휴회|정지\s*신청"),
    ("양도", r"양도|명의\s*변경|타인\s*(?:사용|이용)|가족\s*(?:사용|이용)|양수"),
    ("환불·해지", r"환불|환급|위약금|공제|수수료|해지|취소"),
)
_LABEL_ONLY = re.compile(r"^[^:：]{1,15}[:：]")


def read_clauses(text: str, limit: int = 8) -> list[dict[str, str]]:
    """규정 문장을 원문 그대로 뽑는다. clause_id는 업로드에서 읽은 조항이라 u1, u2 …"""
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for s in _sentences(text):
        if len(s) < 8 or s in seen:
            continue
        # "결제금액: 1,000,000원"처럼 칸 이름: 값 줄은 규정 문장이 아니다
        if _LABEL_ONLY.match(s):
            rest = re.sub(
                rf"{_DATE}|[\d,.:：~\-\s원회]", "", s.split(":", 1)[-1].split("：", 1)[-1]
            )
            if len(rest) < 6:
                continue
        for title, pat in _CLAUSE_KINDS:
            if re.search(pat, s):
                seen.add(s)
                out.append({"clause_id": f"u{len(out) + 1}", "title": title, "text": s[:300]})
                break
        if len(out) >= limit:
            break
    return out


def apply_to_draft(draft: dict, text: str) -> list[str]:
    """인식 초안(draft)에 사용 기한·조항을 채우고, 사용자에게 보여 줄 안내 문구를 돌려준다.

    - 문서에 만료일이 따로 적혀 있으면 그 값을 두고, 규정 계산값과 다르면 안내만 한다.
    - 조항은 초안에 없을 때만 채운다 (Vision이 이미 뽑았으면 그대로).
    """
    notes: list[str] = []
    contract = draft.setdefault("contract", {})
    payment = draft.get("payment") or {}

    def _date_of(v: object) -> date | None:
        try:
            return date.fromisoformat(str(v)) if v else None
        except ValueError:
            return None

    v = read_validity(
        text,
        signed_on=_date_of(contract.get("signed_on")),
        paid_on=_date_of(payment.get("paid_on")),
    )
    if v is not None:
        current = _date_of(contract.get("expires_on"))
        if current is None and v.expires_on is not None:
            contract["expires_on"] = v.expires_on.isoformat()
            notes.append(
                f"사용 기한 규정 ‘{v.rule[:60]}’ → 만료일 {v.expires_on.isoformat()}"
                + (
                    " (계산값이에요. 가게 기준과 다를 수 있으니 확인해 주세요)"
                    if v.computed
                    else ""
                )
            )
        elif current is not None and v.expires_on is not None and current != v.expires_on:
            notes.append(
                f"적힌 만료일 {current.isoformat()}와 규정 ‘{v.rule[:40]}’ "
                f"계산({v.expires_on.isoformat()})이 달라요 — 확인해 주세요"
            )
        elif v.expires_on is None:
            notes.append(f"사용 기한 규정 ‘{v.rule[:60]}’이 있어요. {v.basis}")
    if not contract.get("clauses"):
        clauses = read_clauses(text)
        if clauses:
            contract["clauses"] = clauses
            notes.append(
                f"계약 규정 {len(clauses)}개를 원문 그대로 읽었어요 "
                f"({', '.join(dict.fromkeys(c['title'] for c in clauses))})"
            )
    if not contract:
        draft.pop("contract", None)
    return notes
