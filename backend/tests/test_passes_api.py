"""이용권 등록·수정·사용량·문서 인식 (Wave 1 / 05)."""

import pytest

from app.main import app
from app.passes.ocr import ParsedDocument


def body(pass_id="pass-new", **over):
    data = {
        "pass_id": pass_id,
        "member": {"member_id": "me", "display_name": "나"},
        "business": {"business_id": "biz-b-gangnam", "name": "B필라테스", "branch": "강남점"},
        "contract": {
            "product_name": "20회 이용권",
            "total_sessions": 20,
            "price": 1_000_000,
            "signed_on": "2026-12-01",
        },
        "payment": {
            "method": "card_installment",
            "amount": 1_000_000,
            "paid_on": "2026-12-01",
            "installment": {"months": 3, "paid_count": 1, "next_billing_on": "2027-01-01"},
        },
        "usage": {"used_sessions": 2, "last_used_on": "2026-12-10"},
    }
    data.update(over)
    return data


def create(client, **kw):
    r = client.post("/api/passes", json=body(**kw))
    assert r.status_code == 201, r.text
    return r.json()


def test_create_and_get_pass(client):
    p = create(client)
    assert p["pass_id"] == "pass-new" and p["contract"]["version"] == 1
    got = client.get("/api/passes/pass-new")
    assert got.status_code == 200 and got.json() == p
    ids = {x["pass_id"] for x in client.get("/api/passes").json()}
    assert {"pass-a", "pass-new"} <= ids


def test_create_defaults_id_member_and_usage(client):
    r = client.post(
        "/api/passes",
        json={
            "business": {"name": "C요가"},
            "contract": {
                "product_name": "10회",
                "total_sessions": 10,
                "price": 500_000,
                "signed_on": "2026-12-02",
            },
            "payment": {
                "method": "bank_transfer",
                "amount": 500_000,
                "paid_on": "2026-12-02",
            },
        },
    )
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["pass_id"].startswith("pass-")
    assert p["member"]["member_id"] == "me" and p["usage"]["used_sessions"] == 0


def test_flat_form_accepted(client):
    r = client.post(
        "/api/passes",
        json={
            "pass_id": "pass-flat",
            "business_name": "D필라테스",
            "branch": "서초점",
            "product_name": "30회 이용권",
            "total_sessions": 30,
            "price": 1_500_000,
            "signed_on": "2026-12-03",
            "payment_method": "card_lump_sum",
            "payment_amount": 1_500_000,
            "paid_on": "2026-12-03",
            "used_sessions": 1,
        },
    )
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["business"]["name"] == "D필라테스" and p["business"]["branch"] == "서초점"
    assert p["payment"]["method"] == "card_lump_sum" and p["usage"]["used_sessions"] == 1


def test_duplicate_pass_id_409(client):
    create(client)
    r = client.post("/api/passes", json=body())
    assert r.status_code == 409 and r.json()["error"] == "pass_exists"


def test_invalid_create_422(client):
    bad = body(
        contract={"product_name": "x", "total_sessions": 0, "price": -1, "signed_on": "2026-12-01"}
    )
    assert client.post("/api/passes", json=bad).status_code == 422
    assert client.post("/api/passes", json=body(pass_id="bad id!")).status_code == 422


def test_patch_increments_version_and_stale_409(client):
    create(client)
    r = client.patch(
        "/api/passes/pass-new", json={"expected_version": 1, "contract": {"price": 1_200_000}}
    )
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["contract"]["version"] == 2
    assert p["contract"]["price"] == 1_200_000
    assert p["contract"]["product_name"] == "20회 이용권"  # 보낸 키만 바뀐다

    stale = client.patch(
        "/api/passes/pass-new", json={"expected_version": 1, "contract": {"price": 9}}
    )
    assert stale.status_code == 409
    assert stale.json()["error"] == "stale"
    assert stale.json()["current_version"] == 2
    assert stale.json()["latest"]["contract"]["price"] == 1_200_000
    assert client.get("/api/passes/pass-new").json()["contract"]["price"] == 1_200_000


