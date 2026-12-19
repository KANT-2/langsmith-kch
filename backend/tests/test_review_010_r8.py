"""리뷰 010 재리뷰 8: 운영 종료 부인은 HOLD, '운영을 끝냅니다'는 종료."""

import pytest

from tests.test_flow import notice

CASES = [
    ("A필라테스 연남점 임시 휴업 후 12월 31일부로 폐업합니다.", "ACTION"),
    ("A필라테스 연남점 폐업 결정을 오늘부로 철회합니다.", "HOLD"),
    ("A필라테스 연남점 운영 종료는 사실과 다릅니다.", "HOLD"),
    ("A필라테스 연남점 운영 종료 소식은 잘못 알려진 내용입니다.", "HOLD"),
    ("A필라테스 연남점 센터 운영을 끝냅니다.", "ACTION"),
    ("A필라테스 연남점 12월 31일부로 영업을 끝마칩니다.", "ACTION"),
]


@pytest.mark.parametrize(("body", "decision"), CASES)
def test_review_010_round8(client, body, decision):
    case = notice(client, body=body)["case"]
    assert case["decision"] == decision, (body, case["reasons"], case["summary"])
    if decision == "HOLD":
        assert case["draft_ids"] == []
