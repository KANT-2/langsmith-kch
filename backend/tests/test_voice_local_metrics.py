"""로컬 음성 자동 지표 (모델 없이 순수 함수 검증)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import voice_local_check as v  # noqa: E402


def test_cer_ignores_spaces_and_punctuation():
    assert v.cer("남은 금액은 162만 원이에요.", "남은금액은 162만원이에요") == 0.0
    assert v.cer("가나다라", "가나다마") == 0.25
    assert v.cer("", "") == 0.0


def test_key_numbers_must_match_exactly():
    ref = "남은 환불 금액은 162만 원이고, 환불 예정일은 2027년 1월 10일이에요."
    assert v.key_numbers_match(ref, "162만 원 2027년 1월 10일")["exact"]
    bad = v.key_numbers_match(ref, "126만 원 2027년 1월 10일")
    assert not bad["exact"] and bad["missing"] == ["162"]


def test_peak_memory_is_cross_platform():
    out = v.peak_memory_mb()
    assert out is None or out > 0
    assert "import resource\\n" not in Path(v.__file__).read_text().split("def peak_memory_mb")[0]
