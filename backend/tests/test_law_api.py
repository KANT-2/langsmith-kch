"""국가법령정보 API 연결 — 모두 Mock 전송(httpx.MockTransport). 실제 호출은 PM OC로 scripts에서."""

from datetime import date

import httpx

from app.rag import law_api

SEARCH = {
    "LawSearch": {
        "law": [
            {
                "법령명한글": "할부거래에 관한 법률",
                "법령ID": "001234",
                "법령일련번호": "289407",
                "시행일자": "20260908",
                "공포일자": "20260301",
                "법령구분명": "법률",
                "법령상세링크": "/DRF/lawService.do?MST=289407",
            }
        ]
    }
}
SERVICE = {
    "법령": {
        "기본정보": {"법령ID": "001234", "시행일자": "20260908", "제개정구분": "일부개정"},
        "조문": {
            "조문단위": [
                {"조문여부": "전문", "조문내용": "제3장 할부계약"},
                {
                    "조문여부": "조문",
                    "조문번호": "16",
                    "조문내용": "제16조(소비자의 항변권)",
                    "항": [{"항내용": "① 소비자는 다음 각 호의 사유가 있는 경우..."}],
                },
            ]
        },
    }
}


def _transport(status=200, body=None, html=False):
    def handler(request: httpx.Request):
        assert request.url.params["OC"] == "test-oc" and request.url.params["type"] == "JSON"
        if html:
            return httpx.Response(200, text="<html>승인되지 않은 IP</html>")
        if status != 200:
            return httpx.Response(status)
        path = request.url.path
        return httpx.Response(200, json=SEARCH if path.endswith("lawSearch.do") else SERVICE)

    return httpx.MockTransport(handler)


def test_api_article_has_contract_fields_and_is_verified():
    out = law_api.fetch_article(
        "할부거래에 관한 법률",
        "제16조",
        as_of=date(2026, 12, 21),
        oc="test-oc",
        transport=_transport(),
    )
    ev = out["evidence"]
    assert (
        out["fallback"] is False
        and ev["verification"] == "api_verified"
        and ev["origin"] == "law_api"
    )
    assert ev["article_no"] == "제16조" and "항변권" in ev["text"] and "① 소비자는" in ev["text"]
    assert ev["effective_date"] == "2026-09-08" and ev["applied_as_of"] == "2026-12-21"
    assert ev["source_kind"] == "law" and ev["law_id"] == "001234" and ev["retrieved_at"]


def test_future_only_law_is_not_evidence_and_unavailable_without_valid_copy():
    """기준일 이전 판본이 API에도 사본에도 없으면 근거 없음 (요청서 인용 차단 쪽)."""
    out = law_api.fetch_article(
        "할부거래에 관한 법률",
        "제16조",
        as_of=date(2026, 1, 1),
        oc="test-oc",
        transport=_transport(),
    )
    assert out["reason"] == "no_version_in_force_at_as_of"
    assert out["evidence"]["verification"] == "unavailable"


