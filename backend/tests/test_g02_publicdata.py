"""G02 공개 데이터: 연결 대기 명시 · 요청/응답 검증 · 오류 · 캐시 · 호출 제한 · 출처."""

import io
import json
import urllib.error
import urllib.parse

import pytest

from app.config import get_settings
from app.publicdata import service as pd

SECRET_NTS = "fake-nts-service-key-0001"
SECRET_KAKAO = "fake-kakao-rest-api-key-0001"


class FakeResp:
    def __init__(self, body, status=200):
        self.body = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.status = status

    def read(self, n: int = -1) -> bytes:
        return self.body if n < 0 else self.body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    pd.reset_runtime_state()
    s = get_settings()
    for key, value in (
        ("nts_service_key", ""),
        ("consumer_agency_api_url", ""),
        ("consumer_agency_key", ""),
        ("kakao_rest_api_key", ""),
        ("public_data_rate_limit_per_min", 30),
        ("public_data_cache_ttl_s", 300),
        ("public_data_consumer_cache_ttl_s", 21600),
    ):
        monkeypatch.setattr(s, key, value)
    yield
    pd.reset_runtime_state()


CA_URL = "https://api.odcloud.kr/api/15000000/v1/uddi:11111111-2222-3333-4444-555555555555"
KAKAO_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"


def _configure(monkeypatch, **kw):
    s = get_settings()
    for k, v in kw.items():
        monkeypatch.setattr(s, k, v)
    return s


# ---------------- 연결 대기 명시 ----------------


def test_status_without_keys_reports_connection_pending_not_fake_complete(client):
    body = client.get("/api/public-data/status").json()
    assert body["connected"] == []
    assert set(body["connection_pending"]) == {"nts", "consumer_agency", "kakao_local"}
    by_source = {s["source"]: s for s in body["sources"]}
    for src in by_source.values():
        assert src["configured"] is False and src["status"] == "connection_pending"
        assert src["missing_env"]
        assert src["attribution"] and src["license"] and src["docs_url"]
    assert "가짜 명부" in by_source["nts"]["note"]
    names = {x["name"] for x in body["external_pending"]}
    assert {"바디코디", "스튜디오메이트", "네이버 예약", "오픈뱅킹", "마이데이터"} <= names
    assert "CONSUMER_AGENCY_API_URL" in by_source["consumer_agency"]["missing_env"]
    assert by_source["kakao_local"]["missing_env"] == ["KAKAO_REST_API_KEY"]


def test_status_with_keys_reports_connected(client, monkeypatch):
    _configure(
        monkeypatch,
        nts_service_key=SECRET_NTS,
        consumer_agency_api_url=CA_URL,
        kakao_rest_api_key=SECRET_KAKAO,
    )
    body = client.get("/api/public-data/status").json()
    assert set(body["connected"]) == {"nts", "consumer_agency", "kakao_local"}
    assert body["connection_pending"] == []
    assert SECRET_NTS not in client.get("/api/public-data/status").text
    assert SECRET_KAKAO not in client.get("/api/public-data/status").text


def test_all_public_data_endpoints_return_409_connection_pending_without_keys(client):
    r1 = client.get("/api/public-data/consumer-disputes?query=필라테스")
    assert r1.status_code == 409 and r1.json()["error"] == "connection_pending"
    assert "CONSUMER_AGENCY_API_URL" in r1.json()["missing_env"]
    r2 = client.get("/api/public-data/local/search?query=필라테스")
    assert r2.status_code == 409 and r2.json()["error"] == "connection_pending"
    assert r2.json()["missing_env"] == ["KAKAO_REST_API_KEY"]
    r3 = client.post("/api/public-data/bizstatus/lookup", json={"biz_reg_no": "000-00-00001"})
    assert r3.status_code == 409 and r3.json()["error"] == "connection_pending"
    assert r3.json()["missing_env"] == ["NTS_SERVICE_KEY"]


# ---------------- 한국소비자원 ----------------


