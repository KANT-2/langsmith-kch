"""예제 공지 재생 (공개 체험용).

운영에서는 손님이 붙여 넣은 공지를 모두 미확인(community)으로 본다(api/notices.py). 그대로 두면
처음 온 사람은 요청서·승인·거절까지 갈 수 없다. 그래서 **서버가 가진 가상 공지**만 골라 같은 처리
경로로 재생한다. 손님은 예제 ID만 보내고 본문·출처·이용권은 바꿀 수 없으므로 출처 규칙은 그대로다.

- <FIXTURES_DIR>/notices.json이 있으면 그 예제를, 없으면 아래 기본 예제(A필라테스 연남점)를 쓴다
- 모두 가상 데이터. 저장할 때 channel="replay"로 남겨 실제 수신과 구분한다
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from pydantic import BaseModel, ValidationError

from app.schemas import NoticeChannel, ReasonCode, SourceTrust

log = logging.getLogger(__name__)

TITLES = {
    "closure": "폐업 공지 받기",
    "duplicate": "같은 공지 다시 받기",
    "correction": "정정 공지 받기",
    "rumor": "소문만 들었을 때",
    "suspension": "휴업 공지 받기",
    "irrelevant": "나와 상관없는 소식",
}
_CLOSURE = (
    "안녕하세요 A필라테스 연남점입니다. 센터 운영상의 사정으로 12월 31일부로 운영을 종료합니다. "
    "남은 이용권과 환불은 센터로 문의해 주세요."
)
_CORRECTION = (
    "A필라테스 연남점 정정 안내입니다. B필라테스가 회원권을 승계합니다. "
    "남은 횟수는 그대로 이용할 수 있습니다."
)
_RUMOR = "친구가 그러는데 A필라테스 연남점 폐업한대. 공지는 아직 못 봤어."
_OTHER = "안녕하세요 A필라테스 연남점입니다. 로비에 새 정수기를 설치했습니다. 편하게 이용해 주세요."
NOTICE_PREFIX = "notice-replay"  # 화면이 '예제 재생'을 표시할 때도 이 접두사를 본다


class ExampleNotice(BaseModel):
    example_id: str
    pass_id: str
    title: str
    body: str
    source_trust: SourceTrust = SourceTrust.OFFICIAL
    after: str | None = None  # 이 예제를 먼저 재생해야 한다 (같은 공지·정정 공지)
    corrects: bool = False


def _row(kind: str, key: str, pass_id: str, body: str, after: str | None, corrects: bool):
    return ExampleNotice(
        example_id=key,
        pass_id=pass_id,
        title=TITLES.get(kind, "예제 공지 받기"),
        body=body,
        source_trust=SourceTrust.COMMUNITY if kind == "rumor" else SourceTrust.OFFICIAL,
        after=after,
        corrects=corrects,
    )


def _defaults() -> list[ExampleNotice]:
    out = []
    for pid in ("pass-a", "pass-b", "pass-c", "pass-d"):
        first = f"{pid}-closure"
        out += [
            _row("closure", first, pid, _CLOSURE, None, False),
            _row("duplicate", f"{pid}-duplicate", pid, _CLOSURE, first, False),
            _row("correction", f"{pid}-correction", pid, _CORRECTION, first, True),
            _row("rumor", f"{pid}-rumor", pid, _RUMOR, None, False),
            _row("irrelevant", f"{pid}-irrelevant", pid, _OTHER, None, False),
        ]
    return out


def load_examples(folder: Path) -> list[ExampleNotice]:
    path = Path(folder) / "notices.json"
    if not path.is_file():
        return _defaults()
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))["notices"]
        bodies = {r["id"]: r.get("body") for r in rows}
        return [
            _row(
                r["id"],
                r["id"],
                r["pass_id"],
                r.get("body") or bodies[r["same_as"]],
                r.get("corrects") or r.get("same_as"),
                "corrects" in r,
            )
            for r in rows
        ]
    except (OSError, ValueError, KeyError, TypeError, ValidationError):
        # 예제가 깨져도 서비스는 떠야 한다. 지어내지 않고 예제만 숨긴다
        log.exception("예제 공지를 읽지 못했어요: %s", path)
        return []


def last_replayed(store, examples: list[ExampleNotice], example_id: str | None):
    """이 세션에서 example_id를 마지막으로 재생해 판단까지 끝난 공지. 없으면 None.

    같은 공지를 다시 받아 중복으로 끝난 사건은 건너뛴다. 정정은 원래 사건에 이어져야 한다.
    """
    ex = next((e for e in examples if e.example_id == example_id), None)
    if ex is None:
        return None
    for case in store.list_cases(ex.pass_id):
        if ReasonCode.DUPLICATE_NOTICE in case.reasons:
            continue
        n = store.get_notice(case.notice_id)
        if n is not None and n.channel is NoticeChannel.REPLAY and n.body == ex.body:
            return n
    return None
