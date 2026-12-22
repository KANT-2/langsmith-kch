"""N07 출처별 주장 지도."""

from tests.test_flow import CLOSURE

RUMOR = "연남점 다음 달까지 정상 운영한다던데 맞나요? 휴업 아니래요."


def test_verified_and_unverified_claims_are_separated_and_conflict_flagged(client):
    r1 = client.post(
        "/api/notices", json={"pass_id": "pass-a", "body": CLOSURE, "source_trust": "official"}
    )
    client.get(r1.json()["case_url"])
    r2 = client.post(
        "/api/notices",
        json={
            "pass_id": "pass-a",
            "body": "[A필라테스] 시설 공사로 12월 20일부터 27일까지 휴업합니다.",
            "source_trust": "community",
        },
    )
    client.get(r2.json()["case_url"])
    out = client.get("/api/passes/pass-a/source-claims").json()
    trusts = {c["source_trust"] for c in out["claims"]}
    assert {"official", "community"} <= trusts
    by_trust = {c["source_trust"]: c for c in out["claims"]}
    assert (
        by_trust["official"]["claim"] == "closure" and by_trust["official"]["decision"] == "ACTION"
    )
    # 미검증 출처는 분류 전에 보류되어 주장으로 쓰이지 않는다 → 충돌로 세지도 않음
    assert by_trust["community"]["claim"] is None and by_trust["community"]["decision"] == "HOLD"
    assert out["conflicts"] == []
    assert all("action" in c for c in out["conflicts"])
    assert client.get("/api/passes/nope/source-claims").status_code == 404


def test_conflict_rules_unit():
    from app.api.cases import claim_conflicts

    def c(trust, claim, sup=False):
        return {"source_trust": trust, "claim": claim, "superseded": sup}

    assert claim_conflicts([c("official", "closure"), c("official", "suspension")])[0]["kind"] == (
        "official_vs_official"
    )
    out = claim_conflicts([c("official", "closure"), c("sms", "suspension")])
    assert [x["kind"] for x in out] == ["unverified_differs"]
    assert claim_conflicts([c("community", "closure"), c("sms", "suspension")])[0]["kind"] == (
        "unverified_only"
    )
    # 정정으로 대체된 주장은 비교하지 않음
    assert claim_conflicts([c("official", "closure", sup=True), c("official", "succession")]) == []
    assert claim_conflicts([c("official", "closure"), c("sms", "closure")]) == []
