"""조건부 18~20 범위 분리 — 상태 명시, 가짜 데이터·타인 정보 열람 금지, 18 읽기 전용 검토."""

from scripts.p0_repro._common import client

AS_OF = "2026-12-22"


def test_conditional_scope_states_are_explicit_and_safe():
    with client() as (c, _store):
        r = c.get("/api/award/conditional-scope")
        assert r.status_code == 200
        out = r.json()
        assert out["policy"] == "S16_roadmap_S17_conditional"
        assert out["statuses"] == {
            "18": "read_only_review_available",
            "19": "not_implemented_until_real_data",
            "20": "blocked_until_consent_policy",
        }
        by_id = {i["id"]: i for i in out["items"]}
        assert by_id["18"]["mode"] == "read_only" and by_id["18"]["guarantees"]["read_only"] is True
        assert by_id["19"]["implemented"] is False
        assert by_id["19"]["guarantees"]["synthetic_prices"] is False
        assert by_id["20"]["implemented"] is False
        assert by_id["20"]["guarantees"]["other_user_data_access"] is False
        for item in out["items"]:
            assert item["guarantees"]["fake_data"] is False
            assert item["guarantees"]["other_user_data_access"] is False
        assert "가짜 데이터" in out["note"]


def test_transfer_review_is_read_only_checklist_from_own_contract():
    with client() as (c, store):
        r = c.get(f"/api/award/passes/pass-a/transfer-review?as_of={AS_OF}")
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["mode"] == "read_only" and out["read_only"] is True
        assert out["other_user_data_access"] is False and out["write_actions"] == []
        assert out["checklist"][0]["answer_from_record"] is None
        assert out["checklist"][0]["evidence"] is None
        assert out["transfer_clause_found"] is True  # pass-a c3 양도·승계 조항
        assert out["remaining_sessions"] == 32
        assert out["checklist"] and all("question" in x for x in out["checklist"])
        assert "양수 거래" in out["disclaimer"]
        # 아무것도 저장하지 않는다
        assert len(c.get("/api/passes").json()) == 1
        assert store.get_doc("award_gmail_link", "x") is None

    with client({"contract": {"clauses": []}}) as (c, _store):
        out = c.get(f"/api/award/passes/pass-a/transfer-review?as_of={AS_OF}").json()
        assert out["transfer_clause_found"] is False
        clause_q = next(x for x in out["checklist"] if x["id"] == "contract_allows")
        assert "사업자에게 서면으로 확인" in clause_q["note"]
        assert c.get("/api/award/passes/nope/transfer-review").status_code == 404