def _future_current_transport(calls):
    """PM 실측: 현행 조회가 2027-09-09 시행 판본(ID 000355) → 시행일 목록에서 2026 판본 재조회."""
    future = {
        "LawSearch": {
            "law": [
                {
                    "법령명한글": "할부거래에 관한 법률",
                    "법령ID": "000355",
                    "법령일련번호": "999",
                    "시행일자": "20270909",
                }
            ]
        }
    }
    versions = {
        "LawSearch": {
            "law": [
                {
                    "법령명한글": "할부거래에 관한 법률",
                    "법령일련번호": "999",
                    "시행일자": "20270909",
                },
                {
                    "법령명한글": "할부거래에 관한 법률",
                    "법령일련번호": "289407",
                    "시행일자": "20260908",
                },
                {
                    "법령명한글": "할부거래에 관한 법률",
                    "법령일련번호": "100",
                    "시행일자": "20240101",
                },
                {
                    "법령명한글": "할부거래에 관한 법률 시행령",
                    "법령일련번호": "5",
                    "시행일자": "20260101",
                },
            ]
        }
    }
    old = {
        "법령": {
            "기본정보": {"법령ID": "000355", "시행일자": "20260908", "제개정구분": "일부개정"},
            "조문": {
                "조문단위": [
                    {"조문여부": "조문", "조문번호": "1", "조문내용": "제1조(목적)"},
                    {"조문여부": "조문", "조문번호": "16", "조문내용": "제16조(소비자의 항변권)"},
                    {
                        "조문여부": "조문",
                        "조문번호": "16",
                        "조문가지번호": "2",
                        "조문내용": "제16조의2",
                    },
                ]
            },
        }
    }

    def handler(request):
        q = dict(request.url.params)
        calls.append(
            (request.url.path.rsplit("/", 1)[-1], q.get("target"), q.get("MST"), q.get("efYd"))
        )
        if request.url.path.endswith("lawSearch.do"):
            return httpx.Response(200, json=versions if q["target"] == "eflaw" else future)
        assert q == {**q, "target": "eflaw", "MST": "289407", "efYd": "20260908"}
        return httpx.Response(200, json=old)

    return httpx.MockTransport(handler)


def test_future_current_version_requeries_version_in_force_at_as_of():
    calls = []
    out = law_api.fetch_article(
        "할부거래에 관한 법률",
        "제16조",
        as_of=date(2026, 12, 21),
        oc="test-oc",
        transport=_future_current_transport(calls),
    )
    ev = out["evidence"]
    assert out["fallback"] is False and ev["verification"] == "api_verified"
    assert ev["effective_date"] == "2026-09-08" and ev["law_id"] == "000355"
    assert ev["article_no"] == "제16조" and ev["extra"]["version_requeried"] is True
    assert ("lawService.do", "eflaw", "289407", "20260908") in calls


def _article_future_transport(calls, *, include_older=True):
    """현행 법령 머리 시행일은 기준일 이전이지만, 제16조 조문시행일자만 미래인 경우.

    조문 시행일이 기준일 뒤면 eflaw 시행일 목록에서 기준일에 시행 중인 판본을 다시 찾아야 한다.
    """
    current = {
        "LawSearch": {
            "law": [
                {
                    "법령명한글": "할부거래에 관한 법률",
                    "법령ID": "000355",
                    "법령일련번호": "999",
                    "시행일자": "20260601",
                    "법령구분명": "법률",
                }
            ]
        }
    }
    versions_rows = [
        {
            "법령명한글": "할부거래에 관한 법률",
            "법령일련번호": "999",
            "시행일자": "20260601",
        }
    ]
    if include_older:
        versions_rows.append(
            {
                "법령명한글": "할부거래에 관한 법률",
                "법령일련번호": "289407",
                "시행일자": "20240101",
            }
        )
    versions = {"LawSearch": {"law": versions_rows}}

    def service(text, art_eff):
        return {
            "법령": {
                "기본정보": {"법령ID": "000355", "시행일자": "20260601", "제개정구분": "일부개정"},
                "조문": {
                    "조문단위": [
                        {
                            "조문여부": "조문",
                            "조문번호": "16",
                            "조문내용": "제16조(소비자의 항변권)",
                            "조문시행일자": art_eff,
                            "항": [{"항내용": text}],
                        }
                    ]
                },
            }
        }

    def handler(request):
        q = dict(request.url.params)
        calls.append(
            (request.url.path.rsplit("/", 1)[-1], q.get("target"), q.get("MST"), q.get("efYd"))
        )
        if request.url.path.endswith("lawSearch.do"):
            return httpx.Response(200, json=versions if q["target"] == "eflaw" else current)
        if q.get("target") == "eflaw" and q.get("MST") == "289407":
            return httpx.Response(200, json=service("① 옛 시행 판본", "20240101"))
        return httpx.Response(200, json=service("① 아직 시행 전인 조문", "20270601"))

    return httpx.MockTransport(handler)