def test_consumer_disputes_contract_validation_cache_and_provenance(client, monkeypatch):
    _configure(monkeypatch, consumer_agency_api_url=CA_URL, consumer_agency_key=SECRET_NTS)
    seen = []

    def fake_open(req, timeout):
        seen.append(req)
        return FakeResp(
            {
                "currentCount": 2,
                "matchCount": 2,
                "page": 1,
                "perPage": 10,
                "totalCount": 17,
                "data": [
                    {
                        "접수일": "2026-09-30",
                        "지역": "서울",
                        "물품소분류": "헬스클럽",
                        "청구이유": "계약해제",
                        "처리결과": "환급 권고",
                    },
                    {
                        "접수일": "2026-08-01",
                        "지역": "부산",
                        "물품소분류": "학원",
                        "청구이유": "중도해지",
                        "처리결과": "합의",
                    },
                ],
            }
        )

    monkeypatch.setattr(pd, "_open", fake_open)
    r = client.get("/api/public-data/consumer-disputes?query=헬스")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "consumer_agency"
    assert body["total_count"] == 17
    assert len(body["items"]) == 1 and body["items"][0]["item"] == "헬스클럽"
    assert body["items"][0]["result"] == "환급 권고"
    assert body["query_filtered_client_side"] is True
    prov = body["provenance"]
    assert prov["source_name"] == "한국소비자원 소비자 피해구제 정보"
    assert prov["endpoint"] == CA_URL and prov["cached"] is False
    assert prov["attribution"] and prov["license"] and prov["retrieved_at"]
    # 요청 계약: serviceKey·page·perPage·returnType=JSON
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(seen[0].full_url).query)
    assert q["serviceKey"] == [SECRET_NTS] and q["returnType"] == ["JSON"]
    assert q["page"] == ["1"] and q["perPage"] == ["10"]
    assert SECRET_NTS not in r.text

    # 두 번째 호출은 캐시 → opener 추가 호출 없음, provenance.cached=true
    r2 = client.get("/api/public-data/consumer-disputes?query=헬스")
    assert r2.status_code == 200 and len(seen) == 1
    assert r2.json()["provenance"]["cached"] is True

    audit = client.get("/api/public-data/audit").json()["items"]
    assert len(audit) >= 2
    assert {a["cached"] for a in audit if a["source"] == "consumer_agency"} == {True, False}
    assert SECRET_NTS not in client.get("/api/public-data/audit").text
    assert "헬스" not in client.get("/api/public-data/audit").text  # 검색어 원문 저장 안 함


def test_consumer_disputes_upstream_auth_error_does_not_leak_key(client, monkeypatch):
    _configure(monkeypatch, consumer_agency_api_url=CA_URL, consumer_agency_key=SECRET_NTS)

    def unauthorized(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)

    monkeypatch.setattr(pd, "_open", unauthorized)
    r = client.get("/api/public-data/consumer-disputes?query=헬스")
    assert r.status_code == 502 and r.json()["error"] == "upstream_auth_failed"
    assert SECRET_NTS not in r.text
    # 실패는 캐시하지 않는다 → 다시 호출하면 다시 시도
    r2 = client.get("/api/public-data/consumer-disputes?query=헬스")
    assert r2.status_code == 502


def test_consumer_disputes_upstream_429_and_bad_body(client, monkeypatch):
    _configure(monkeypatch, consumer_agency_api_url=CA_URL, consumer_agency_key=SECRET_NTS)

    def limited(req, timeout):
        headers = {"Retry-After": "7"}
        raise urllib.error.HTTPError(req.full_url, 429, "Too Many", headers, None)

    monkeypatch.setattr(pd, "_open", limited)
    r = client.get("/api/public-data/consumer-disputes?query=헬스")
    assert r.status_code == 429 and r.json()["error"] == "upstream_rate_limited"
    assert r.headers["retry-after"] == "7"

    monkeypatch.setattr(pd, "_open", lambda req, timeout: FakeResp({"unexpected": []}))
    r2 = client.get("/api/public-data/consumer-disputes?query=헬스")
    assert r2.status_code == 502 and r2.json()["error"] == "bad_response"


