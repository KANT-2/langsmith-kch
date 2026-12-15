"""메모리 저장소. 지금은 서버가 다시 켜지면 사라진다 (나중에 같은 메서드로 Postgres 구현).

모든 쓰기는 lock 안에서 한다 (승인 버튼 연속 클릭 S06).
"""

import json
import logging
import threading
import uuid
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from app.schemas import (
    Case,
    Draft,
    Notice,
    OutboxItem,
    Pass,
    ProgressEvent,
    ProgressStep,
    Record,
    RecordKind,
)

KST = ZoneInfo("Asia/Seoul")
log = logging.getLogger(__name__)

RunStatus = Literal["running", "done", "error"]


def now() -> datetime:
    return datetime.now(KST)


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


class InMemoryStore:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.passes: dict[str, Pass] = {}
        self.notices: dict[str, Notice] = {}
        self.cases: dict[str, Case] = {}
        self.drafts: dict[str, Draft] = {}
        self.records: list[Record] = []
        self.outbox: dict[str, OutboxItem] = {}  # draft_id → 1건
        self.events: dict[str, list[ProgressEvent]] = defaultdict(list)
        self.runs: dict[str, tuple[RunStatus, str]] = {}  # case_id → (상태, 오류 이유)
        self.latest_notice: dict[str, str] = {}  # business_id → 최근 공지 notice_id
        self.seen_hashes: dict[tuple[str, str], str] = {}  # (pass_id, notice_hash) → case_id

    # --- 읽기 도우미 ---
    def latest_case_for_pass(self, pass_id: str, exclude: str | None = None) -> Case | None:
        cases = [c for c in self.cases.values() if c.pass_id == pass_id and c.case_id != exclude]
        return max(cases, key=lambda c: c.created_at, default=None)

    def successor_case(self, case_id: str) -> Case | None:
        return next((c for c in self.cases.values() if c.supersedes_case_id == case_id), None)

    def successor_draft(self, draft_id: str) -> Draft | None:
        return next((d for d in self.drafts.values() if d.supersedes_draft_id == draft_id), None)

    # --- 쓰기 도우미 ---
    def record(self, kind: RecordKind, message: str, case_id: str | None = None) -> None:
        self.records.append(
            Record(record_id=new_id("rec"), case_id=case_id, kind=kind, at=now(), message=message)
        )

    def emit(self, case_id: str, step: ProgressStep, detail: str = "") -> None:
        self.events[case_id].append(
            ProgressEvent(step=step, case_id=case_id, at=now(), detail=detail)
        )

    # --- 시드 ---
    def load_passes(self, folder: Path) -> int:
        """folder의 *.json 중 Pass 모양인 것만 읽는다 (공지 예제 등은 건너뜀)."""
        count = 0
        for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
            try:
                p = Pass.model_validate(json.loads(path.read_text(encoding="utf-8")))
            except (ValidationError, json.JSONDecodeError):
                continue
            self.passes[p.pass_id] = p
            count += 1
        if count == 0:
            log.warning("이용권 데이터가 없습니다: %s", folder)
        return count
