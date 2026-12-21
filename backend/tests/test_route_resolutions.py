"""경로별 해결 기록 API (S08)."""

from tests.test_flow import CLOSURE


def test_card_resolution_blocks_new_card_request_but_business_continues(client):
    r = client.post(
        "/api/passes/pass-a/resolutions",
        json={"route": "card_company", "kind": "installment_stopped"},
    )
    assert r.status_code == 200, r.text
    assert any(x["route"] == "card_company" for x in r.json()["resolutions"])
    again = client.post(
        "/api/passes/pass-a/resolutions",
        json={"route": "card_company", "kind": "installment_stopped"},
    )
    assert len(again.json()["resolutions"]) == len(r.json()["resolutions"])  # 중복 기록 없음
    acc = client.post(
        "/api/notices", json={"pass_id": "pass-a", "body": CLOSURE, "source_trust": "official"}
    )
    case = client.get(acc.json()["case_url"]).json()
    drafts = client.get(acc.json()["case_url"] + "/drafts").json()
    assert "card_company" not in {d["route"] for d in drafts}  # 해결된 경로는 요청서 없음
    assert case["decision"] in ("ACTION", "SILENT")


def test_invalid_route_kind_pairs_and_refund_not_recordable_here(client):
    bad = client.post(
        "/api/passes/pass-a/resolutions", json={"route": "business", "kind": "installment_stopped"}
    )
    assert bad.status_code == 422
    refund = client.post(
        "/api/passes/pass-a/resolutions", json={"route": "business", "kind": "refund_received"}
    )
    assert refund.status_code == 422  # 환불 입금은 금액 증빙 경로로만
    assert (
        client.post(
            "/api/passes/nope/resolutions", json={"route": "card_company", "kind": "claim_filed"}
        ).status_code
        == 404
    )
