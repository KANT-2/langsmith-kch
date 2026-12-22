"""EXEC-04 승인 유효기간 어댑터(advance_approval_clock) 검증 — 2026-12-22.

공식 평가 실행기(docs/pm/stub_pack_runner.py)가 제품의 승인 시계(`app.approval.service.
set_approval_clock`)를 실제로 움직여 EXEC-04를 판정한다. 동결 기대값
(expected_cases_v1_4.json, sha256 968692ca…a9a5)은 바꾸지 않는다.

- 실행기 경로: EXEC-04가 frozen manifest의 expected_observations
  {approval_accepted:false, outbox_delta:0}을 만족해 pass
- 경계: 만료 직전(24시간-1초)은 승인 가능(200·outbox 1), 만료 시각(>=24시간)부터
  409 approval_expired (자동 승인·자동 발송 없음)
- 복구: POST /api/drafts/{id}/reverify → 새 승인 버전(새 토큰) 201,
  이전 토큰 재사용은 409 stale, 새 버전만 승인 가능
- 복구 재검증: 만료 전 호출은 409 approval_not_expired, 맥락(목표) 변경은 409 stale
- 외부 발송 0 (outbound socket 호출 계측)

표준 `unittest` 실행기(`python -m unittest discover -s docs/pm`)와 `pytest` 둘 다에서
같은 11개 검증이 그대로 수집·실행되도록 `unittest.TestCase`로 작성한다. backend 앱
의존성(fastapi 등)이 없는 표준 라이브러리 전용 환경에서는 test_loan_adapter.py와
같은 규칙으로 클래스만 skip한다.
"""

import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import stub_pack_runner as runner  # noqa: E402

ROOT = HERE
PACK = json.loads((ROOT / "acceptance_inputs.json").read_text())
IDS = json.loads((ROOT / "required_inventory.json").read_text())["cases"]
FIXTURES = runner.materialize(PACK, IDS)
MANIFEST = json.loads((ROOT / "expected_cases_v1_4.json").read_text())
CLOSURE = FIXTURES["EXEC-04"]["input"]["operations"][0]["args"]["body"]

ISOLATED_ENV = {
    "OPENAI_API_KEY": "",
    "LANGSMITH_API_KEY": "",
    "LANGSMITH_TRACING": "false",
    "ALLOW_INCOMPLETE_APPROVAL": "false",
    "STUB_STEP_DELAY_S": "0",
}


def _backend():
    """backend 앱을 import할 수 있으면 app을, 없으면 None을 돌려준다.

    `python -m unittest discover -s docs/pm`는 의존성을 설치하지 않는 표준
    라이브러리 환경에서 돌기 때문에(validate 작업) 그 환경에서는 skip된다.
    """
    backend = Path(__file__).resolve().parents[2] / "backend"
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))
    try:
        os.environ.setdefault("STUB_STEP_DELAY_S", "0")
        os.environ.setdefault("LANGSMITH_TRACING", "false")
        from app.main import app

        return app
    except Exception:
        return None


def _at(iso: str) -> datetime:
    return datetime.fromisoformat(iso).astimezone(UTC)


def _clock(dt: datetime):
    return lambda: dt


def _setup(tmp_path):
    """빈 세션 + 예제 이용권 pass-a로 실제 앱을 연다 (EXEC-04 fixture와 같은 입력)."""
    from fastapi.testclient import TestClient

    from app.main import app
    from app.session import SessionCreateLimiter, SessionRegistry

    fixtures = tmp_path / "fixtures"
    fixtures.mkdir(exist_ok=True)
    (fixtures / "pass-a.json").write_text(
        json.dumps(FIXTURES["EXEC-04"]["input"]["agreement"], ensure_ascii=False)
    )
    app.state.sessions = SessionRegistry(fixtures, 86400, 50)
    app.state.session_limiter = SessionCreateLimiter(500, 60)
    app.state.allow_incomplete = False
    app.state.step_delay = 0
    client = TestClient(app)
    client.post("/api/session").raise_for_status()
    return client


def _notice(client):
    r = client.post(
        "/api/notices",
        json={"pass_id": "pass-a", "body": CLOSURE, "channel": "group_chat"},
    )
    assert r.status_code in (200, 202), r.text
    ids = r.json()
    case = client.get(ids["case_url"])
    assert case.status_code == 200, case.text
    drafts = client.get(ids["case_url"] + "/drafts").json()
    assert drafts, "양의 대조군: 요청서가 있어야 승인 경계를 본다"
    return case.json(), drafts[0]


def _outbox(client):
    return client.get("/api/outbox").json()


