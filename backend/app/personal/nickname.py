"""부를 이름(닉네임) 검사. 욕설·성적 표현·정치 비하 표현을 막는다.

- 이름을 저장하는 두 길(/api/profile, /api/personal/profile)이 모두 이 검사를 쓴다
- 띄어쓰기·기호·숫자를 끼워 넣거나(시.1발) 자모를 풀거나(ㅅㅣㅂㅏㄹ) 숫자로 바꿔 쓴 말(s3x)도 본다
- 평범한 이름이 걸리지 않게, 다른 말에 우연히 섞이는 낱말은 앞뒤를 보거나
  전체가 같을 때만 막는다 (미니미·울보지민·건강간식·하나치과·마이애미는 통과)
- 목록에 없는 새 표현은 막지 못한다. 어떤 말이 걸렸는지는 응답·기록에 남기지 않는다
"""

from __future__ import annotations

import re
import unicodedata

MAX_NAME = 20
BLOCKED = "이름으로 쓸 수 없는 말이 있어요. 다른 이름을 알려 주세요"

# 검사 전에 지우는 멀쩡한 말
_OK = re.compile("유니섹스|unisex|땅따먹기|곱씹|가야동|스우파|메갈로")

# 어디에 들어 있어도 막는 말
_ANY = {
    "욕설": (
        r"(?<!다)시발(?!점|역|택시)|씨발|씨바|씨벌|쉬발|쓰발|시팔|씨팔|쌍년|쌍놈|썅|씹|병신|븅신|(?<![지날])개새"
        r"|개색[기끼]|새끼(?!손|발가락|고양|강아지|오리|곰|돼지|사자|호랑|토끼|양)|좆|존나|지랄|미친[놈년]"
        r"|니애미|느금|엠창|호로자식|시바ㄹ|ㅅㅂ|ㅆㅂ|ㅂㅅ|ㅄ|ㅈㄹ|ㅆㄴ|ㅈ같"
        r"|fuck|shit(?!a)|bitch|asshole|nigg[ae]"
    ),
    "성적": (
        r"섹스|쎅스|섹쓰|섹파|야동|야설|야애니|포르노|(?:자지|보지)(?=$|[야왕킹털맨님])|잠지|딸딸이|(?<!건)강간"
        r"|성폭행|성매매|성노예|조건만남|원나잇|오르가즘|질싸|질내사정|따먹|페니스|딜도|콘돔|젖탱|빨통|꼴[려린]"
        r"|몸캠|변태|로리콘|쇼타콘|사까시|육변기|매춘|창녀|창놈|근친|(?<!es)(?<!us)(?<!le)sex(?!ton)|porn|penis"
        r"|vagina|dildo|hentai|pussy|blowjob|boobs|onlyfans"
    ),
    # 정치인 이름은 막지 않는다(같은 이름인 분이 있다). 비하하는 별명과 정당·진영 표현만 막는다
    "정치": (
        r"찢재명|찢명|이죄명|문재앙|문죄인|윤두창|굥석열|쥐박이|쥐명박|닭근혜|닭그네|닥그네|놈현|놈무현|뇌물현"
        r"|노무노무|슨상님|전대갈|홍발정|한뚜껑|개건희|히틀러|네오나치|민주당(?!근)|국민의힘|국힘|개혁신당"
        r"|조국혁신|정의당(?!당)|진보당|공산당|자유한국당|좌파|우파|좌빨|빨갱이|수꼴|종북|주사파|대깨|개딸(?!기)"
        r"|태극기부대|윤어게인|일베(?!이)|일간베스트|메갈|워마드|탄핵|계엄|부정선거|토착왜구|친일파|멸공"
        r"|hitler|naziparty"
    ),
}
# 다른 말에 우연히 섞이기 쉬워서, 이름 전체나 띄어 쓴 한 마디가 이것일 때만 막는 말
_WHOLE = (
    "니미 걸레 발기 자위 자위왕 음경 후장 슴가 유두 애널 성기 노콘 찢 간철수 나치 홍어 이기야 굥 "
    "anal cock cum xxx rape nude nudes milf nazi fck fuk"
).split()
_RAW = re.compile(r"(?:19|18)금|십구금|r-?18|🖕|🍆|🍑", re.IGNORECASE)
_LEET = str.maketrans("013457@$!", "oieastasi")


def _fold(text: str) -> str:
    # NFKC가 낱자(ㅅㅣ)를 글자(시)로 합친다. 목록도 같은 방법으로 바꿔 비교한다
    return unicodedata.normalize("NFKC", text).casefold()


def _letters(text: str) -> str:
    return "".join(ch for ch in text if ch.isalpha())


_PATTERN = re.compile(_fold("|".join(_ANY.values())))
_WORDS = {_fold(w) for w in _WHOLE}


def is_blocked(name: str) -> bool:
    folded = _fold(name)
    if _RAW.search(re.sub(r"\s", "", folded)):
        return True
    for text in (folded, folded.translate(_LEET)):
        joined = _letters(text)
        if joined in _WORDS or _PATTERN.search(_OK.sub(" ", joined)):
            return True
        if any(_letters(part) in _WORDS for part in text.split()):
            return True
    return False


def check_name(raw: str) -> str:
    """앞뒤 공백을 뺀 이름. 쓸 수 없으면 ValueError(화면에 보여 줄 이유)."""
    name = unicodedata.normalize("NFC", raw).strip()
    if not 1 <= len(name) <= MAX_NAME:
        raise ValueError(f"이름은 1~{MAX_NAME}자로 적어 주세요")
    if any(unicodedata.category(ch) in ("Cc", "Cf") for ch in name):
        raise ValueError("이름에 쓸 수 없는 문자가 있어요")
    if is_blocked(name):
        raise ValueError(BLOCKED)
    return name
