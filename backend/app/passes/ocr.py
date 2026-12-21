"""이용권 문서 인식 어댑터 (Wave 1 / 05).

- `DocumentParser` 인터페이스: 업로드한 bytes → 추출 텍스트 + 이용권 초안(dict)
- `OpenAIVisionParser`: OPENAI_API_KEY가 있을 때 이미지 문서를 Vision 모델로 읽는다
- `RuleBasedParser`: 키가 없거나 테스트할 때 쓰는 규칙 기반 stub.
  UTF-8 텍스트(PDF 안의 텍스트 포함)에서 '업체명·상품명·횟수·금액·날짜·결제방식'을 뽑는다.
- 업로드 파일 검증(확장자·MIME·크기)도 여기서 한다. 실제 파일은 저장하지 않는다
"""

import base64
import json
import re
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.passes import validity

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}
EXT_TO_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}
MIME_TO_EXT = {v: k for k, v in EXT_TO_MIME.items()}
IMAGE_MIMES = {"image/jpeg", "image/png", "image/webp"}


class UploadRejected(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


def validate_upload(
    filename: str | None, content_type: str | None, data: bytes, max_bytes: int
) -> tuple[str, str]:
    """(정리된 filename, 대표 MIME)을 돌려준다. 안 되면 UploadRejected."""
    name = (filename or "").strip()
    ext = ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""
    ctype = (content_type or "").split(";")[0].strip().lower()
    if not data:
        raise UploadRejected(400, "empty_file", "빈 파일은 올릴 수 없어요")
    if len(data) > max_bytes:
        mb = max_bytes / (1024 * 1024)
        raise UploadRejected(
            413, "file_too_large", f"파일은 {mb:g}MB 이하여야 해요 (받은 크기 {len(data)}바이트)"
        )
    if ext not in ALLOWED_EXTENSIONS:
        raise UploadRejected(
            415,
            "unsupported_file_type",
            "JPG·PNG·WEBP 이미지나 PDF만 올릴 수 있어요",
        )
    expected_mime = EXT_TO_MIME[ext]
    # 브라우저가 비우거나 octet-stream으로 보내는 경우가 있어 확장자와 맞을 때만 MIME을 믿는다
    if ctype and ctype not in ("application/octet-stream",) and ctype != expected_mime:
        raise UploadRejected(
            415,
            "unsupported_file_type",
            f"파일 형식이 확장자({ext})와 맞지 않아요",
        )
    return name, expected_mime


@dataclass
class ParsedDocument:
    text: str
    fields: dict[str, Any]
    parser: str
    warnings: list[str] = field(default_factory=list)


class DocumentParser(ABC):
    name = "parser"

    @abstractmethod
    def parse(self, data: bytes, content_type: str, filename: str) -> ParsedDocument: ...


# ---------------- 규칙 기반 추출 (키 없는 stub) ----------------
_DATE = r"(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})\s*일?"


def _printable_ratio(text: str) -> float:
    if not text:
        return 0.0
    good = sum(ch.isprintable() or ch in "\n\r\t" for ch in text)
    return good / len(text)


def _decode_text(data: bytes) -> str:
    """텍스트·문서 bytes에서 사람이 읽을 수 있는 문자열을 최대한 꺼낸다 (네트워크·OCR 없음)."""
    parts: list[str] = []
    for enc in ("utf-8-sig", "utf-8"):
        try:
            text = data.decode(enc)
            if _printable_ratio(text) > 0.85:
                parts.append(text)
        except UnicodeDecodeError:
            pass
    if parts:
        return "\n".join(parts)
    # PDF 안의 literal string `( ... ) Tj / TJ`
    for raw in re.findall(rb"\(([^()\\]{2,}(?:\\.[^()\\]*)*)\)\s*(?:Tj|TJ|')", data):
        try:
            s = raw.decode("utf-8")
        except UnicodeDecodeError:
            s = raw.decode("latin-1", errors="ignore")
        if s.strip():
            parts.append(s)
    if parts:
        return "\n".join(parts)
    # 마지막으로 깨진 UTF-8에서 한글·숫자·라틴 문자열만 건진다
    loose = data.decode("utf-8", errors="ignore")
    tokens = re.findall(r"[가-힣A-Za-z0-9][가-힣A-Za-z0-9.,:/()\- ]{1,}", loose)
    return "\n".join(t.strip() for t in tokens if t.strip())


def _to_int(s: str) -> int:
    return int(re.sub(r"[^\d]", "", s))


def _date_from_match(m: re.Match) -> str:
    y, mo, d = (int(x) for x in m.groups()[:3])
    return date(y, mo, d).isoformat()


def _find_date(text: str, labels: str) -> str | None:
    m = re.search(rf"(?:{labels})\s*[:：]?\s*{_DATE}", text)
    return _date_from_match(m) if m else None


def _money(text: str, labels: str) -> int | None:
    m = re.search(rf"(?:{labels})\s*[:：]?\s*([\d,]+(?:\.\d+)?)\s*(만\s*)?원?", text)
    if not m:
        return None
    num = float(m.group(1).replace(",", ""))
    if m.group(2):
        num *= 10000
    return int(round(num))


def extract_fields(text: str) -> tuple[dict[str, Any], list[str]]:
    """사람이 읽을 글에서 이용권 초안을 만든다. 모르는 값은 넣지 않는다."""
    t = re.sub(r"[ \t]+", " ", text)
    draft: dict[str, Any] = {}
    warnings: list[str] = []
    business: dict[str, Any] = {}
    contract: dict[str, Any] = {}
    payment: dict[str, Any] = {}
    usage: dict[str, Any] = {}

    if m := re.search(r"(?:업체명|상호명|상호|센터명|사업장명|가맹점명)\s*[:：]?\s*([^\n]+)", t):
        full = m.group(1).strip(" -·,")
        # "B필라테스 강남점"처럼 끝이 지점이면 나눈다
        bm = re.match(r"^(.+?)\s+(\S{1,15}점)$", full)
        if bm:
            business["name"], business["branch"] = bm.group(1).strip(), bm.group(2).strip()
        else:
            business["name"] = full[:120]
    if m := re.search(r"(?:지점|호점)\s*[:：]?\s*([^\n]+)", t):
        business.setdefault("branch", m.group(1).strip(" -·,")[:80])
    if m := re.search(
        r"(?:사업자(?:등록)?\s*번호)\s*[:：]?\s*(\d{3})[-\s]?(\d{2})[-\s]?(\d{5})", t
    ):
        business["biz_reg_no"] = "-".join(m.groups())

    if m := re.search(r"(?:상품명|이용권명|수강권명|회원권명|강좌명|상품)\s*[:：]?\s*([^\n]+)", t):
        contract["product_name"] = m.group(1).strip(" -·,")[:120]
    elif m := re.search(r"([가-힣A-Za-z0-9()\s]{1,20}\d+\s*회\s*[가-힣A-Za-z]*권?)", t):
        contract["product_name"] = m.group(1).strip()

    if m := re.search(r"(?:총\s*)?(?:횟수|회차|수업\s*횟수)\s*[:：]?\s*(\d+)\s*(?:회|번)?", t):
        contract["total_sessions"] = int(m.group(1))
    elif m := re.search(r"(\d+)\s*회\s*(?:이용권|수강권|회원권|권)", t):
        contract["total_sessions"] = int(m.group(1))

    price = _money(t, r"(?:총\s*)?(?:결제\s*금액|계약\s*금액|결제금액|계약금액|가격|총액)")
    if price is not None:
        contract["price"] = price
    contract["signed_on"] = _find_date(
        t, r"계약\s*일(?:자)?|가입\s*일(?:자)?|체결\s*일(?:자)?|시작\s*일"
    )
    # "유효기간: 2026.01.01 ~ 2026.12.31"이면 앞 날짜가 아니라 끝 날짜가 만료일
    if rng := re.search(
        rf"(?:유효\s*기간|이용\s*기간|사용\s*기간)\s*[:：]?\s*{_DATE}\s*(?:~|-|〜|∼|부터)\s*{_DATE}",
        t,
    ):
        try:
            contract["expires_on"] = date(*(int(x) for x in rng.groups()[3:6])).isoformat()
        except ValueError:
            warnings.append("유효기간의 끝 날짜를 읽지 못했어요 — 확인해 주세요")
    else:
        contract["expires_on"] = _find_date(t, r"만료\s*일(?:자)?|유효\s*기간|종료\s*일")
    contract = {k: v for k, v in contract.items() if v is not None}

    # 결제 방식
    if re.search(r"카드\s*할부|할부\s*결제|할부", t):
        payment["method"] = "card_installment"
    elif re.search(r"일시불|카드\s*일시불", t):
        payment["method"] = "card_lump_sum"
    elif re.search(r"계좌\s*이체|무통장|이체\s*납부|펌뱅킹", t):
        payment["method"] = "bank_transfer"
    elif re.search(r"현금\s*납부|현금\s*결제|현금", t):
        payment["method"] = "cash"
    amount = _money(
        t, r"(?:결제\s*금액|실\s*결제\s*금액|납부\s*금액|결제\s*금액|결제액|승인\s*금액)"
    )
    if amount is not None:
        payment["amount"] = amount
    payment["paid_on"] = _find_date(t, r"결제\s*일(?:자)?|납부\s*일(?:자)?|승인\s*일(?:자)?")

    months = None
    if m := re.search(r"(?:할부\s*(?:개월|기간)?\s*[:：]?\s*(\d+)\s*개월|(\d+)\s*개월\s*할부)", t):
        months = int(m.group(1) or m.group(2))
    elif m := re.search(r"(?:할부\s*기간)\s*[:：]?\s*(\d+)", t):
        months = int(m.group(1))
    paid_count = None
    if m := re.search(r"(?:납부\s*횟수|납부\s*회차|결제\s*회차)\s*[:：]?\s*(\d+)", t):
        paid_count = int(m.group(1))
    elif m := re.search(r"(?:지금까지\s*)?(\d+)\s*회\s*납부", t):
        paid_count = int(m.group(1))
    next_billing = _find_date(t, r"다음\s*청구\s*일(?:자)?|다음\s*결제\s*일(?:자)?")
    if payment.get("method") == "card_installment":
        if months and months >= 2:
            inst: dict[str, Any] = {
                "months": months,
                "paid_count": paid_count if paid_count is not None else 0,
            }
            if next_billing:
                inst["next_billing_on"] = next_billing
            payment["installment"] = inst
            if paid_count is None:
                warnings.append("납부 횟수를 못 읽어 0회로 두었어요 — 확인해 주세요")
        else:
            warnings.append("카드 할부 개월 수를 못 읽었어요 — 결제 정보를 확인해 주세요")
    elif next_billing:
        warnings.append("할부가 아닌데 다음 청구일이 적혀 있어요")

    if m := re.search(r"(?:사용\s*횟수|이용\s*횟수|사용\s*회차|이용\s*회차)\s*[:：]?\s*(\d+)", t):
        usage["used_sessions"] = int(m.group(1))
    used_on = _find_date(t, r"마지막\s*(?:이용|사용)\s*일(?:자)?|최근\s*(?:이용|사용)\s*일(?:자)?")
    if used_on:
        usage["last_used_on"] = used_on

    # 문서에 한 번만 적힌 금액·날짜는 결제에도 같은 값으로 채운다 (확인 필요 표시)
    if payment.get("amount") is None and contract.get("price") is not None:
        payment["amount"] = contract["price"]
    if payment.get("paid_on") is None and contract.get("signed_on") is not None:
        payment["paid_on"] = contract["signed_on"]
    payment = {k: v for k, v in payment.items() if v is not None}
    usage = {k: v for k, v in usage.items() if v is not None}
    if business:
        draft["business"] = business
    if contract:
        draft["contract"] = contract
    if payment:
        draft["payment"] = payment
    if usage:
        draft["usage"] = usage
    # 사용 기한 규정("결제일로부터 1년 이내" 등)과 계약 조항 원문
    warnings.extend(validity.apply_to_draft(draft, t))
    return draft, warnings


def missing_fields(draft: dict) -> list[str]:
    checks = {
        "business.name": draft.get("business", {}).get("name"),
        "contract.product_name": draft.get("contract", {}).get("product_name"),
        "contract.total_sessions": draft.get("contract", {}).get("total_sessions"),
        "contract.price": draft.get("contract", {}).get("price"),
        "contract.signed_on": draft.get("contract", {}).get("signed_on"),
        "payment.method": draft.get("payment", {}).get("method"),
        "payment.amount": draft.get("payment", {}).get("amount"),
        "payment.paid_on": draft.get("payment", {}).get("paid_on"),
    }
    return [key for key, value in checks.items() if value is None]


class RuleBasedParser(DocumentParser):
    name = "rule"

    def parse(self, data: bytes, content_type: str, filename: str) -> ParsedDocument:
        text = _decode_text(data)
        fields, warnings = extract_fields(text)
        if not text.strip():
            warnings.append(
                "문서에서 글자를 읽지 못했어요. 직접 입력하거나 더 선명한 사진을 올려 주세요"
            )
        return ParsedDocument(text=text, fields=fields, parser=self.name, warnings=warnings)


# ---------------- OpenAI Vision (키가 있을 때) ----------------
_VISION_PROMPT = """이용권(선결제 수강권·회원권) 문서에서 아래 정보를 JSON으로만 뽑아.
모르는 값은 null로 둬. 숫자는 원/횟수 정수, 날짜는 YYYY-MM-DD.
키: business{name,branch,biz_reg_no}, contract{product_name,total_sessions,price,signed_on,
expires_on}, payment{method(카드할부=card_installment, 카드일시불=card_lump_sum,
계좌이체=bank_transfer, 현금=cash), amount, paid_on, card_label,
installment{months,paid_count,next_billing_on}}, usage{used_sessions,last_used_on},
validity_rule(사용 기한 규정 문장 원문 그대로, 예: "결제일로부터 1년 이내 사용"),
rules(문서에 적힌 규정 문장 원문 배열: 사용 기한·연장·양도·환불·위약금. 요약하지 말고 그대로).
마크다운·설명 없이 JSON 객체 하나만 답해."""


class OpenAIVisionParser(DocumentParser):
    """이미지 문서를 OpenAI Vision으로 읽는다. 실패하면 규칙 stub으로 내려간다."""

    name = "openai_vision"
    endpoint = "https://api.openai.com/v1/chat/completions"

    def __init__(
        self, api_key: str, model: str = "gpt-4o-mini", timeout_s: float = 30.0, opener: Any = None
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout_s = timeout_s
        self._open = opener or urllib.request.urlopen

    def _call(self, messages: list[dict]) -> dict:
        body = json.dumps(
            {
                "model": self.model,
                "messages": messages,
                "temperature": 0,
                "response_format": {"type": "json_object"},
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            self.endpoint,
            data=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with self._open(req, timeout=self.timeout_s) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        return json.loads(content)

    def parse(self, data: bytes, content_type: str, filename: str) -> ParsedDocument:
        if content_type not in IMAGE_MIMES:
            # PDF는 텍스트 추출로 먼저 시도하고, 글자가 없으면 규칙 stub 결과를 그대로 돌려준다
            base = RuleBasedParser().parse(data, content_type, filename)
            if not base.text.strip():
                base.warnings.append("PDF에서 글자를 읽지 못했어요 — 직접 입력해 주세요")
            return ParsedDocument(
                text=base.text, fields=base.fields, parser="rule_pdf", warnings=base.warnings
            )
        b64 = base64.b64encode(data).decode("ascii")
        messages = [
            {"role": "system", "content": _VISION_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "이용권 문서를 읽어 JSON으로만 답해."},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{content_type};base64,{b64}"},
                    },
                ],
            },
        ]
        try:
            fields = self._call(messages)
            if not isinstance(fields, dict):
                raise ValueError("not object")
            # 빈 값 제거
            fields = {k: v for k, v in fields.items() if v not in (None, {}, "")}
            # 규정 문장은 서버 규칙으로 다시 계산한다 (모델이 낸 날짜 계산은 믿지 않음)
            rule = fields.pop("validity_rule", None)
            rules = fields.pop("rules", None)
            lines = [
                x
                for x in [rule, *(rules if isinstance(rules, list) else [])]
                if isinstance(x, str) and x.strip()
            ]
            notes = validity.apply_to_draft(fields, "\n".join(lines)) if lines else []
            return ParsedDocument(
                text="\n".join(lines), fields=fields, parser=self.name, warnings=notes
            )
        except (
            urllib.error.URLError,
            TimeoutError,
            KeyError,
            ValueError,
            json.JSONDecodeError,
        ) as e:
            fallback = RuleBasedParser().parse(data, content_type, filename)
            return ParsedDocument(
                text=fallback.text,
                fields=fallback.fields,
                parser="rule_fallback",
                warnings=[
                    *fallback.warnings,
                    f"Vision 호출 실패({type(e).__name__}) — 규칙 추출로 대체",
                ],
            )


def make_parser(settings: Any) -> DocumentParser:
    key = getattr(settings, "openai_api_key", "") or ""
    if key:
        return OpenAIVisionParser(key, getattr(settings, "openai_vision_model", "gpt-4o-mini"))
    return RuleBasedParser()
