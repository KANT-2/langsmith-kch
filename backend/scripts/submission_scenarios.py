"""제출 후보 커밋에서 심사 장면을 실제 API로 돌리고 기록을 남긴다.

실행 (backend/에서):
    PYTHONUTF8=1 uv run python -m scripts.submission_scenarios --out ../docs/submission/runs

- 공지 → 사건 → 요청서 → 승인·거절 → 처리 기록을 FastAPI TestClient로 끝까지 부른다
- 배포 설정 그대로: 근거가 있어야 승인 (allow_incomplete=False), 근거는 data/sources 원문
- 키가 없으면 규칙 모드다. 규칙 모드 결과를 실모델·Deep Agents 성공으로 적지 않는다
- 발송은 모의 발송함(outbox)에만 쌓인다. 실제 문자·메일·전화는 없다
- 실제 사용자 데이터·키는 기록하지 않는다 (가상 사용자 A·B·D만)
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from app.api.deps import get_store
from app.approval.store import InMemoryStore
from app.config import get_settings
from app.graph.evidence import EvidenceFinder
from app.main import app
from app.schemas import Pass

FIX = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
CLOSURE = "안녕하세요 A필라테스 연남점입니다. 사정으로 12월 15일부로 운영을 종료합니다."
CORRECTION = "정정 안내: A필라테스 연남점은 운영 종료가 아니라 B스튜디오가 승계해 계속 운영합니다."
RUMOR = "연남점 곧 문 닫는다는 얘기가 있던데 맞나요?"


def _user(pass_id: str, **changes) -> Pass:
    data = json.loads((FIX / "pass_user_a.json").read_text(encoding="utf-8"))
    data["pass_id"] = pass_id
    for path, value in changes.items():
        *head, last = path.split("__")
        node = data
        for k in head:
            node = node[k]
        node[last] = value
    return Pass.model_validate(data)


def _fresh_store() -> InMemoryStore:
    store = InMemoryStore()
    for p in (
        _user("pass-a"),  # 사용자 A: 40회 240만 원, 8회 이용, 카드 할부 진행 중
        _user(
            "pass-b", payment__installment={"months": 2, "paid_count": 2, "next_billing_on": None}
        ),  # 사용자 B: 할부 완납
        _user("pass-d", usage__used_sessions=40),  # 사용자 D: 40회 모두 이용
    ):
        store.passes[p.pass_id] = p
    return store


@dataclass
class Result:
    id: str
    title: str
    input: dict
    expected: str
    actual: str
    status: str  # pass | fail | blocked | not_run
    trace: dict = field(default_factory=dict)


class Run:
    """장면마다 새 저장소. 배포 설정(근거 필수, 키 없음 = 규칙 모드)으로 돌린다."""

    def __init__(self, evidence: EvidenceFinder):
        self.evidence = evidence

    def __enter__(self) -> TestClient:
        self.store = _fresh_store()
        app.dependency_overrides[get_store] = lambda: self.store
        app.state.store, app.state.step_delay = self.store, 0
        app.state.allow_incomplete = False
        app.state.evidence = self.evidence
        self.client = TestClient(app)
        self.client.__enter__()
        return self.client

    def __exit__(self, *exc):
        self.client.__exit__(*exc)
        app.dependency_overrides.pop(get_store, None)


def _notice(c: TestClient, body: str, pass_id: str = "pass-a", **kw) -> dict:
    payload = {"pass_id": pass_id, "body": body, "source_trust": "official", **kw}
    r = c.post("/api/notices", json=payload)
    assert r.status_code == 202, r.text
    acc = r.json()
    case = c.get(acc["case_url"]).json()
    return {**acc, "case": case}


def _drafts(c: TestClient, case_id: str) -> dict[str, dict]:
    return {d["route"]: d for d in c.get(f"/api/cases/{case_id}/drafts").json()}


def _trace(c: TestClient, case: dict) -> dict:
    cid = case["case_id"]
    store: InMemoryStore = app.state.store
    return {
        "case_id": cid,
        "decision": case.get("decision"),
        "reasons": case.get("reasons"),
        "graph_steps": [e.step.value for e in store.events_for(cid)]
        if hasattr(store, "events_for")
        else [e.step.value for e in store.events.get(cid, [])],
        "records": [r["kind"] for r in c.get(f"/api/records?case_id={cid}").json()],
        "citations": {
            route: [x["source_id"] + " " + (x.get("article") or "") for x in d["citations"]]
            for route, d in _drafts(c, cid).items()
        },
    }


# ── 장면 ─────────────────────────────────────────────────────────────────


def s1_action(run: Run) -> Result:
    with run as c:
        acc = _notice(c, CLOSURE)
        case = acc["case"]
        ds = _drafts(c, case["case_id"])
        ok = (
            case["decision"] == "ACTION"
            and set(ds) == {"card_company", "business"}
            and all(d["citations"] and not d["missing_info"] for d in ds.values())
        )
        return Result(
            "S1",
            "정상 ACTION (사용자 A 폐업 공지)",
            {"pass_id": "pass-a", "body": CLOSURE},
            "ACTION, 카드사·센터 요청서 2건, 둘 다 원문 확인된 인용 있음",
            f"{case['decision']} {case['reasons']}, 요청서 {sorted(ds)}",
            "pass" if ok else "fail",
            _trace(c, case),
        )


def s2_duplicate(run: Run) -> Result:
    with run as c:
        first = _notice(c, CLOSURE)["case"]
        second = _notice(c, CLOSURE)["case"]
        ds = _drafts(c, first["case_id"])
        pending = [d for d in ds.values() if d["status"] == "pending_approval"]
        approve = c.post(f"/api/drafts/{ds['business']['draft_id']}/approve")
        ok = (
            second["decision"] == "SILENT"
            and not second["draft_ids"]
            and len(pending) == 2
            and approve.status_code == 200
        )
        return Result(
            "S2",
            "같은 공지 중복 → SILENT",
            {"pass_id": "pass-a", "body": CLOSURE, "times": 2},
            "두 번째는 SILENT·요청서 0건, 첫 사건의 대기 요청서 2건 유지·승인 가능",
            f"두 번째 {second['decision']} {second['reasons']} "
            f"요청서 {len(second['draft_ids'])}건, "
            f"첫 사건 대기 요청서 {len(pending)}건, 첫 요청서 승인 {approve.status_code}",
            "pass" if ok else "fail",
            {"first": _trace(c, first), "second": _trace(c, second)},
        )


def s3_missing_evidence(run: Run, empty_dir: Path) -> Result:
    empty = Run(EvidenceFinder(empty_dir, embedder=None))
    with empty as c:
        case = _notice(c, CLOSURE)["case"]
        ok = (
            case["decision"] == "HOLD"
            and case["reasons"] == ["citation_not_verified"]
            and not case["draft_ids"]
        )
        no_ev = _trace(c, case)
    with run as c:
        rumor = _notice(c, RUMOR)["case"]
        ok2 = rumor["decision"] == "HOLD"
        rumor_t = _trace(c, rumor)
    return Result(
        "S3",
        "근거 부족 → HOLD (코퍼스 없음 / 소문만)",
        {"a": {"body": CLOSURE, "corpus": "빈 폴더"}, "b": {"body": RUMOR}},
        "a: HOLD citation_not_verified, 요청서 0건 · b: HOLD",
        f"a: {case['decision']} {case['reasons']} 요청서 {len(case['draft_ids'])}건 · "
        f"b: {rumor['decision']} {rumor['reasons']}",
        "pass" if ok and ok2 else "fail",
        {"no_evidence": no_ev, "rumor": rumor_t},
    )


def s4_user_state(run: Run) -> Result:
    out = {}
    with run as c:
        for pid in ("pass-a", "pass-b", "pass-d"):
            case = _notice(c, CLOSURE, pass_id=pid)["case"]
            out[pid] = (case["decision"], sorted(_drafts(c, case["case_id"])))
    ok = (
        out["pass-a"] == ("ACTION", ["business", "card_company"])
        and out["pass-b"][0] == "ACTION"
        and "card_company" not in out["pass-b"][1]
        and out["pass-d"][0] == "SILENT"
    )
    return Result(
        "S4",
        "같은 공지, 다른 사용자 상태 → 다른 결과",
        {"body": CLOSURE, "users": ["A 할부 중", "B 할부 완납", "D 40회 모두 이용"]},
        "A: ACTION 카드사+센터 · B: ACTION 센터만(카드 경로 제외) · D: SILENT",
        "; ".join(f"{k}: {v[0]} {v[1]}" for k, v in out.items()),
        "pass" if ok else "fail",
        {"by_user": {k: {"decision": v[0], "routes": v[1]} for k, v in out.items()}},
    )


def s5_correction(run: Run) -> Result:
    with run as c:
        first = _notice(c, CLOSURE)
        old = _drafts(c, first["case_id"])["business"]
        fix = _notice(c, CORRECTION, corrects_notice_id=first["notice_id"])["case"]
        r = c.post(f"/api/drafts/{old['draft_id']}/approve")
        outbox = c.get("/api/outbox").json()
        ok = r.status_code == 409 and outbox == []
        return Result(
            "S5",
            "정정 후 기존 초안 승인 차단",
            {"first": CLOSURE, "correction": CORRECTION, "corrects_notice_id": "첫 공지"},
            "정정 뒤 옛 요청서 승인 → 409, 모의 발송 0건",
            f"정정 사건 {fix['decision']} {fix['reasons']}; 옛 요청서 승인 {r.status_code} "
            f"{r.json().get('error')}; 모의 발송 {len(outbox)}건",
            "pass" if ok else "fail",
            {"first": _trace(c, first["case"]), "correction": _trace(c, fix)},
        )


def s6_approve_reject(run: Run) -> Result:
    with run as c:
        case = _notice(c, CLOSURE)["case"]
        ds = _drafts(c, case["case_id"])
        a1 = c.post(f"/api/drafts/{ds['business']['draft_id']}/approve")
        a2 = c.post(f"/api/drafts/{ds['business']['draft_id']}/approve")
        rj = c.post(f"/api/drafts/{ds['card_company']['draft_id']}/reject")
        after = c.post(f"/api/drafts/{ds['card_company']['draft_id']}/approve")
        outbox = c.get("/api/outbox").json()
        sent = [o["draft_id"] for o in outbox]
        kinds = [x["kind"] for x in c.get(f"/api/records?case_id={case['case_id']}").json()]
        ok = (
            a1.status_code == 200
            and a2.status_code == 200
            and sent == [ds["business"]["draft_id"]]
            and rj.status_code == 200
            and after.status_code == 409
            and kinds.count("mock_sent") == 1
        )
        return Result(
            "S6",
            "승인 중복 → 모의 발송 1건 / 거절 → 0건",
            {"approve": "센터 요청서 2번", "reject": "카드사 요청서 1번 후 승인 시도"},
            "승인 2번에도 모의 발송 1건, 거절한 요청서는 발송 0건·이후 승인 409",
            f"승인 {a1.status_code}/{a2.status_code}, 모의 발송 {len(sent)}건, "
            f"거절 {rj.status_code}, "
            f"거절 후 승인 {after.status_code}; 기록 mock_sent {kinds.count('mock_sent')}건",
            "pass" if ok else "fail",
            {**_trace(c, case), "outbox": len(sent)},
        )


def s7_refund_receipt_cancel(run: Run) -> Result:
    return Result(
        "S7",
        "환불 수령 취소 후 잔액 복구",
        {},
        "제출 범위에 넣을 경우에만: 수령 취소 → 잔액·회차 재계산",
        "회차별 수령 원장(#36)은 이번 제출에서 보류해 실행하지 않음 (H9 예정일 확인은 S8)",
        "not_run",
    )


def s8_refund_h9(run: Run) -> Result:
    """H9 환불 예정일 경과 확인: 일부 환불은 해결 완료가 아니고, 나중에는 알림만 미룬다."""
    with run as c:
        case = _notice(c, CLOSURE)["case"]
        cid = case["case_id"]
        plan = c.put(f"/api/cases/{cid}/refund-plan", json={"expected_refund_on": "2026-12-25"})
        early = c.post("/api/passes/refund-checks", json={"as_of": "2026-12-25T21:00:00+09:00"})
        late = c.post("/api/passes/refund-checks", json={"as_of": "2026-12-26T09:00:00+09:00"})
        again = c.post("/api/passes/refund-checks", json={"as_of": "2026-12-26T10:00:00+09:00"})
        part = c.post(
            f"/api/cases/{cid}/refund-check",
            json={
                "response": "partial",
                "received_amount": 1_000_000,
                "at": "2026-12-26T11:00:00+09:00",
            },
        ).json()
        settled = app.state.store.get_pass("pass-a").is_settled()
        codes = [i["code"] for i in c.get("/api/notifications").json()["items"]]
        ok = (
            plan.status_code == 200
            and early.json()["count"] == 0
            and late.json()["count"] == 1
            and again.json()["count"] == 0
            and part.get("status") == "partial"
            and part.get("settles_all") is False
            and not settled
            and "N29" in codes
            and "N28" not in codes
        )
        actual = (
            f"예정일 당일 0건, 다음 날 1건, 다시 돌려도 {again.json()['count']}건; 일부 환불 "
            f"{part.get('received_amount'):,}원·남은 {part.get('remaining_amount'):,}원, "
            f"해결 완료 {settled}; 알림 {sorted(set(codes))}"
        )
        return Result(
            "S8",
            "H9 환불 예정일 경과 확인 → 일부 환불",
            {"expected_refund_on": "2026-12-25", "response": "partial", "received": 1_000_000},
            "예정일 다음 날 확인 요청 1건(중복 0), 일부 환불은 해결 완료 아님, N29 알림·N28 정리",
            actual,
            "pass" if ok else "fail",
            _trace(c, case),
        )


def s9_loan_deadline(run: Run) -> Result:
    """차용 상환일 D-3 능동 판단: 알림 설정에 따라 ACTION(말 꺼낼 문구) / SILENT."""
    loan = {
        "principal": 1_000_000,
        "due_on": "2027-01-25",
        "interest_kind": "none_explicit",
        "interest_basis": "fixture-explicit-no-interest",
        "funded": True,
    }
    with run as c:
        on = c.post("/api/loans", json=loan).json()["loan"]["loan_id"]
        off = c.post("/api/loans", json=loan).json()["loan"]["loan_id"]
        c.put(f"/api/loans/{on}/preference", json={"reminder": "d3", "tone": "warm"})
        c.put(f"/api/loans/{off}/preference", json={"reminder": "off", "tone": None})
        d3 = c.post("/api/loans/deadline-tick", json={"as_of": "2027-01-22T09:00:00+09:00"})
        rows = d3.json()
        got = {r["case"]["loan_id"]: (r["case"]["decision"], r["case"]["reasons"][0]) for r in rows}
        d0 = c.post("/api/loans/deadline-tick", json={"as_of": "2027-01-25T09:00:00+09:00"}).json()
        got0 = {r["case"]["loan_id"]: (r["case"]["decision"], r["case"]["reasons"][0]) for r in d0}
        ok = (
            got.get(on) == ("ACTION", "deadline_reminder_due")
            # 끈 약속은 알림 없이 조용한 이유만 SILENT로 남는다 (D-3·D0 모두 카드·초안 0)
            and got.get(off) == ("SILENT", "reminder_off")
            and (got0.get(off) == ("SILENT", "reminder_off"))
        )
        return Result(
            "S9",
            "차용 상환일 D-3 능동 판단 (알림 켬 / 끔)",
            {"due_on": "2027-01-25", "reminder": ["d3·warm", "off"]},
            "알림 켠 약속은 D-3에 ACTION(문구 준비), 끈 약속은 D-3·D0 모두 SILENT reminder_off",
            f"D-3: {got} · D0: {got0}",
            "pass" if ok else "fail",
        )


def deep_agents_probe(run: Run) -> Result:
    """폐업 공지 흐름의 Deep Agents 교차 검토(deep_review 노드)를 확인한다.

    키가 없으면 노드가 연결돼 있는지만 보고 not_run으로 둔다 (실행 성공으로 치지 않는다).
    키가 있으면 S1 공지를 돌려 검토 보고(deep_review 문서)의 위임·도구 호출을 확인한다.
    """
    from app.graph import notice_graph

    nodes = list(notice_graph.ORDER)
    inp = {"graph_nodes": nodes, "body": CLOSURE, "pass_id": "pass-a"}
    expected = "deep_review 노드가 하위 역할에 위임하고 읽기 도구를 호출, 판정은 ACTION 유지"
    if "deep_review" not in nodes:
        return Result(
            "DA",
            "Deep Agents 교차 검토 (폐업 공지 흐름)",
            inp,
            expected,
            "폐업 공지 그래프에 deep_review 노드가 없음",
            "blocked",
        )
    if getattr(app.state, "main_model", None) is None:
        return Result(
            "DA",
            "Deep Agents 교차 검토 (폐업 공지 흐름)",
            inp,
            expected,
            "deep_review 노드가 draft 직전에 연결돼 있음. 키가 없어 실행하지 않음 "
            "(처리 기록에 '실행하지 않았어요'만 남음)",
            "not_run",
        )
    with run as c:
        case = _notice(c, CLOSURE)["case"]
        hit = app.state.store.get_doc(notice_graph.DEEP_REVIEW_DOC, case["case_id"])
        report = hit[1] if hit else {}
        ok = (
            case["decision"] == "ACTION"
            and report.get("status") == "done"
            and report.get("delegations", 0) >= 1
        )
        actual = (
            f"{case['decision']} {case['reasons']}, 검토 {report.get('status')} "
            f"위임 {report.get('delegations')}번, 도구 {report.get('tools')}"
        )
        return Result(
            "DA",
            "Deep Agents 교차 검토 (폐업 공지 흐름)",
            inp,
            expected,
            actual,
            "pass" if ok else "fail",
            _trace(c, case),
        )


SCENARIOS: list[Callable[..., Result]] = [
    s1_action,
    s2_duplicate,
    s3_missing_evidence,
    s4_user_state,
    s5_correction,
    s6_approve_reject,
    s7_refund_receipt_cancel,
    s8_refund_h9,
    s9_loan_deadline,
]


def run_all(empty_dir: Path) -> list[Result]:
    settings = get_settings()
    run = Run(EvidenceFinder(settings.rag_sources_dir, embedder=None))
    out = []
    for fn in SCENARIOS:
        out.append(fn(run, empty_dir) if fn is s3_missing_evidence else fn(run))
    out.append(deep_agents_probe(run))
    return out


def _git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    except Exception:  # noqa: BLE001
        return "unknown"


def _dirty() -> bool:
    try:
        return bool(subprocess.check_output(["git", "status", "--porcelain"], text=True).strip())
    except Exception:  # noqa: BLE001
        return True


def environment() -> dict:
    s = get_settings()
    return {
        "commit": _git_sha(),
        "working_tree_dirty": _dirty(),
        "ran_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "python": sys.version.split()[0],
        "os": platform.platform(),
        "mode": "real_model" if s.openai_api_key else "rule (OPENAI_API_KEY 없음)",
        "langsmith": "on"
        if os.environ.get("LANGSMITH_API_KEY")
        else "off (키 없음, trace 링크 없음)",
        "embedder": "없음 (BM25만, Dense 미사용)",
        "allow_incomplete_approval": False,
        "send": "모의 발송함(outbox)만. 실제 문자·메일·전화 없음",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        results = run_all(Path(tmp))
    env = environment()
    args.out.mkdir(parents=True, exist_ok=True)
    stem = f"scenarios-{env['commit'][:7]}"
    (args.out / f"{stem}.json").write_text(
        json.dumps(
            {"environment": env, "results": [asdict(r) for r in results]},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    lines = [
        f"# 심사 장면 실행 기록 — `{env['commit'][:7]}`",
        "",
        *(f"- {k}: {v}" for k, v in env.items()),
        "",
        "| 장면 | 기대 | 실제 | 결과 |",
        "|---|---|---|---|",
        *(f"| {r.id} {r.title} | {r.expected} | {r.actual} | **{r.status}** |" for r in results),
        "",
        f"자세한 입력·trace: `{stem}.json`",
        "",
    ]
    (args.out / f"{stem}.md").write_text("\n".join(lines), encoding="utf-8")
    for r in results:
        print(f"{r.id:3} {r.status:8} {r.actual}")
    return 0 if all(r.status in ("pass", "not_run", "blocked") for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
