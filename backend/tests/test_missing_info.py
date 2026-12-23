"""요청서 빈칸: 필수·선택·근거 나누기와 항목별 입력 (PM 12/18 답변 ②).

- 필수: 승인을 막음. POST /info로 형식 검사를 통과해야 풀림. 본문 수정으로는 안 풀림
- 선택: 승인을 막지 않음
- 근거 부족: 승인을 막고, 입력으로도 못 풂
- 승인 때 빈칸을 다시 나누고 채운 값도 다시 검사
"""

import pytest

from app.approval.info import InfoKind, check_value, classify_info, split_missing
from app.graph import drafting
from app.graph.evidence import MISSING_EVIDENCE
from app.main import app
from tests.test_flow import drafts, notice, user


@pytest.mark.parametrize(
    ("label", "kind"),
    [
        (MISSING_EVIDENCE, InfoKind.EVIDENCE),
        ("환불 약관 조항", InfoKind.EVIDENCE),
        ("카드 승인번호", InfoKind.REQUIRED),
        ("회원 연락처", InfoKind.REQUIRED),
        ("결제 영수증 사본", InfoKind.OPTIONAL),
        ("공지 캡처", InfoKind.OPTIONAL),
        ("환급받을 계좌", InfoKind.OPTIONAL),
        # 필수 말이 섞이면 필수, AI가 '(선택)'이라고 적어도 서버는 그 말로 나누지 않음
        ("승인번호가 적힌 영수증 사본", InfoKind.REQUIRED),
        ("(선택) 카드 승인번호", InfoKind.REQUIRED),
        # 처음 보는 말은 필수 (잘못 승인되는 쪽을 막는다)
        ("센터 담당자 확인", InfoKind.REQUIRED),
    ],
)
def test_classify_info(label, kind):
    assert classify_info(label) == kind


def test_split_missing_keeps_order_and_dedupes():
    blocking, optional = split_missing(
        ["카드 승인번호", "결제 영수증 사본", MISSING_EVIDENCE, "카드 승인번호", " "]
    )
    assert blocking == ["카드 승인번호", MISSING_EVIDENCE]
    assert optional == ["결제 영수증 사본"]


@pytest.mark.parametrize(
    ("label", "value", "ok"),
    [
        ("카드 승인번호", "12345678", True),
        ("카드 승인번호", "12ab", False),
        ("카드 끝 4자리", "1234", True),
        ("카드번호", "1234-5678-9012-3456", False),  # 전체 카드번호는 받지 않는다
        ("회원 연락처", "010-1234-5678", True),
        ("회원 연락처", "member@example.com", True),
        ("회원 연락처", "아무 말", False),
        ("회원 성명", "사용자 A", True),
        ("회원 성명", "", False),
        ("회원 성명", "https://example.com", False),
        ("회원 성명", "가" * 101, False),
        ("센터 담당자 확인", "환불 보장", False),  # 쓰지 않는 말
    ],
)
def test_check_value(label, value, ok):
    assert (check_value(label, value) is None) == ok


def _writer_with_missing(extra: dict[str, list[str]]):
    """규칙 작성기 출력에 경로별 빈칸을 더한다 (AI가 빈칸을 적은 상황)."""

    def writer(inp):
        out = drafting.rule_output(inp)
        for d in out.drafts:
            d.missing_info = [*d.missing_info, *extra.get(d.route.value, [])]
        return drafting.write_requests(inp, generate=lambda _m: out, max_rewrites=0)

    return writer


def _fill(client, draft_id: str, **items: str):
    body = {"items": [{"label": k, "value": v} for k, v in items.items()]}
    return client.post(f"/api/drafts/{draft_id}/info", json=body)


