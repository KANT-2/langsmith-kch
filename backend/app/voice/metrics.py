"""음성 전사 정확도 지표 — 글자 오류율(CER) + 금액·날짜·이름 정확 일치.

음성 브리핑·대화에서 중요한 것은 "글자가 대충 맞는가"보다 **금액·날짜·이름을 틀리지 않는가**다.
그래서 CER와 함께 기준 문장의 핵심 개체가 인식 결과에 그대로 있는지 따로 센다.

- 금액: "162만 원" · "1,620,000원" · "백육십이만 원"을 같은 금액(1,620,000원)으로 본다
- 날짜: "2027년 1월 10일" · "2027-01-10"을 같은 날짜로 본다. 연도가 빠지면 다른 것으로 센다
- 이름: 기준 이름 목록(없으면 "○○님" 존칭의 이름)을 인식 결과가 같은 이름으로 담았는지 본다
- CER: 공백·문장부호를 뺀 글자 편집 거리 / 기준 글자 수 (0이면 완전 일치)

숫자 표기는 말로 읽을 때와 받아쓸 때 달라질 수 있어(예: "162만 원"→"162만원",
"백육십이만 원") 금액·날짜는 정규화 값으로 비교한다. 실제 모델 품질은 사용자 PC에서
``scripts/voice_local_check.py``로 측정하며, 이 모듈은 순수 함수라 단위 테스트로 고정한다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field

_STRIP = re.compile(r"[\s.,!?·~\-\[\]{}()\"'“”‘’]")
_KO_DIGITS = {
    "영": 0,
    "일": 1,
    "이": 2,
    "삼": 3,
    "사": 4,
    "오": 5,
    "육": 6,
    "칠": 7,
    "팔": 8,
    "구": 9,
}
_KO_SMALL_UNITS = {"십": 10, "백": 100, "천": 1000}
_KO_BIG_UNITS = {"만": 10_000, "억": 100_000_000}

_ARABIC_MONEY = re.compile(
    r"(\d[\d,]*)\s*(억|만)\s*(?:(\d[\d,]*)\s*)?(?:원|원은|원이고|원이에요|원입니다)?"
)
_PLAIN_MONEY = re.compile(r"(\d{1,3}(?:,\d{3})+|\d{3,})\s*원")
_KO_MONEY = re.compile(r"([영일이삼사오육칠팔구십백천만억]+)\s*원")

_DATE_YMD_KO = re.compile(r"(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일")
_DATE_MD_KO = re.compile(r"(?<!\d)(\d{1,2})\s*월\s*(\d{1,2})\s*일")
_DATE_ISO = re.compile(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})")
_HONORIFIC = re.compile(r"([가-힣]{2,4})\s*님")


def normalize(text: str) -> str:
    return _STRIP.sub("", text or "")


def cer(reference: str, hypothesis: str) -> float:
    """글자 오류율 = 편집 거리 / 기준 글자 수 (공백·문장부호 제외)."""
    r, h = normalize(reference), normalize(hypothesis)
    if not r:
        return 0.0 if not h else 1.0
    prev = list(range(len(h) + 1))
    for i, rc in enumerate(r, 1):
        cur = [i] + [0] * len(h)
        for j, hc in enumerate(h, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (rc != hc))
        prev = cur
    return round(prev[-1] / len(r), 4)


def korean_number_to_int(text: str) -> int | None:
    """'백육십이만' 같은 고유어 수 표기를 정수로. 해석할 수 없으면 None."""
    s = (text or "").replace(" ", "")
    if not s:
        return None
    total = section = num = 0
    for ch in s:
        if ch in _KO_DIGITS:
            num = _KO_DIGITS[ch]
        elif ch in _KO_SMALL_UNITS:
            section += (num or 1) * _KO_SMALL_UNITS[ch]
            num = 0
        elif ch in _KO_BIG_UNITS:
            total += (section + num or 1) * _KO_BIG_UNITS[ch]
            section = num = 0
        else:
            return None
    return total + section + num


def extract_money(text: str) -> list[int]:
    """문장에서 원 단위 금액을 뽑아 정수 목록으로. 중복은 한 번만."""
    s = text or ""
    found: list[int] = []
    taken: list[tuple[int, int]] = []
    for m in _ARABIC_MONEY.finditer(s):
        base = int(m.group(1).replace(",", ""))
        unit = _KO_BIG_UNITS[m.group(2)]
        value = base * unit
        if m.group(3):
            tail = int(m.group(3).replace(",", ""))
            # '1억 2000만'처럼 뒤에 붙은 작은 단위: '만'이면 만을 곱한다
            value += tail * (10_000 if m.group(2) == "억" else 1)
        found.append(value)
        taken.append(m.span())
    for m in _PLAIN_MONEY.finditer(s):
        if any(a <= m.start() < b for a, b in taken):
            continue
        found.append(int(m.group(1).replace(",", "")))
        taken.append(m.span())
    for m in _KO_MONEY.finditer(s):
        if any(a <= m.start() < b for a, b in taken):
            continue
        value = korean_number_to_int(m.group(1))
        if value:
            found.append(value)
        taken.append(m.span())
    return list(dict.fromkeys(found))


def extract_dates(text: str) -> list[str]:
    """날짜를 'YYYY-MM-DD'(연도 없으면 '--MM-DD')로. 중복은 한 번만."""
    s = text or ""
    out: list[str] = []
    taken: list[tuple[int, int]] = []
    for m in _DATE_YMD_KO.finditer(s):
        out.append(f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}")
        taken.append(m.span())
    for m in _DATE_ISO.finditer(s):
        if any(a <= m.start() < b for a, b in taken):
            continue
        out.append(f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}")
        taken.append(m.span())
    for m in _DATE_MD_KO.finditer(s):
        if any(a <= m.start() < b for a, b in taken):
            continue
        out.append(f"--{int(m.group(1)):02d}-{int(m.group(2)):02d}")
        taken.append(m.span())
    return list(dict.fromkeys(out))


def extract_names(text: str, names: Iterable[str] | None = None) -> list[str]:
    """기준 이름 목록(있으면) 또는 '○○님' 존칭에서 이름을 뽑는다."""
    s = text or ""
    out: list[str] = []
    for name in names or ():
        if isinstance(name, str) and name.strip() and name.strip() in s:
            out.append(name.strip())
    for m in _HONORIFIC.finditer(s):
        name = m.group(1).strip()
        if name and name not in out:
            out.append(name)
    return list(dict.fromkeys(out))


@dataclass
class EntityCheck:
    expected: list = field(default_factory=list)
    got: list = field(default_factory=list)
    missing: list = field(default_factory=list)
    exact: bool = True

    def as_dict(self) -> dict:
        return asdict(self)


def entity_report(reference: str, hypothesis: str, *, names: Iterable[str] | None = None) -> dict:
    """기준 문장 대비 인식 결과의 금액·날짜·이름 일치 여부."""
    ref_names = extract_names(reference, names) or list(names or ())
    ref_money, got_money = extract_money(reference), extract_money(hypothesis)
    ref_dates, got_dates = extract_dates(reference), extract_dates(hypothesis)
    got_names = extract_names(hypothesis, ref_names or names)
    money = EntityCheck(
        expected=ref_money,
        got=got_money,
        missing=[v for v in ref_money if v not in got_money],
        exact=all(v in got_money for v in ref_money),
    )
    dates = EntityCheck(
        expected=ref_dates,
        got=got_dates,
        missing=[v for v in ref_dates if v not in got_dates],
        exact=all(v in got_dates for v in ref_dates),
    )
    name_check = EntityCheck(
        expected=list(ref_names),
        got=got_names,
        missing=[v for v in ref_names if v not in got_names],
        exact=all(v in got_names for v in ref_names),
    )
    return {
        "money": money.as_dict(),
        "dates": dates.as_dict(),
        "names": name_check.as_dict(),
        "entity_exact": money.exact and dates.exact and name_check.exact,
    }


def evaluate_transcript(
    reference: str, hypothesis: str, *, names: Iterable[str] | None = None
) -> dict:
    """CER + 개체 정확도 묶음. voice_local_check·테스트가 같은 함수를 쓴다."""
    report = entity_report(reference, hypothesis, names=names)
    return {"cer": cer(reference, hypothesis), **report}


def key_numbers_match(reference: str, hypothesis: str) -> dict:
    """옛 지표 유지: 기준 문장의 숫자 토큰이 인식 결과에 그대로 있는지(원시 숫자 비교).

    금액·날짜 단위 정확도는 ``evaluate_transcript``/``entity_report``를 쓴다.
    """
    want = re.findall(r"\d+", reference or "")
    got = re.findall(r"\d+", hypothesis or "")
    missing = [w for w in want if w not in got]
    return {"expected": want, "missing": missing, "exact": not missing}
