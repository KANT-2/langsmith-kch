"""사업자 상태 조회기.

- FakeStatusProvider: 가짜 명부. 열쇠 없이 돌고, 테스트와 시연은 이것만 쓴다.
  번호는 모두 000으로 시작하는 가상 값이라 실제 사업자와 겹치지 않는다.
- NtsStatusProvider: 국세청 사업자등록 상태조회 (공공데이터포털, 무료, 일 100만 건).
  NTS_SERVICE_KEY가 있을 때만 쓴다. 응답 모양은 공개 문서 기준이며 실제 열쇠로는 아직 확인 전.

조회기는 판단을 하지 않는다. 실패도 예외로 던지지 않고 ok=False로 돌려준다
(판단 쪽에서 HOLD로 보낸다).
"""

import json
import re
import urllib.parse
import urllib.request
from datetime import date, datetime
from enum import StrEnum
from typing import Protocol

from app.config import get_settings
from app.schemas.common import Schema


class BizStatus(StrEnum):
    ACTIVE = "active"  # 계속사업자 (정상 영업)
    SUSPENDED = "suspended"  # 휴업자
    CLOSED = "closed"  # 폐업자
    UNREGISTERED = "unregistered"  # 국세청에 없는 번호


class StatusLookup(Schema):
    biz_reg_no: str  # 숫자 10자리로 정리한 값
    ok: bool  # 조회 자체가 성공했나
    status: BizStatus | None = None  # ok=False면 None
    closed_on: date | None = None  # 폐업일 (폐업일 때만)
    source: str  # "fake" 또는 "nts"
    error: str | None = None  # ok=False일 때 이유 (화면·기록용, 열쇠 값은 넣지 않음)


def normalize(biz_reg_no: str) -> str:
    """'000-00-00001' → '0000000001'. 숫자 10자리가 아니면 ValueError."""
    digits = re.sub(r"\D", "", biz_reg_no or "")
    if len(digits) != 10:
        raise ValueError("사업자번호는 숫자 10자리")
    return digits


class StatusProvider(Protocol):
    source: str

    def lookup(self, biz_reg_no: str) -> StatusLookup: ...


# 가상 명부. 키는 숫자 10자리, 값은 (상태, 폐업일)
FAKE_REGISTRY: dict[str, tuple[BizStatus, date | None]] = {
    "0000000001": (BizStatus.ACTIVE, None),  # A필라테스 연남점 (정상 영업)
    "0000000002": (BizStatus.CLOSED, date(2026, 12, 10)),  # B필라테스 합정점 (공지 없이 폐업)
    "0000000003": (BizStatus.SUSPENDED, None),  # C필라테스 망원점 (휴업)
}
# 이 번호는 조회 서버가 응답하지 않는 상황을 흉내 낸다
FAKE_FAILING = {"0000000009"}


class FakeStatusProvider:
    source = "fake"

    def __init__(self, registry: dict[str, tuple[BizStatus, date | None]] | None = None):
        self.registry = FAKE_REGISTRY if registry is None else registry

    def lookup(self, biz_reg_no: str) -> StatusLookup:
        try:
            no = normalize(biz_reg_no)
        except ValueError as e:
            return StatusLookup(biz_reg_no=biz_reg_no, ok=False, source=self.source, error=str(e))
        if no in FAKE_FAILING:
            return StatusLookup(
                biz_reg_no=no, ok=False, source=self.source, error="조회 서버 응답 없음(가상)"
            )
        status, closed_on = self.registry.get(no, (BizStatus.UNREGISTERED, None))
        return StatusLookup(
            biz_reg_no=no, ok=True, status=status, closed_on=closed_on, source=self.source
        )


NTS_URL = "https://api.odcloud.kr/api/nts-businessman/v1/status"
NTS_CODES = {"01": BizStatus.ACTIVE, "02": BizStatus.SUSPENDED, "03": BizStatus.CLOSED}


class NtsStatusProvider:
    """국세청 상태조회. POST {NTS_URL}?serviceKey=... body {"b_no": ["0000000000"]}."""

    source = "nts"

    def __init__(self, service_key: str, timeout_s: float = 5.0, url: str = NTS_URL):
        self.service_key = service_key
        self.timeout_s = timeout_s
        self.url = url

    def _post(self, no: str) -> dict:
        query = urllib.parse.urlencode({"serviceKey": self.service_key, "returnType": "JSON"})
        req = urllib.request.Request(
            f"{self.url}?{query}",
            data=json.dumps({"b_no": [no]}).encode(),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:  # noqa: S310
            return json.loads(resp.read().decode("utf-8"))

    def lookup(self, biz_reg_no: str) -> StatusLookup:
        try:
            no = normalize(biz_reg_no)
        except ValueError as e:
            return StatusLookup(biz_reg_no=biz_reg_no, ok=False, source=self.source, error=str(e))
        try:
            body = self._post(no)
            return parse_nts(no, body)
        except Exception as e:  # 네트워크·응답 모양 오류 모두 보류로
            # 오류 문구에 주소(열쇠 포함)가 섞일 수 있어 종류만 남긴다
            return StatusLookup(
                biz_reg_no=no, ok=False, source=self.source, error=f"조회 실패: {type(e).__name__}"
            )


def parse_nts(no: str, body: dict) -> StatusLookup:
    """국세청 응답 → StatusLookup. 모양이 다르면 ValueError."""
    if body.get("status_code") != "OK":
        raise ValueError("status_code가 OK가 아님")
    rows = [r for r in body.get("data") or [] if r.get("b_no") == no]
    if not rows:
        raise ValueError("응답에 요청한 번호가 없음")
    row = rows[0]
    code = (row.get("b_stt_cd") or "").strip()
    if not code:  # 등록되지 않은 번호는 상태 코드가 비어 온다
        return StatusLookup(biz_reg_no=no, ok=True, status=BizStatus.UNREGISTERED, source="nts")
    if code not in NTS_CODES:
        raise ValueError(f"모르는 상태 코드 {code}")
    end_dt = (row.get("end_dt") or "").strip()
    closed_on = datetime.strptime(end_dt, "%Y%m%d").date() if end_dt else None
    return StatusLookup(
        biz_reg_no=no, ok=True, status=NTS_CODES[code], closed_on=closed_on, source="nts"
    )


def get_provider() -> StatusProvider:
    """열쇠가 있으면 국세청, 없으면 가짜 명부."""
    key = get_settings().nts_service_key
    return NtsStatusProvider(key) if key else FakeStatusProvider()
