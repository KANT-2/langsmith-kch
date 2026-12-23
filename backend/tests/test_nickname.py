"""부를 이름에 욕설·성적·정치 표현을 못 쓰게 막는다. 평범한 이름은 막지 않는다."""

import pytest

from app.personal.nickname import check_name, is_blocked

BAD = (
    "시발 씨.발 시1발 ㅅㅣㅂㅏㄹ ㅅㅂ ㅂ_ㅅ 병★신 개새끼 존나 F.U.C.K "
    "sh1t 섹스 섹~스 s3x SEX SexyGuy ＳＥＸ 야동매니아 p0rn 왕자지 자지왕 "
    "19금 변태 강간 조건만남 anal 꼴린다 🍆 찢재명 문재앙 윤두창 "
    "노무노무 국민의힘 민주당 좌파 우파 빨갱이 일베 일베충 개딸 "
    "탄핵 나치"
).split() + ["19 금", "문 재 앙", "f u c k", "나는 나치", "이재명 병신"]
OK = (
    "민지 지수 하린 공지영 안성기 김보지민 울보지민 남자지훈 "
    "미니미 마이애미 건강간식 하나치과 마음경영 제일베이커리 "
    "세개딸기 개발기획 피아노콘서트 애널리스트 노무사김 "
    "가야동주민 시발점 다시발레 새끼고양이 무지개새 조국영 "
    "메갈로돈 스우파팬 정의당당 Essex Sussex Hancock grape "
    "Kinoshita trumpet Dick 민지19 7공주 A1 돈나 ㅋㅋ ㅎㅎ 떼돈 운지 "
    "새누리 성기훈"
).split()
# 정치인과 이름이 같은 분도 자기 이름을 쓸 수 있어야 한다
OK += "이재명 윤석열 문재인 박근혜 노무현 한동훈 이준석 안철수 김정은 조국 이승만 Trump".split()


@pytest.mark.parametrize("name", BAD)
def test_blocked(name):
    assert is_blocked(name)
    with pytest.raises(ValueError, match="다른 이름"):
        check_name(name)


@pytest.mark.parametrize("name", OK)
def test_ordinary_names_pass(name):
    assert check_name(name) == name


@pytest.mark.parametrize("name", ["섹~스", "찢재명", "시1발"])
def test_both_save_paths_reject_and_keep_old_name(client, name):
    assert (
        client.patch(
            "/api/profile", json={"display_name": "민지", "expected_version": 0}
        ).status_code
        == 200
    )
    for path in ("/api/profile", "/api/personal/profile"):
        r = client.patch(path, json={"display_name": name, "expected_version": 1})
        assert r.status_code == 422 and r.json()["error"] == "invalid_name"
        assert name not in r.text  # 걸린 말을 되돌려 말하지 않는다
        assert client.get("/api/profile").json()["display_name"] == "민지"