def test_patch_payment_business_usage_and_flat_contract(client):
    create(client)
    r = client.patch(
        "/api/passes/pass-new",
        json={
            "expected_version": 1,
            "business": {"branch": "논현점"},
            "payment": {
                "method": "card_lump_sum",
                "installment": None,
                "card_label": "가상카드",
            },
            "usage": {"used_sessions": 5},
        },
    )
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["contract"]["version"] == 2
    assert p["business"]["branch"] == "논현점"
    assert p["payment"]["method"] == "card_lump_sum" and p["payment"]["installment"] is None
    assert p["usage"]["used_sessions"] == 5
    # 납작한 계약 필드도 같은 묶음으로 합쳐진다
    r2 = client.patch("/api/passes/pass-new", json={"expected_version": 2, "total_sessions": 25})
    assert r2.status_code == 200 and r2.json()["contract"]["total_sessions"] == 25
    assert r2.json()["contract"]["version"] == 3


def test_patch_invalid_or_not_found(client):
    create(client)
    assert (
        client.patch(
            "/api/passes/pass-new", json={"expected_version": 1, "contract": {"price": -5}}
        ).status_code
        == 422
    )
    assert (
        client.patch("/api/passes/pass-new", json={"expected_version": 1, "bogus": 1}).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/passes/pass-nope", json={"expected_version": 1, "contract": {"price": 5}}
        ).status_code
        == 404
    )
    # card_installment에는 installment가 필요
    assert (
        client.patch(
            "/api/passes/pass-new",
            json={
                "expected_version": 1,
                "payment": {"method": "card_installment", "installment": None},
            },
        ).status_code
        == 422
    )


def test_usage_delta_absolute_and_guard(client):
    create(client)
    r = client.post("/api/passes/pass-new/usage", json={"delta": 2, "on": "2026-12-11"})
    assert r.status_code == 200 and r.json()["usage"]["used_sessions"] == 4
    r = client.post("/api/passes/pass-new/usage", json={"sessions": 1, "on": "2026-12-12"})
    assert r.status_code == 200
    assert r.json()["usage"] == {"used_sessions": 5, "last_used_on": "2026-12-12"}
    # 지난 날짜를 뒤늦게 적으면 횟수만 늘고 마지막 이용일은 되돌아가지 않는다
    r = client.post("/api/passes/pass-new/usage", json={"sessions": 1, "on": "2026-12-05"})
    assert r.json()["usage"] == {"used_sessions": 6, "last_used_on": "2026-12-12"}
    r = client.post("/api/passes/pass-new/usage", json={"used_sessions": 7})
    assert r.status_code == 200 and r.json()["usage"]["used_sessions"] == 7
    # 빈 본문은 1회 사용
    r = client.post("/api/passes/pass-new/usage")
    assert r.status_code == 200 and r.json()["usage"]["used_sessions"] == 8

    under = client.post("/api/passes/pass-new/usage", json={"delta": -9})
    assert under.status_code == 422 and under.json()["error"] == "invalid_usage"
    over = client.post("/api/passes/pass-new/usage", json={"used_sessions": 21})
    assert over.status_code == 422 and over.json()["error"] == "invalid_usage"
    # 실패한 기록은 저장되지 않는다
    assert client.get("/api/passes/pass-new").json()["usage"]["used_sessions"] == 8
    # 사용량 기록은 계약 버전을 올리지 않는다 (PR #49 기한 키 중복 방지)
    assert client.get("/api/passes/pass-new").json()["contract"]["version"] == 1


def test_usage_unknown_count_needs_absolute(client):
    p = create(client)
    upd = client.patch(
        f"/api/passes/{p['pass_id']}",
        json={"expected_version": 1, "usage": {"used_sessions": None}},
    )
    assert upd.status_code == 200
    r = client.post(f"/api/passes/{p['pass_id']}/usage", json={"delta": 1})
    assert r.status_code == 422 and r.json()["error"] == "invalid_usage"
    r = client.post(f"/api/passes/{p['pass_id']}/usage", json={"used_sessions": 3})
    assert r.status_code == 200 and r.json()["usage"]["used_sessions"] == 3


RECEIPT = """B필라테스 이용 안내
업체명: E필라테스 강남점
사업자등록번호: 123-45-67890
상품명: 20회 이용권
총 횟수: 20회
계약 금액: 1,000,000원
계약일: 2026-12-01
결제방식: 카드 할부
결제 금액: 1,000,000원
결제일: 2026-12-01
할부 개월: 3개월
납부 횟수: 1회
다음 청구일: 2027-01-01
사용 횟수: 2회
""".encode()


