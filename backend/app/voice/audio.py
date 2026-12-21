"""음성 파일 검증과 길이 추정 (Wave 4 / 07).

- 확장자·MIME·크기·매직 바이트(실제 형식)를 모두 본다
- 허용: wav · mp3 · m4a · webm · ogg. 원본 파일은 저장하지 않는다
"""

import struct
from typing import Any

EXT_TO_FAMILY = {
    ".wav": "wav",
    ".mp3": "mp3",
    ".m4a": "m4a",
    ".webm": "webm",
    ".ogg": "ogg",
}
FAMILY_TO_MIME = {
    "wav": "audio/wav",
    "mp3": "audio/mpeg",
    "m4a": "audio/mp4",
    "webm": "audio/webm",
    "ogg": "audio/ogg",
}
ALLOWED_MIME = {
    "wav": {"audio/wav", "audio/x-wav", "audio/wave", "audio/vnd.wave"},
    "mp3": {"audio/mpeg", "audio/mp3", "audio/x-mpeg", "audio/mpg"},
    "m4a": {"audio/mp4", "audio/x-m4a", "audio/m4a", "audio/mp4a-latm"},
    "webm": {"audio/webm", "video/webm"},
    "ogg": {"audio/ogg", "application/ogg", "audio/opus", "audio/vorbis"},
}


class AudioRejected(Exception):
    """의도한 업로드 거절 (HTTP 코드 + 화면 분기용 code + detail)."""

    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


def sniff_family(data: bytes) -> str | None:
    """파일 앞부분(매직 바이트)으로 실제 오디오 형식을 본다. 모르면 None."""
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "wav"
    if data[:4] == b"OggS":
        return "ogg"
    if data[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return "m4a"
    if data[:3] == b"ID3":
        return "mp3"
    # MPEG 오디오 프레임 동기 (11비트 1). ADTS AAC(0xFFF1)도 여기 걸리지만 확장자가 mp3일 때만
    # 통과하므로 다른 형식은 아래 확장자·매직 일치 검사에서 걸러진다
    if len(data) >= 2 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0:
        return "mp3"
    return None


def validate_upload(
    filename: str | None, content_type: str | None, data: bytes, max_bytes: int
) -> tuple[str, str, str]:
    """(정리된 filename, 대표 MIME, 형식 family). 안 되면 AudioRejected."""
    name = (filename or "").strip()
    ext = ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""
    ctype = (content_type or "").split(";")[0].strip().lower()
    if not data:
        raise AudioRejected(400, "empty_file", "빈 파일은 올릴 수 없어요")
    if len(data) > max_bytes:
        mb = max_bytes / (1024 * 1024)
        raise AudioRejected(
            413, "file_too_large", f"오디오는 {mb:g}MB 이하여야 해요 (받은 크기 {len(data)}바이트)"
        )
    if ext not in EXT_TO_FAMILY:
        raise AudioRejected(
            415, "unsupported_file_type", "wav·mp3·m4a·webm·ogg 오디오만 올릴 수 있어요"
        )
    family = EXT_TO_FAMILY[ext]
    if ctype and ctype != "application/octet-stream" and ctype not in ALLOWED_MIME[family]:
        raise AudioRejected(
            415, "unsupported_file_type", f"파일 형식이 확장자({ext})와 맞지 않아요"
        )
    sniffed = sniff_family(data)
    if sniffed is None or sniffed != family:
        raise AudioRejected(
            415, "audio_format_mismatch", f"파일 내용이 확장자({ext})의 오디오 형식과 맞지 않아요"
        )
    return name, FAMILY_TO_MIME[family], family


def wav_duration_s(data: bytes) -> float | None:
    """RIFF/WAVE 헤더에서 재생 길이(초)를 계산한다. 헤더가 이상하면 None."""
    try:
        if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
            return None
        pos = 12
        byte_rate = None
        data_size = None
        while pos + 8 <= len(data):
            chunk_id = data[pos : pos + 4]
            size = struct.unpack("<I", data[pos + 4 : pos + 8])[0]
            body = pos + 8
            if chunk_id == b"fmt " and body + 16 <= len(data):
                channels, sample_rate = struct.unpack("<HI", data[body + 2 : body + 8])
                bits = struct.unpack("<H", data[body + 14 : body + 16])[0]
                if channels and sample_rate and bits:
                    byte_rate = channels * sample_rate * (bits // 8)
            elif chunk_id == b"data":
                data_size = min(size, max(len(data) - body, 0))
                break
            pos = body + size + (size % 2)
        if byte_rate and data_size is not None:
            return round(data_size / byte_rate, 2)
    except (struct.error, ValueError):
        return None
    return None


def estimate_duration_s(data: bytes, family: str, transcript: str = "") -> float:
    """길이를 알 수 없으면 16kHz·16bit 모노 PCM 기준으로 어림한다 (정확도 표시용)."""
    if family == "wav":
        got = wav_duration_s(data)
        if got is not None:
            return got
    if transcript:
        return round(max(0.3, min(len(transcript) * 0.25, 600.0)), 2)
    return round(max(0.3, len(data) / 32000), 2)


def make_silence_wav(duration_s: float, sample_rate: int = 8000) -> bytes:
    """TTS 스텁이 돌려줄 짧은 무음 WAV (표준 라이브러리만)."""
    frames = int(sample_rate * max(0.05, min(duration_s, 3.0)))
    pcm = b"\x00\x00" * frames
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + len(pcm),
        b"WAVE",
        b"fmt ",
        16,
        1,  # PCM
        1,  # mono
        sample_rate,
        sample_rate * 2,
        2,
        16,
        b"data",
        len(pcm),
    )
    return header + pcm


def stub_payload(
    text: str, *, family: str = "wav", sample_rate: int = 8000, seconds: float = 0.5
) -> bytes:
    """테스트용 최소 오디오 바이트. 매직 헤더 뒤에 ``STUBTEXT:<문장>``을 붙인다."""
    marker = f"\nSTUBTEXT:{text}\n".encode()
    if family == "wav":
        base = make_silence_wav(seconds, sample_rate)
        return base + marker
    magic = {
        "mp3": b"ID3\x04\x00\x00\x00\x00\x00\x00",
        "m4a": b"\x00\x00\x00\x18ftypM4A \x00\x00\x00\x00M4A mp42isom",
        "webm": (
            b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\xf7\x81\x01\x42\xf2\x81\x04\x42\xf3\x81\x08"
        ),
        "ogg": b"OggS\x00\x02\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00",
    }[family]
    return magic + b"\x00" * 16 + marker


def describe_upload(filename: Any, content_type: Any, size: int, family: str) -> dict:
    return {
        "filename": str(filename or ""),
        "content_type": content_type,
        "size_bytes": size,
        "format": family,
    }
