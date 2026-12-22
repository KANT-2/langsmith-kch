"""OCR 보완 (01-04 쪽 번호 보존 · 01-11 개인정보 마스킹 · 01-12 비용 한도).

- 쪽 경계를 먼저 나누고(폼피드·"--- 2쪽 ---"·[p.2] 표지), 쪽마다 조항을 원문 그대로 잘라
  `page`·`page_known`과 함께 보존한다. 텍스트가 없으면 쪽을 지어내지 않는다(page=None).
- 원문 텍스트는 마스킹한 것만 저장한다. 주민등록번호·휴대전화·카드번호·이메일·계좌번호를
  가리고, 사업자등록번호는 개인정보가 아니므로 가리지 않는다. 마스킹 뒤에도 같은 패턴이
  남아 있으면(감지 실패) 원문 텍스트를 저장하지 않는다(fail-closed).
- Vision OCR 호출은 세션(사용자)별 하루/월 한도를 차감한다. 넘으면 429. 규칙 stub은 무료.
"""

from __future__ import annotations

import copy
import hashlib
import re
from datetime import datetime
from typing import Any

from app.approval.store import KST
from app.approval.store import now as _now

# ---------------------------------------------------------------- 개인정보 마스킹

_RRN = re.compile(r"(?<!\d)(\d{6})\s*[-–]\s*([1-8]\d{6})(?!\d)")
_CARD = re.compile(r"(?<!\d)(?:\d{4}[- ]?){3}\d{4}(?!\d)")
_PHONE = re.compile(r"(?<!\d)(01[016789])[-. ]?(\d{3,4})[-. ]?(\d{4})(?!\d)")
_EMAIL = re.compile(r"([A-Za-z0-9._%+-]+)@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
_ACCOUNT = re.compile(r"(?<!\d)(\d{2,6})-(\d{2,6})-(\d{3,8})(?!\d)")
_BIZ_LABEL = re.compile(r"사업자\s*(?:등록)?\s*번호")


def _stars(s: str) -> str:
    return "*" * len(s)


def _mask_line(line: str, kinds: list[str]) -> str:
    """한 줄 안의 개인정보만 가린다. 사업자등록번호 줄의 3단 숫자는 계좌로 보지 않는다."""
    biz_line = bool(_BIZ_LABEL.search(line))

    def rrn(m: re.Match) -> str:
        kinds.append("rrn")
        return f"{_stars(m.group(1))}-{_stars(m.group(2))}"

    def card(m: re.Match) -> str:
        kinds.append("card")
        return _stars(m.group(0)).replace("-", "-").replace(" ", " ")

    def phone(m: re.Match) -> str:
        kinds.append("phone")
        return f"{_stars(m.group(1))}-{_stars(m.group(2))}-{_stars(m.group(3))}"

    def email(m: re.Match) -> str:
        kinds.append("email")
        local = m.group(1)
        # 남긴 글자가 로컬파트 문자로 남으면 마스킹 뒤 스캔에 다시 걸리므로 전부 가린다
        return f"{'*' * max(len(local), 3)}@{m.group(2)}"

    def account(m: re.Match) -> str:
        if biz_line:
            return m.group(0)
        kinds.append("account")
        return "-".join(_stars(g) for g in m.groups())

    out = _RRN.sub(rrn, line)
    out = _CARD.sub(card, out)
    out = _PHONE.sub(phone, out)
    out = _EMAIL.sub(email, out)
    out = _ACCOUNT.sub(account, out)
    return out


def mask_pii(text: str) -> tuple[str, list[dict[str, Any]]]:
    """(마스킹한 텍스트, 마스크 기록). 기록에는 원문 값을 넣지 않는다."""
    if not text:
        return text, []
    kinds: list[str] = []
    out_lines = [_mask_line(line, kinds) for line in text.splitlines()]
    # splitlines는 끝 개행을 잃을 수 있어 원문의 개행 구조를 유지한다
    out = "\n".join(out_lines)
    if text.endswith("\n") and not out.endswith("\n"):
        out += "\n"
    masks = [{"kind": k} for k in kinds]
    return out, masks


def scan_pii(text: str) -> list[str]:
    """아직 남아 있는 개인정보 패턴 종류. 마스킹 검증(fail-closed)에 쓴다."""
    if not text:
        return []
    kinds: list[str] = []
    for line in text.splitlines():
        _mask_line(line, kinds)
    return kinds


def mask_deep(
    value: Any, *, skip_keys: frozenset[str] = frozenset()
) -> tuple[Any, list[dict[str, Any]]]:
    """dict/list 안의 모든 문자열을 마스킹한다. skip_keys 필드(예: 사업자등록번호)는 그대로 둔다."""
    masks: list[dict[str, Any]] = []

    def walk(v: Any) -> Any:
        if isinstance(v, str):
            masked, m = mask_pii(v)
            masks.extend(m)
            return masked
        if isinstance(v, list):
            return [walk(x) for x in v]
        if isinstance(v, dict):
            return {k: (x if k in skip_keys else walk(x)) for k, x in v.items()}
        return v

    return walk(copy.deepcopy(value)), masks


# ---------------------------------------------------------------- 쪽·조항 보존 (01-04)

_PAGE_MARK = re.compile(
    r"^\s*(?:[-=_*]{2,}\s*)?(?:(?:페이지|page|p\.?)\s*(\d+)|(\d+)\s*쪽)\s*(?:쪽)?\s*(?:[-=_*]{2,})?\s*$",
    re.IGNORECASE,
)
_INLINE_PAGE = re.compile(r"\[\s*(?:p\.?|페이지|page)\s*(\d+)\s*\]", re.IGNORECASE)
_HEADING_ARTICLE = re.compile(
    r"^(?P<head>제\s*\d+\s*조(?:\s*의\s*\d+)?(?:\s*\([^)]{0,40}\))?)(?P<rest>.*)$"
)
_HEADING_CIRCLED = re.compile(r"^(?P<head>[①-⑩](?:\s*[^\n]{0,30})?)(?P<rest>.*)$")
_HEADING_NUM_KW = re.compile(
    r"^(?P<head>\d{1,2}[.)]\s*(?:환불|위약금|해지|해제|양도|승계|이용|회원|개인정보|분쟁|관할|기타|수강|중도|연기|휴회|유효기간|만료|책임|손해배상|계약|할부|결제)[^\n]{0,30})(?P<rest>.*)$"
)
_HEADING_BULLET = re.compile(r"^(?P<head>[■□◆▶●]\s*[^\n]{1,30})(?P<rest>.*)$")
_CLAUSE_TITLE_HINT = re.compile(r"\(([^)]{1,30})\)")


def split_pages(text: str) -> tuple[list[tuple[int, str]], str]:
    """[(쪽 번호, 쪽 텍스트)]와 쪽 번호 출처.

    - 폼피드(\\f)가 있으면 그 경계로 나눈다 (번호는 1부터).
    - '페이지 2' / '[p.2]' 표지가 있으면 그 번호를 쓴다.
    - 표지가 없으면 텍스트 전체를 1쪽으로 보되 page_source='single_page'로 명시한다.
    - 텍스트가 비어 있으면 [] (쪽을 지어내지 않는다).
    """
    if not text or not text.strip():
        return [], "none"
    if "\f" in text:
        parts = text.split("\f")
        return [(i + 1, p) for i, p in enumerate(parts) if p.strip()], "form_feed"
    lines = text.splitlines()
    if any(_PAGE_MARK.match(ln) for ln in lines):
        pages: list[tuple[int, str]] = []
        current_no: int | None = None
        buf: list[str] = []
        for ln in lines:
            m = _PAGE_MARK.match(ln)
            if m:
                if current_no is not None and "\n".join(buf).strip():
                    pages.append((current_no, "\n".join(buf)))
                current_no = int(m.group(1) or m.group(2))
                buf = []
            else:
                buf.append(ln)
        if current_no is not None and "\n".join(buf).strip():
            pages.append((current_no, "\n".join(buf)))
        if pages:
            return pages, "page_marker"
    if _INLINE_PAGE.search(text):
        pages = []
        current_no = 1
        buf = []
        for ln in lines:
            m = _INLINE_PAGE.search(ln)
            if m:
                if "\n".join(buf).strip():
                    pages.append((current_no, "\n".join(buf)))
                current_no = int(m.group(1))
                buf = [ln[: m.start()] + ln[m.end() :]]
            else:
                buf.append(ln)
        if "\n".join(buf).strip():
            pages.append((current_no, "\n".join(buf)))
        return pages, "inline_page_marker"
    return [(1, text)], "single_page"


def _match_heading(line: str) -> tuple[str, str, str] | None:
    """(머리글, 제목, 첫 줄에 붙은 본문) 또는 None."""
    s = line.strip()
    for rx in (_HEADING_ARTICLE, _HEADING_CIRCLED, _HEADING_NUM_KW, _HEADING_BULLET):
        m = rx.match(s)
        if m:
            head, rest = m.group("head").strip(), m.group("rest").strip()
            return head, _clause_title(head), rest
    return None


def _clause_title(heading: str) -> str:
    m = _CLAUSE_TITLE_HINT.search(heading)
    if m:
        return m.group(1).strip()
    cleaned = re.sub(
        r"^(?:제\s*\d+\s*조(?:\s*의\s*\d+)?|[①-⑩]|\d{1,2}[.)]|[■□◆▶●])\s*", "", heading
    )
    return (cleaned or heading).strip()[:40]


def _clauses_in_page(page_no: int, page_text: str) -> list[dict[str, Any]]:
    lines = page_text.splitlines()
    offsets: list[int] = []
    offset = 0
    for ln in lines:
        offsets.append(offset)
        offset += len(ln) + 1  # splitlines 기준 '\n' 길이
    starts: list[tuple[int, str, str, str]] = []  # (줄, 머리글, 제목, 첫 줄 본문)
    for i, ln in enumerate(lines):
        hit = _match_heading(ln)
        if hit:
            starts.append((i, *hit))
    out: list[dict[str, Any]] = []
    for n, (s, heading, title, rest) in enumerate(starts, 1):
        e = starts[n][0] if n < len(starts) else len(lines)
        block_lines = lines[s:e]
        text = "\n".join(block_lines).strip()
        if len(text) < len(heading) + 2:  # 제목만 있고 본문이 없는 줄은 조항으로 보지 않는다
            continue
        body_text = "\n".join([*([rest] if rest else []), *block_lines[1:]]).strip()
        char_start = offsets[s]
        char_end = offsets[e - 1] + len(lines[e - 1])
        out.append(
            {
                "clause_id": f"p{page_no}-c{n}",
                "title": title,
                "heading": heading,
                "text": text,
                "body": body_text or text,
                "page": page_no,
                "page_known": True,
                "char_start": char_start,
                "char_end": char_end,
            }
        )
    return out


def extract_clauses(pages: list[tuple[int, str]], page_source: str) -> list[dict[str, Any]]:
    """쪽마다 조항 머리(제N조·①·1. 환불 …)로 나눠 원문을 그대로 보존한다."""
    out: list[dict[str, Any]] = []
    known = page_source != "none"
    for page_no, text in pages:
        for c in _clauses_in_page(page_no, text):
            c["page_known"] = known
            out.append(c)
    return out


def build_source_record(
    *, text: str, draft: dict[str, Any], parser: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    """파싱 결과에서 (마스킹된 원문·쪽·조항 기록, 마스킹된 draft)을 만든다."""
    pages, page_source = split_pages(text or "")
    clauses = extract_clauses(pages, page_source)
    # 원문·조항은 마스킹한 뒤에만 보관한다
    masked_clauses, m_clauses = mask_deep(clauses)
    masked_pages = [{"page": no, "text": mask_pii(txt)[0]} for no, txt in pages]
    raw_masked, m_text = mask_pii(text or "")
    # 마스킹 뒤에 아직 패턴이 남아 있으면(감지 실패) 원문을 저장하지 않는다 (fail-closed)
    residual = scan_pii(raw_masked)
    residual += [k for p in masked_pages for k in scan_pii(p["text"])]
    residual += [
        k
        for c in masked_clauses
        for k in scan_pii(str(c.get("text", "")) + str(c.get("title", "")))
    ]
    store_text = not residual
    # 사업자등록번호는 공개 정보라 가리지 않는다 (개인정보 패턴과 숫자 모양이 비슷함)
    masked_draft, m_draft = mask_deep(draft, skip_keys=frozenset({"biz_reg_no", "business_reg_no"}))
    # 조항이 있으면 draft.contract.clauses 에도 ContractClause 모양으로 넣는다 (기존 스키마 그대로)
    if masked_clauses:
        contract = masked_draft.setdefault("contract", {})
        if isinstance(contract, dict) and not contract.get("clauses"):
            contract["clauses"] = [
                {"clause_id": c["clause_id"], "title": c["title"], "text": c["text"]}
                for c in masked_clauses
            ]
    record: dict[str, Any] = {
        "page_count": len(pages),
        "page_source": page_source,
        "pages": masked_pages if store_text else [],
        "clauses": masked_clauses if store_text else [],
        "source_text_masked": raw_masked[:50000] if store_text else None,
        "source_text_sha256": hashlib.sha256(raw_masked.encode("utf-8")).hexdigest()
        if store_text
        else None,
        "privacy": {
            "masked": bool(m_text or m_clauses or m_draft),
            "count": len(m_text) + len(m_draft),
            "kinds": sorted({m["kind"] for m in (m_text + m_clauses + m_draft)}),
            "source_stored": store_text,
        },
        "parser": parser,
    }
    return record, masked_draft


PASS_CLAUSES = "pass_clauses"


def save_pass_clauses(store, pass_, intake: dict[str, Any]) -> None:
    """확정된 이용권에 intake 의 쪽·조항 원문 기록을 붙인다."""
    clauses = intake.get("clauses") or []
    if not clauses and not intake.get("source_text_masked"):
        return
    body = {
        "pass_id": pass_.pass_id,
        "contract_version": pass_.contract.version,
        "intake_id": intake.get("intake_id"),
        "page_count": intake.get("page_count"),
        "page_source": intake.get("page_source"),
        "clauses": clauses,
        "source_text_masked": intake.get("source_text_masked"),
        "source_text_sha256": intake.get("source_text_sha256"),
        "privacy": intake.get("privacy") or {},
    }
    with store.lock:
        store.put_doc(PASS_CLAUSES, pass_.pass_id, body)


def get_pass_clauses(store, pass_) -> dict[str, Any]:
    """저장된 쪽·조항 기록. 없으면 이용권 조항에 쪽 불명을 붙여 돌려준다."""
    hit = store.get_doc(PASS_CLAUSES, pass_.pass_id)
    if hit is not None:
        _, body = hit
        clauses = [
            {
                **c,
                "page_known": bool(c.get("page") is not None and c.get("page_known", True)),
            }
            for c in (body.get("clauses") or [])
        ]
        return {
            "pass_id": pass_.pass_id,
            "page_count": body.get("page_count"),
            "page_source": body.get("page_source"),
            "source_text_sha256": body.get("source_text_sha256"),
            "clauses": clauses,
        }
    clauses = [
        {
            "clause_id": c.clause_id,
            "title": c.title,
            "text": c.text,
            "page": None,
            "page_known": False,
        }
        for c in pass_.contract.clauses
    ]
    return {
        "pass_id": pass_.pass_id,
        "page_count": None,
        "page_source": "none",
        "source_text_sha256": None,
        "clauses": clauses,
    }


def verify_clause_quotes(store, pass_) -> dict[str, Any]:
    """보존한 조항 원문이 보존한 원문 텍스트 안에 그대로 있는지 확인한다."""
    hit = store.get_doc(PASS_CLAUSES, pass_.pass_id)
    source = (hit[1].get("source_text_masked") if hit else None) or ""
    out = []
    for c in get_pass_clauses(store, pass_)["clauses"]:
        text = (c.get("text") or "").strip()
        ok = bool(text and source and text in source)
        out.append({**c, "quote_verified": ok if source else None})
    return {"pass_id": pass_.pass_id, "clauses": out}


# ---------------------------------------------------------------- OCR 비용 한도 (01-12)

OCR_LEDGER = "ocr_usage"


class OcrBudgetExceeded(Exception):
    def __init__(self, kind: str, detail: str, retry_after: int = 3600) -> None:
        super().__init__(detail)
        self.code = "ocr_budget_exceeded"
        self.kind = kind
        self.detail = detail
        self.status = 429
        self.retry_after = retry_after


def _period(as_of: datetime) -> tuple[str, str]:
    kst = as_of.astimezone(KST) if as_of.tzinfo else as_of.replace(tzinfo=KST)
    return kst.date().isoformat(), kst.strftime("%Y-%m")


def _ledger(store) -> dict[str, Any]:
    hit = store.get_doc(OCR_LEDGER, "ledger")
    return dict(hit[1]) if hit else {}


def limits_from(settings: Any, override: dict[str, Any] | None = None) -> dict[str, Any]:
    base = {
        "daily": int(getattr(settings, "ocr_daily_call_limit", 20)),
        "monthly": int(getattr(settings, "ocr_monthly_call_limit", 100)),
        "cost_per_call_usd": float(getattr(settings, "ocr_cost_per_call_usd", 0.01)),
    }
    if override:
        base.update({k: v for k, v in override.items() if v is not None})
    return base


def ocr_usage(
    store, *, as_of: datetime | None = None, limits: dict[str, Any] | None = None
) -> dict:
    """지금 기간의 사용량·남은 한도. 0 한도는 '끔'이 아니라 '호출 금지'로 본다."""
    at = as_of or _now()
    day, month = _period(at)
    led = _ledger(store)
    day_calls = led.get("day_calls", 0) if led.get("day") == day else 0
    month_calls = led.get("month_calls", 0) if led.get("month") == month else 0
    lim = limits or limits_from(None)
    return {
        "as_of": at.isoformat(),
        "day": day,
        "month": month,
        "day_calls": day_calls,
        "month_calls": month_calls,
        "total_calls": int(led.get("total_calls", 0)),
        "day_limit": lim["daily"],
        "month_limit": lim["monthly"],
        "day_remaining": max(int(lim["daily"]) - day_calls, 0),
        "month_remaining": max(int(lim["monthly"]) - month_calls, 0),
        "est_cost_usd": round(float(led.get("est_cost_usd", 0.0)), 4),
    }


def reserve_ocr_call(store, *, as_of: datetime | None = None, limits: dict[str, Any]) -> dict:
    """유료 OCR 호출 1회를 한도 안에서 차감한다. 넘으면 OcrBudgetExceeded(429)."""
    at = as_of or _now()
    day, month = _period(at)
    with store.lock:
        led = _ledger(store)
        day_calls = led.get("day_calls", 0) if led.get("day") == day else 0
        month_calls = led.get("month_calls", 0) if led.get("month") == month else 0
        if day_calls >= int(limits["daily"]):
            raise OcrBudgetExceeded(
                "daily",
                f"오늘 OCR 호출 한도({limits['daily']}회)를 다 썼어요. 내일 다시 시도해 주세요",
            )
        if month_calls >= int(limits["monthly"]):
            raise OcrBudgetExceeded(
                "monthly",
                f"이번 달 OCR 호출 한도({limits['monthly']}회)를 다 썼어요. "
                "다음 달에 다시 시도해 주세요",
            )
        new = {
            "day": day,
            "month": month,
            "day_calls": day_calls + 1,
            "month_calls": month_calls + 1,
            "total_calls": int(led.get("total_calls", 0)) + 1,
            "est_cost_usd": round(
                float(led.get("est_cost_usd", 0.0)) + float(limits.get("cost_per_call_usd", 0.0)), 6
            ),
            "updated_at": at.isoformat(),
        }
        store.put_doc(OCR_LEDGER, "ledger", new)
    return new


def is_paid_parser(parser: Any) -> bool:
    """실제 유료 Vision 호출을 하는 파서인지 (테스트 fake·규칙 stub은 무료)."""
    return getattr(parser, "name", "") == "openai_vision"


def intake_record_to_disk_safe(intake: dict[str, Any]) -> dict[str, Any]:
    """저장 전에 절대 원문 PII가 남지 않도록 한 번 더 확인한다 (방어선)."""
    out = dict(intake)
    if out.get("source_text_masked") and scan_pii(out["source_text_masked"]):
        out["source_text_masked"] = None
        out["source_text_sha256"] = None
        out["pages"] = []
        out["privacy"] = {**(out.get("privacy") or {}), "source_stored": False}
    return out


def clauses_for_draft_from_text(text: str) -> list[dict[str, Any]]:
    """테스트·도구용 간단 함수: 텍스트 → 마스킹된 조항 목록."""
    pages, src = split_pages(text)
    clauses = extract_clauses(pages, src)
    masked, _ = mask_deep(clauses)
    return masked


__all__ = [
    "OcrBudgetExceeded",
    "PASS_CLAUSES",
    "build_source_record",
    "clauses_for_draft_from_text",
    "extract_clauses",
    "get_pass_clauses",
    "intake_record_to_disk_safe",
    "is_paid_parser",
    "limits_from",
    "mask_deep",
    "mask_pii",
    "ocr_usage",
    "reserve_ocr_call",
    "save_pass_clauses",
    "scan_pii",
    "split_pages",
    "verify_clause_quotes",
]