def test_article_effective_date_after_as_of_requeries_eflaw_version():
    calls = []
    out = law_api.fetch_article(
        "할부거래에 관한 법률",
        "제16조",
        as_of=date(2026, 12, 21),
        oc="test-oc",
        transport=_article_future_transport(calls),
    )
    ev = out["evidence"]
    assert out["fallback"] is False and ev["verification"] == "api_verified"
    assert "① 옛 시행 판본" in ev["text"]
    assert ev["effective_date"] == "2024-01-01"
    assert ev["extra"]["version_requeried"] is True
    assert ev["extra"]["requeried_by"] == "article_effective_date"
    assert ("lawService.do", "law", "999", None) in calls
    assert ("lawService.do", "eflaw", "289407", "20240101") in calls


def test_article_future_effective_date_without_in_force_version_is_blocked():
    """조문 시행일이 기준일 뒤이고 시행 중인 다른 판본도 없으면 API 원문을 반환하지 않는다.

    대체 사본(코퍼스)이 기준일에 시행 중이면 그것만 corpus_fallback으로 쓰고,
    아니면 unavailable로 남긴다. 미래 조문을 근거로 쓰지 않는 안전장치다.
    """
    calls = []
    out = law_api.fetch_article(
        "할부거래에 관한 법률",
        "제16조",
        as_of=date(2026, 12, 21),
        oc="test-oc",
        transport=_article_future_transport(calls, include_older=False),
    )
    ev = out["evidence"]
    assert ev["verification"] == "corpus_fallback" and out["fallback"] is True
    assert out["reason"] == "not_in_force_at_as_of"
    assert ev["origin"] == "corpus" and ev["effective_date"] == "2026-09-08"
    assert not any("아직 시행 전" in str(ev.get("text")) for _ in [0])


def test_article_future_effective_date_and_future_only_corpus_is_unavailable():
    calls = []
    out = law_api.fetch_article(
        "할부거래에 관한 법률",
        "제16조",
        as_of=date(2026, 1, 1),  # 코퍼스 시행일 2026-09-08 이전
        oc="test-oc",
        transport=_article_future_transport(calls, include_older=False),
    )
    assert out["fallback"] is True
    assert out["evidence"]["verification"] == "unavailable"
    assert out["evidence"]["text"] == ""


def test_article_match_is_exact():
    assert law_api._same_article("제16조", "제16조 제1항")
    assert not law_api._same_article("제16조의2", "제16조")
    assert not law_api._same_article("제16조", "제1조")


def test_errors_fall_back_to_verified_corpus_and_say_so():
    for t in (
        _transport(status=429),
        _transport(status=403),
        _transport(status=503),
        _transport(html=True),
    ):
        out = law_api.fetch_article(
            "할부거래에 관한 법률", "제16조", as_of=date(2026, 12, 21), oc="test-oc", transport=t
        )
        assert out["fallback"] is True and out["evidence"]["verification"] == "corpus_fallback"
        assert out["reason"] in {
            "rate_limited",
            "not_authorized",
            "server_error",
            "not_authorized_or_html",
        }


def test_no_key_never_calls_network():
    def boom(request):
        raise AssertionError("network must not be called")

    out = law_api.fetch_article(
        "할부거래에 관한 법률",
        "제16조",
        as_of=date(2026, 12, 21),
        oc="",
        transport=httpx.MockTransport(boom),
    )
    assert out["reason"] == "law_api_not_configured" and out["fallback"] is True


def test_unknown_law_without_corpus_is_unavailable(client):
    r = client.get("/api/law/article", params={"law": "없는 법률", "article": "제1조"})
    assert r.status_code == 404 and r.json()["evidence"]["verification"] == "unavailable"
    assert client.get("/api/law/status").json()["configured"] is False
    assert (
        client.get("/api/law/article", params={"law": "민법", "article": "아무거나"}).status_code
        == 422
    )