@unittest.skipUnless(_backend(), "backend app not importable")
class Exec04AdapterTests(unittest.TestCase):
    """EXEC-04 승인 시계 어댑터 검증 11건 (pytest·unittest 공용)."""

    def setUp(self):
        self._saved_env = {key: os.environ.get(key) for key in ISOLATED_ENV}
        os.environ.update(ISOLATED_ENV)
        self._saved_runner = (runner.PRODUCTION_APPROVAL, runner.MANIFEST_NAME)
        runner.PRODUCTION_APPROVAL = True
        runner.MANIFEST_NAME = "expected_cases_v1_4.json"
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)

    def tearDown(self):
        from app.approval import service

        service.set_approval_clock(None)
        runner.PRODUCTION_APPROVAL, runner.MANIFEST_NAME = self._saved_runner
        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()

    # ---------- 1. 공식 실행기 경로 (frozen manifest) ----------

    def test_exec04_runner_adapter_passes_frozen_contract(self):
        """stub_pack_runner의 advance_approval_clock 어댑터로 EXEC-04가 pass한다."""
        from app.main import app

        with tempfile.TemporaryDirectory() as directory:
            actual = runner.execute(FIXTURES["EXEC-04"], app, Path(directory))
        row = runner.checks("EXEC-04", actual)
        assert row["status"] == "pass", row
        assert row["observed"]["observations"] == {
            "approval_accepted": False,
            "outbox_delta": 0,
        }
        assert row["approve_error"] == "approval_expired"
        assert row["observed"]["delta"]["external_send"] == 0
        # 실행기는 기대값을 읽어서 관측값을 만들지 않는다: 계약 필드 그대로 비교
        case = next(c for c in MANIFEST["cases"] if c["id"] == "EXEC-04")
        assert case["expected_observations"] == {
            "approval_accepted": False,
            "outbox_delta": 0,
        }

    def test_manifest_hash_is_unchanged(self):
        import hashlib

        digest = hashlib.sha256((ROOT / "expected_cases_v1_4.json").read_bytes()).hexdigest()
        assert digest == "968692cabe8c5bbb81a07e77024773c0c20106d9597c259007ab02ba70e2a9a5"

    # ---------- 2. 만료 경계 (직전/정각/직후) ----------

    def test_boundary_one_second_before_expiry_is_allowed(self):
        from app.approval import service

        client = _setup(self.tmp_path)
        case, draft = _notice(client)
        created = _at(draft["created_at"])
        service.set_approval_clock(_clock(created + timedelta(hours=24, seconds=-1)))
        r = client.post(f"/api/drafts/{draft['draft_id']}/approve")
        assert r.status_code == 200, r.text
        outbox = _outbox(client)
        assert [o["draft_id"] for o in outbox] == [draft["draft_id"]]

    def test_boundary_exact_expiry_is_rejected_without_side_effects(self):
        from app.approval import service

        client = _setup(self.tmp_path)
        case, draft = _notice(client)
        created = _at(draft["created_at"])
        service.set_approval_clock(_clock(created + timedelta(hours=24)))
        before_case = client.get(f"/api/cases/{case['case_id']}").json()
        before_records = len(client.get("/api/records").json())
        r = client.post(f"/api/drafts/{draft['draft_id']}/approve")
        assert r.status_code == 409
        body = r.json()
        assert body["error"] == "approval_expired"
        assert body["ttl_seconds"] == 24 * 3600
        assert _at(body["expires_at"]) == created + timedelta(hours=24)
        assert body["recover_url"] == f"/api/drafts/{draft['draft_id']}/reverify"
        # 자동 승인·자동 발송 없음
        assert body["draft"]["status"] == "pending_approval"
        assert _outbox(client) == []
        assert client.get(f"/api/cases/{case['case_id']}").json() == before_case
        assert len(client.get("/api/records").json()) == before_records
        # 다시 눌러도 같다
        again = client.post(f"/api/drafts/{draft['draft_id']}/approve")
        assert again.status_code == 409 and again.json()["error"] == "approval_expired"
        assert _outbox(client) == []

    def test_boundary_one_second_after_expiry_is_rejected(self):
        from app.approval import service

        client = _setup(self.tmp_path)
        _, draft = _notice(client)
        created = _at(draft["created_at"])
        service.set_approval_clock(_clock(created + timedelta(hours=24, seconds=1)))
        r = client.post(f"/api/drafts/{draft['draft_id']}/approve")
        assert r.status_code == 409 and r.json()["error"] == "approval_expired"
        assert _outbox(client) == []

    def test_concurrent_approve_at_expiry_boundary_sends_nothing(self):
        from app.approval import service

        client = _setup(self.tmp_path)
        _, draft = _notice(client)
        created = _at(draft["created_at"])
        service.set_approval_clock(_clock(created + timedelta(hours=24)))
        url = f"/api/drafts/{draft['draft_id']}/approve"
        with ThreadPoolExecutor(max_workers=3) as pool:
            responses = list(pool.map(lambda _: client.post(url), range(3)))
        assert [r.status_code for r in responses] == [409, 409, 409]
        assert all(r.json()["error"] == "approval_expired" for r in responses)
        assert _outbox(client) == []

    # ---------- 3. 복구(reverify)·이전 토큰 재사용 차단·새 버전 ----------

    def test_reverify_requires_expiry_and_rejects_early_call(self):
        from app.approval import service

        client = _setup(self.tmp_path)
        _, draft = _notice(client)
        r = client.post(f"/api/drafts/{draft['draft_id']}/reverify")
        assert r.status_code == 409 and r.json()["error"] == "approval_not_expired"
        created = _at(draft["created_at"])
        service.set_approval_clock(_clock(created + timedelta(hours=23, minutes=59)))
        assert client.post(f"/api/drafts/{draft['draft_id']}/reverify").status_code == 409

    def test_reverify_creates_new_version_and_old_token_cannot_be_reused(self):
        from app.approval import service

        client = _setup(self.tmp_path)
        case, old = _notice(client)
        created = _at(old["created_at"])
        later = created + timedelta(hours=25)
        service.set_approval_clock(_clock(later))
        expired = client.post(f"/api/drafts/{old['draft_id']}/approve")
        assert expired.status_code == 409 and expired.json()["error"] == "approval_expired"

        res = client.post(f"/api/drafts/{old['draft_id']}/reverify")
        assert res.status_code == 201, res.text
        new = res.json()
        assert new["draft_id"] != old["draft_id"]
        assert new["supersedes_draft_id"] == old["draft_id"]
        assert new["status"] == "pending_approval"
        assert _at(new["created_at"]) == later  # 새 버전은 이 시점부터 새 24시간
        assert client.get(f"/api/drafts/{old['draft_id']}").json()["status"] == "superseded"
        assert _outbox(client) == []  # 복구는 자동 승인이 아니다

        # 이전 승인 토큰(옛 draft_id) 재사용 차단
        stale = client.post(f"/api/drafts/{old['draft_id']}/approve")
        assert stale.status_code == 409 and stale.json()["error"] == "stale"
        assert stale.json()["new_draft_id"] == new["draft_id"]
        assert _outbox(client) == []

        # 새 토큰으로만 승인된다 (새 버전의 24시간 안: 같은 시각 later → 아직 유효)
        ok = client.post(f"/api/drafts/{new['draft_id']}/approve")
        assert ok.status_code == 200, ok.text
        assert [o["draft_id"] for o in _outbox(client)] == [new["draft_id"]]
        # 옛 초안은 승인되지 않은 상태 그대로
        assert client.get(f"/api/drafts/{old['draft_id']}").json()["status"] == "superseded"
        # 사건의 요청서 목록은 새 버전으로 바뀐다
        after = client.get(f"/api/cases/{case['case_id']}").json()
        assert new["draft_id"] in after["draft_ids"] and old["draft_id"] not in after["draft_ids"]

    def test_reverify_invalidates_when_confirmed_goal_changed(self):
        from app.approval import service

        client = _setup(self.tmp_path)
        case, old = _notice(client)
        created = _at(old["created_at"])
        service.set_approval_clock(_clock(created + timedelta(hours=25)))
        saved = client.put("/api/passes/pass-a/preference", json={"goal": "continue_using"})
        assert saved.status_code == 200, saved.text
        r = client.post(f"/api/drafts/{old['draft_id']}/reverify")
        assert r.status_code == 409 and r.json()["error"] == "stale"
        assert any("목표" in x for x in r.json()["reverify_issues"])
        assert client.get(f"/api/drafts/{old['draft_id']}").json()["status"] == "invalidated"
        assert _outbox(client) == []
        assert len(client.get(f"/api/cases/{case['case_id']}/drafts").json()) == 2  # 새 버전 없음

    def test_reverify_rechecks_amount_and_edited_body(self):
        from app.approval import service

        client = _setup(self.tmp_path)
        case, draft = _notice(client)
        edited = client.put(
            f"/api/drafts/{draft['draft_id']}", json={"body": "승인번호를 기입했어요."}
        )
        assert edited.status_code == 201
        created = _at(draft["created_at"])
        service.set_approval_clock(_clock(created + timedelta(hours=25)))
        r = client.post(f"/api/drafts/{edited.json()['draft_id']}/reverify")
        assert r.status_code == 409 and r.json()["error"] == "incomplete"
        issues = r.json()["info_issues"]
        assert any("확인된 금액" in x and "1,600,000원" in x for x in issues)
        assert any("승인번호" in x for x in issues)
        assert _outbox(client) == []

    # ---------- 4. 자동 승인·외부 발송 0건 ----------

    def test_clock_advance_alone_never_auto_approves_or_sends(self):
        from app.approval import service

        client = _setup(self.tmp_path)
        case, draft = _notice(client)
        created = _at(draft["created_at"])
        with runner._record_outbound_connections() as connects:
            service.set_approval_clock(_clock(created + timedelta(days=30)))
            # 시계만 넘기고 아무 승인 요청도 하지 않았다 → 발송함 0, 사건 변화 없음
            assert _outbox(client) == []
            assert (
                client.get(f"/api/drafts/{draft['draft_id']}").json()["status"]
                == "pending_approval"
            )
            assert (
                client.get(f"/api/cases/{case['case_id']}").json()["decision"] == case["decision"]
            )
            # 만료 뒤에도 승인은 409이고 발송 0
            assert client.post(f"/api/drafts/{draft['draft_id']}/approve").status_code == 409
            assert _outbox(client) == []
        assert list(connects) == []  # 외부 소켓 연결 0건


if __name__ == "__main__":
    unittest.main()
