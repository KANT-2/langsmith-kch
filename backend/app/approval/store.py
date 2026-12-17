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


class SessionClosed(Exception):
    """세션이 지워져 저장소가 닫힘. 진행 중인 작업은 조용히 멈춘다."""


class InMemoryStore:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.closed = False  # 세션 삭제·만료 시 True (app/session.py)
        self.passes: dict[str, Pass] = {}
        self.notices: dict[str, Notice] = {}
        self.cases: dict[str, Case] = {}
        self.drafts: dict[str, Draft] = {}
        self.records: list[Record] = []
        self.outbox: dict[str, OutboxItem] = {}  # draft_id → 1건
        self.events: dict[str, list[ProgressEvent]] = defaultdict(list)
        self.runs: dict[str, tuple[RunStatus, str]] = {}  # case_id → (상태, 오류 이유)
        self.notice_seq: dict[str, int] = {}  # notice_id → 접수 순서
        self.relevant_notice: dict[str, str] = {}  # pass_id → 기준 공지 (종료·승계·정정)
        self.run_pass: dict[str, str] = {}  # case_id → pass_id (처리 중 확인용)
        self.seen_hashes: dict[tuple[str, str], str] = {}  # (pass_id, notice_hash) → case_id

    # --- 읽기 도우미 ---
    def latest_case_for_pass(self, pass_id: str, exclude: str | None = None) -> Case | None:
        cases = [c for c in self.cases.values() if c.pass_id == pass_id and c.case_id != exclude]
        return max(cases, key=lambda c: c.created_at, default=None)

    def successor_case(self, case_id: str) -> Case | None:
        return next((c for c in self.cases.values() if c.supersedes_case_id == case_id), None)

    def successor_draft(self, draft_id: str) -> Draft | None:
        return next((d for d in self.drafts.values() if d.supersedes_draft_id == draft_id), None)

    def is_latest_relevant(self, pass_id: str, notice_id: str) -> bool:
        """이 공지가 지금 기준 공지보다 나중에 접수됐거나 같은가."""
        cur = self.relevant_notice.get(pass_id)
        return cur is None or self.notice_seq[notice_id] >= self.notice_seq[cur]

    def case_for_notice(self, pass_id: str, notice_id: str) -> Case | None:
        return next(
            (c for c in self.cases.values() if c.pass_id == pass_id and c.notice_id == notice_id),
            None,
        )

    def running_for_pass(self, pass_id: str) -> bool:
        return any(
            st == "running" and self.run_pass.get(cid) == pass_id
            for cid, (st, _) in self.runs.items()
        )

    # --- 쓰기 도우미 ---
    def accept_notice(self, notice: Notice, pass_id: str) -> str:
        """공지를 접수 순서와 함께 저장하고 처리 중 사건 ID를 만든다."""
        self.notices[notice.notice_id] = notice
        self.notice_seq[notice.notice_id] = len(self.notice_seq)
        case_id = new_id("case")
        self.runs[case_id] = ("running", "")
        self.run_pass[case_id] = pass_id
        return case_id

    def record(self, kind: RecordKind, message: str, case_id: str | None = None) -> None:
        self.records.append(
            Record(record_id=new_id("rec"), case_id=case_id, kind=kind, at=now(), message=message)
        )

    def close(self) -> None:
        with self.lock:
            self.closed = True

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