def test_public_data_rate_limit_returns_429_with_retry_after(client, monkeypatch):
    _configure(
        monkeypatch,
        consumer_agency_api_url=CA_URL,
        consumer_agency_key=SECRET_NTS,
        public_data_rate_limit_per_min=1,
    )
    monkeypatch.setattr(pd, "_open", lambda req, timeout: FakeResp({"data": [], "totalCount": 0}))
    assert client.get("/api/public-data/consumer-disputes?query=a").status_code == 200
    r = client.get("/api/public-data/consumer-disputes?query=b")
    assert r.status_code == 429 and r.json()["error"] == "rate_limited"
    assert int(r.headers["retry-after"]) >= 1


def test_consumer_disputes_query_length_validation(client, monkeypatch):
    _configure(monkeypatch, consumer_agency_api_url=CA_URL, consumer_agency_key=SECRET_NTS)
    r = client.get("/api/public-data/consumer-disputes?query=" + "가" * 81)
    assert r.status_code == 422


# ---------------- 카카오 로컬 ----------------


def test_kakao_local_search_contract_and_normalization(client, monkeypatch):
    _configure(monkeypatch, kakao_rest_api_key=SECRET_KAKAO, kakao_local_search_url=KAKAO_URL)
    seen = []

    def fake_open(req, timeout):
        seen.append(req)
        return FakeResp(
            {
                "meta": {"total_count": 2, "pageable_count": 2, "is_end": True},
                "documents": [
                    {
                        "id": "26338954",
                        "place_name": "A필라테스 연남점",
                        "category_name": "스포츠,레저 > 헬스,피트니스",
                        "category_group_code": "",
                        "phone": "02-0000-0000",
                        "address_name": "서울 마포구 연남동 1",
                        "road_address_name": "서울 마포구 동교로 1",
                        "place_url": "http://place.map.kakao.com/26338954",
                        "x": "126.925",
                        "y": "37.562",
                        "distance": "150",
                    }
                ],
            }
        )

    monkeypatch.setattr(pd, "_open", fake_open)
    r = client.get(
        "/api/public-data/local/search?query=필라테스&size=5&x=126.9&y=37.5&radius=2000"
        "&category_group_code=SC"
    )
    assert r.status_code == 200, r.text
    body = r.json()
    item = body["items"][0]
    assert item["place_id"] == "26338954" and item["name"] == "A필라테스 연남점"
    assert item["road_address"] == "서울 마포구 동교로 1" and item["distance"] == "150"
    assert body["total_count"] == 2 and body["is_end"] is True
    req = seen[0]
    assert req.get_header("Authorization") == f"KakaoAK {SECRET_KAKAO}"
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(req.full_url).query)
    assert q["query"] == ["필라테스"] and q["size"] == ["5"]
    assert q["x"] == ["126.9"] and q["y"] == ["37.5"] and q["radius"] == ["2000"]
    assert q["category_group_code"] == ["SC"]
    assert SECRET_KAKAO not in r.text
    prov = body["provenance"]
    assert prov["source_name"] == "카카오 로컬 키워드 장소 검색"
    assert prov["endpoint"] == KAKAO_URL and "serviceKey" not in prov["endpoint"]
    assert SECRET_KAKAO not in json.dumps(prov)


def test_kakao_validation_and_upstream_errors(client, monkeypatch):
    _configure(monkeypatch, kakao_rest_api_key=SECRET_KAKAO, kakao_local_search_url=KAKAO_URL)
    assert client.get("/api/public-data/local/search?query=x&x=126").status_code == 422
    assert client.get("/api/public-data/local/search?query=x&radius=30000").status_code == 422
    assert client.get("/api/public-data/local/search?query=x&x=a&y=b").status_code == 422

    def boom(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 503, "down", {}, None)

    monkeypatch.setattr(pd, "_open", boom)
    r = client.get("/api/public-data/local/search?query=필라테스")
    assert r.status_code == 502 and r.json()["error"] == "upstream_error"
    assert SECRET_KAKAO not in r.text