def test_required_blocks_until_filled_and_body_edit_does_not_clear(client):
    app.state.allow_incomplete = False
    app.state.writer = _writer_with_missing({"card_company": ["카드 승인번호", "결제 영수증 사본"]})
    case = notice(client)["case"]
    d = drafts(client, case["case_id"])["card_company"]
    assert d["missing_info"] == ["카드 승인번호"]
    assert d["optional_info"] == ["결제 영수증 사본"]

    r = client.post(f"/api/drafts/{d['draft_id']}/approve")
    assert r.status_code == 409 and r.json()["error"] == "incomplete"
    assert r.json()["missing_info"] == ["카드 승인번호"]

    # 본문에 적어도 빈칸은 풀리지 않는다 (PM 정책: 구조적 입력 검증 후에만)
    edited = client.put(
        f"/api/drafts/{d['draft_id']}", json={"body": d["body"] + " 승인번호 12345678"}
    ).json()
    assert edited["missing_info"] == ["카드 승인번호"]
    assert client.post(f"/api/drafts/{edited['draft_id']}/approve").status_code == 409

    # 틀린 값 → 422, 아무것도 바뀌지 않음
    bad = _fill(client, edited["draft_id"], **{"카드 승인번호": "12ab"})
    assert bad.status_code == 422 and bad.json()["error"] == "invalid_info"
    assert bad.json()["errors"][0]["label"] == "카드 승인번호"
    assert drafts(client, case["case_id"])["card_company"]["draft_id"] == edited["draft_id"]

    # 선택 빈칸은 값을 받지 않음
    opt = _fill(client, edited["draft_id"], **{"결제 영수증 사본": "있음"})
    assert opt.status_code == 422

    ok = _fill(client, edited["draft_id"], **{"카드 승인번호": "12345678"})
    assert ok.status_code == 201, ok.text
    new = ok.json()
    assert new["missing_info"] == [] and new["optional_info"] == ["결제 영수증 사본"]
    assert new["provided_info"] == [{"label": "카드 승인번호", "value": "12345678"}]
    assert new["supersedes_draft_id"] == edited["draft_id"]

    # 옛 버전은 승인 불가, 최신 버전만 승인 (선택 빈칸은 막지 않음)
    stale = client.post(f"/api/drafts/{edited['draft_id']}/approve")
    assert stale.status_code == 409 and stale.json()["error"] == "stale"
    r = client.post(f"/api/drafts/{new['draft_id']}/approve")
    assert r.status_code == 200, r.text
    assert [o["draft_id"] for o in client.get("/api/outbox").json()] == [new["draft_id"]]


def test_optional_only_draft_is_approvable(client):
    app.state.allow_incomplete = False
    app.state.writer = _writer_with_missing({"business": ["결제 영수증 사본", "환급받을 계좌"]})
    d = drafts(client, notice(client)["case"]["case_id"])["business"]
    assert d["missing_info"] == [] and len(d["optional_info"]) == 2
    assert client.post(f"/api/drafts/{d['draft_id']}/approve").status_code == 200


def test_missing_evidence_cannot_be_filled(client):
    app.state.allow_incomplete = False
    app.state.store.passes["pass-g"] = user("pass-g", contract__prepayment_guarantee="verified")
    g = drafts(client, notice(client, pass_id="pass-g")["case"]["case_id"])["guarantor"]
    assert MISSING_EVIDENCE in g["missing_info"]
    r = _fill(client, g["draft_id"], **{MISSING_EVIDENCE: "있어요"})
    assert r.status_code == 422 and "근거" in r.json()["errors"][0]["reason"]
    assert client.post(f"/api/drafts/{g['draft_id']}/approve").status_code == 409


def test_unknown_label_is_rejected(client):
    d = drafts(client, notice(client)["case"]["case_id"])["business"]
    r = _fill(client, d["draft_id"], **{"없는 빈칸": "값"})
    assert r.status_code == 422 and r.json()["errors"][0]["label"] == "없는 빈칸"


def test_approval_rechecks_provided_values(client):
    """채운 뒤 값이 바뀌어 형식에 안 맞으면 승인 409 (저장된 값을 믿지 않음)."""
    app.state.allow_incomplete = False
    app.state.writer = _writer_with_missing({"card_company": ["카드 승인번호"]})
    d = drafts(client, notice(client)["case"]["case_id"])["card_company"]
    new = _fill(client, d["draft_id"], **{"카드 승인번호": "12345678"}).json()
    app.state.store.drafts[new["draft_id"]].provided_info[0].value = "1234-5678-9012-3456"
    r = client.post(f"/api/drafts/{new['draft_id']}/approve")
    assert r.status_code == 409 and r.json()["error"] == "incomplete"
    assert r.json()["info_issues"]
    assert client.get("/api/outbox").json() == []


def test_sent_draft_cannot_be_filled(client):
    d = drafts(client, notice(client)["case"]["case_id"])["business"]
    client.post(f"/api/drafts/{d['draft_id']}/approve")
    r = _fill(client, d["draft_id"], **{"카드 승인번호": "12345678"})
    assert r.status_code == 409 and r.json()["error"] == "not_editable"


def test_demo_sample_values_pass_the_server_check():
    """화면의 '가상 값 넣기'(frontend/lib/draft-info.ts)가 넣는 값은 서버 검사를 통과해야 한다."""
    import re
    from pathlib import Path

    from app.approval.info import check_value

    src = Path(__file__).resolve().parents[2] / "frontend" / "lib" / "draft-info.ts"
    body = src.read_text(encoding="utf-8").split("export function sampleValue")[1].split("\n}")[0]
    values = {v for v in re.findall(r'return "([^"]+)"', body)}
    assert "떼돈카드 고객센터" in values and "12345678" in values
    labels = {"12345678": "카드 승인번호", "0000": "카드번호 끝 4자리", "010-0000-0000": "연락처"}
    labels["minji@example.com"] = "회원 이메일"
    for v in values:
        assert check_value(labels.get(v, "카드사명"), v) is None, v