def test_upload_stub_extracts_and_confirm_creates_pass(client):
    r = client.post(
        "/api/passes/intake/uploads",
        files={"file": ("receipt.pdf", RECEIPT, "application/pdf")},
    )
    assert r.status_code == 201, r.text
    intake = r.json()
    assert intake["parser"] == "rule" and intake["status"] == "draft"
    d = intake["draft"]
    assert d["business"] == {
        "name": "E필라테스",
        "branch": "강남점",
        "biz_reg_no": "123-45-67890",
    }
    assert d["contract"]["product_name"] == "20회 이용권"
    assert d["contract"]["total_sessions"] == 20 and d["contract"]["price"] == 1_000_000
    assert d["contract"]["signed_on"] == "2026-12-01"
    assert d["payment"]["method"] == "card_installment"
    assert d["payment"]["installment"] == {
        "months": 3,
        "paid_count": 1,
        "next_billing_on": "2027-01-01",
    }
    assert d["usage"]["used_sessions"] == 2
    assert intake["missing_fields"] == []
    assert intake["extracted"] == d

    confirmed = client.post(f"/api/passes/intake/{intake['intake_id']}/confirm")
    assert confirmed.status_code == 201, confirmed.text
    p = confirmed.json()
    assert p["business"]["name"] == "E필라테스"
    assert p["contract"]["total_sessions"] == 20 and p["payment"]["installment"]["months"] == 3
    assert client.get(f"/api/passes/{p['pass_id']}").status_code == 200

    again = client.post(f"/api/passes/intake/{intake['intake_id']}/confirm")
    assert again.status_code == 200 and again.json()["pass_id"] == p["pass_id"]


def test_upload_validation_and_overrides(client):
    bad_ext = client.post(
        "/api/passes/intake/uploads", files={"file": ("a.exe", b"xx", "application/octet-stream")}
    )
    assert bad_ext.status_code == 415 and bad_ext.json()["error"] == "unsupported_file_type"
    mismatch = client.post(
        "/api/passes/intake/uploads", files={"file": ("a.png", b"xx", "image/jpeg")}
    )
    assert mismatch.status_code == 415
    empty = client.post("/api/passes/intake/uploads", files={"file": ("a.png", b"", "image/png")})
    assert empty.status_code == 400 and empty.json()["error"] == "empty_file"

    old = getattr(app.state, "max_upload_bytes", None)
    app.state.max_upload_bytes = 5
    try:
        big = client.post(
            "/api/passes/intake/uploads",
            files={"file": ("a.png", b"123456", "image/png")},
        )
        assert big.status_code == 413 and big.json()["error"] == "file_too_large"
    finally:
        if old is None:
            del app.state.max_upload_bytes
        else:
            app.state.max_upload_bytes = old

    # 비어 있는 초안은 그대로 확정하면 422, 고쳐 보내면 저장된다
    partial = "업체명: F필라테스\n".encode()
    up = client.post(
        "/api/passes/intake/uploads", files={"file": ("p.pdf", partial, "application/pdf")}
    )
    iid = up.json()["intake_id"]
    assert "contract.product_name" in up.json()["missing_fields"]
    missing = client.post(f"/api/passes/intake/{iid}/confirm")
    assert missing.status_code == 422 and missing.json()["error"] == "missing_fields"
    fixed = client.post(
        f"/api/passes/intake/{iid}/confirm",
        json={
            "contract": {
                "product_name": "5회권",
                "total_sessions": 5,
                "price": 100_000,
                "signed_on": "2026-12-05",
            },
            "payment": {"method": "cash", "amount": 100_000, "paid_on": "2026-12-05"},
        },
    )
    assert fixed.status_code == 201, fixed.text
    assert fixed.json()["business"]["name"] == "F필라테스"
    assert client.post("/api/passes/intake/nope/confirm").status_code == 404


def test_parser_is_pluggable(client):
    class FakeParser:
        def parse(self, data, content_type, filename):
            return ParsedDocument(
                text="fake",
                fields={"business": {"name": "가짜센터"}},
                parser="fake",
                warnings=["테스트"],
            )

    old = app.state.pass_parser
    app.state.pass_parser = FakeParser()
    try:
        r = client.post(
            "/api/passes/intake/uploads",
            files={"file": ("x.png", b"\x89PNG....", "image/png")},
        )
        assert r.status_code == 201
        assert r.json()["parser"] == "fake"
        assert r.json()["draft"] == {"business": {"name": "가짜센터"}}
        assert r.json()["warnings"] == ["테스트"]
    finally:
        app.state.pass_parser = old


@pytest.mark.parametrize("name", ["../secret.pdf", "photo.gif", "noext"])
def test_rejected_extensions(client, name):
    r = client.post("/api/passes/intake/uploads", files={"file": (name, b"abc", "image/png")})
    assert r.status_code == 415