def test_kakao_search_is_always_live_and_never_cached(client, monkeypatch):
    # 카카오 운영정책: 로컬 API는 실시간 호출만 허용. TTL 설정이 있어도 결과를 남기지 않는다.
    _configure(
        monkeypatch,
        kakao_rest_api_key=SECRET_KAKAO,
        kakao_local_search_url=KAKAO_URL,
        public_data_cache_ttl_s=300,
    )
    calls = []
    monkeypatch.setattr(
        pd,
        "_open",
        lambda req, timeout: (calls.append(req), FakeResp({"meta": {}, "documents": []}))[1],
    )
    for _ in range(2):
        r = client.get("/api/public-data/local/search?query=요가")
        assert r.status_code == 200 and r.json()["provenance"]["cached"] is False
    assert len(calls) == 2
    status = client.get("/api/public-data/status").json()
    assert status["cache"]["entries"] == 0
    assert {s["source"]: s["cache_ttl_s"] for s in status["sources"]}["kakao_local"] == 0


@pytest.mark.parametrize(
    ("upstream", "payload", "status", "code", "hint"),
    [
        (
            400,
            {"code": -10, "msg": "API limit has been exceeded."},
            429,
            "upstream_rate_limited",
            "사용량",
        ),
        (400, {"errorType": "MissingParameter"}, 422, "upstream_rejected", "거절"),
        (403, {"errorType": "NotAuthorizedError"}, 502, "upstream_auth_failed", "카카오맵"),
        (401, {"errorType": "AccessDeniedError"}, 502, "upstream_auth_failed", "키"),
    ],
)
def test_kakao_quota_and_activation_errors(
    client, monkeypatch, upstream, payload, status, code, hint
):
    _configure(monkeypatch, kakao_rest_api_key=SECRET_KAKAO, kakao_local_search_url=KAKAO_URL)

    def boom(req, timeout):
        fp = io.BytesIO(json.dumps(payload).encode())
        raise urllib.error.HTTPError(req.full_url, upstream, "err", {}, fp)

    monkeypatch.setattr(pd, "_open", boom)
    r = client.get("/api/public-data/local/search?query=요가")
    assert r.status_code == status and r.json()["error"] == code
    assert hint in r.json()["detail"] and SECRET_KAKAO not in r.text


# ---------------- 국세청 ----------------


def test_nts_lookup_contract_and_provenance(client, monkeypatch):
    _configure(monkeypatch, nts_service_key=SECRET_NTS)
    seen = []

    def fake_open(req, timeout):
        seen.append(req)
        body = json.loads(req.data.decode())
        assert body == {"b_no": ["0000000002"]}
        return FakeResp(
            {
                "status_code": "OK",
                "data": [
                    {
                        "b_no": "0000000002",
                        "b_stt": "폐업자",
                        "b_stt_cd": "03",
                        "end_dt": "20261210",
                    }
                ],
            }
        )

    monkeypatch.setattr(pd, "_open", fake_open)
    r = client.post("/api/public-data/bizstatus/lookup", json={"biz_reg_no": "000-00-00002"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["biz_reg_no"] == "0000000002"
    assert body["lookup"]["status"] == "closed" and body["lookup"]["closed_on"] == "2026-12-10"
    assert body["lookup"]["source"] == "nts"
    assert body["provenance"]["endpoint"].startswith(
        "https://api.odcloud.kr/api/nts-businessman/v1/status"
    )
    assert "serviceKey" not in body["provenance"]["endpoint"]
    assert SECRET_NTS not in r.text
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(seen[0].full_url).query)
    assert q["serviceKey"] == [SECRET_NTS] and q["returnType"] == ["JSON"]

    # 잘못된 사업자번호
    bad = client.post("/api/public-data/bizstatus/lookup", json={"biz_reg_no": "12345"})
    assert bad.status_code == 422 and bad.json()["error"] == "invalid_biz_reg_no"


def test_nts_lookup_auth_error_is_mapped_without_key(client, monkeypatch):
    _configure(monkeypatch, nts_service_key=SECRET_NTS)

    def forbidden(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)

    monkeypatch.setattr(pd, "_open", forbidden)
    r = client.post("/api/public-data/bizstatus/lookup", json={"biz_reg_no": "000-00-00001"})
    assert r.status_code == 502 and r.json()["error"] == "upstream_auth_failed"
    assert SECRET_NTS not in r.text


def test_bizstatus_scan_marks_fake_provider_as_not_live(client):
    out = client.post("/api/bizstatus/scan", json={"as_of": "2026-12-18"}).json()
    assert out["provider_source"] == "fake"
    assert out["live_lookup"] is False
