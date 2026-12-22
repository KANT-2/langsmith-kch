"""무료 로컬 음성 어댑터 2차 (F01): Silero VAD · OpenVoice 동의 게이트 · 모델 캐시 · 설치 스크립트.

패키지가 설치되지 않은 이 환경에서는 가짜 모듈로 경로만 검증한다(실제 모델 실행 아님).
"""

import json
import sys
import types

import pytest

from app.voice import adapters as ad
from app.voice import audio, vad
from app.voice.provider import VoiceProviderError


def _wav(seconds: float = 0.3) -> bytes:
    return audio.stub_payload("테스트", seconds=seconds)


def test_adapter_catalog_reports_license_range_and_availability():
    cat = {x["name"]: x for x in ad.adapter_catalog()}
    assert set(cat) == {"faster-whisper", "melotts-kr", "openvoice-v2", "silero-vad"}
    assert cat["faster-whisper"]["license"] == "MIT" and cat["faster-whisper"]["kind"] == "stt"
    assert cat["melotts-kr"]["kind"] == "tts"
    ov = cat["openvoice-v2"]
    assert ov["kind"] == "voice_conversion" and ov["candidate"] is True
    assert ov["available"] is False  # 동의 음성·체크포인트 없이는 절대 켜지지 않는다
    assert "consent" in ov["reason"] or "not_connected" in ov["reason"]
    sv = cat["silero-vad"]
    assert sv["kind"] == "vad" and sv["license"] == "MIT"
    assert "VAD" in sv["range"] and "전사" in sv["range"]


def test_model_cache_dir_env_and_platform(monkeypatch, tmp_path):
    monkeypatch.setenv("VOICE_MODEL_CACHE", str(tmp_path / "vcm"))
    assert ad.model_cache_dir() == tmp_path / "vcm"
    monkeypatch.delenv("VOICE_MODEL_CACHE", raising=False)
    d = ad.model_cache_dir()
    assert d.name in ("ttedon-voice", "ttedon_voice")


def test_faster_whisper_uses_cache_dir_and_reports_download_root(monkeypatch, tmp_path):
    seen = {}

    class FakeWhisper:
        def __init__(self, model, *, device, compute_type, download_root):
            seen.update(
                model=model, device=device, compute_type=compute_type, download_root=download_root
            )

        def transcribe(self, audio, language, vad_filter, beam_size):
            return [], types.SimpleNamespace(duration=0.0)

    monkeypatch.setitem(
        sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeWhisper)
    )
    monkeypatch.setenv("VOICE_MODEL_CACHE", str(tmp_path / "cache"))
    a = ad.FasterWhisperAdapter(model="base", device="cpu", compute_type="int8")
    a._whisper()
    assert seen["model"] == "base" and seen["download_root"] == str(tmp_path / "cache" / "whisper")


def test_silero_vad_adapter_and_auto_backend(monkeypatch):
    calls = {}

    class FakeModel:
        def __call__(self, tensor, sr):
            calls["sr"], calls["n"] = sr, len(tensor)
            return types.SimpleNamespace(item=lambda: 0.87)

    fake_silero = types.ModuleType("silero_vad")
    fake_silero.load_silero_vad = lambda: FakeModel()
    fake_torch = types.ModuleType("torch")
    fake_torch.float32 = "f32"
    fake_torch.tensor = lambda xs, dtype=None: list(xs)
    monkeypatch.setitem(sys.modules, "silero_vad", fake_silero)
    monkeypatch.setitem(sys.modules, "torch", fake_torch)

    a = ad.SileroVadAdapter(threshold=0.5)
    assert a.is_speech(_wav(0.3)) is True
    assert calls["sr"] == 16000 and calls["n"] > 0
    a2 = ad.SileroVadAdapter(threshold=0.95)
    assert a2.is_speech(_wav(0.3)) is False

    out = vad.analyze_auto(_wav(0.3))
    assert out.backend == "silero_vad" and out.speech is True
    assert out.speech_probability == pytest.approx(0.87)


def test_vad_falls_back_to_energy_when_silero_missing_or_broken(monkeypatch):
    monkeypatch.delitem(sys.modules, "silero_vad", raising=False)
    monkeypatch.delenv("VOICE_VAD_BACKEND", raising=False)
    # silero-vad를 실제로 선택 설치한 환경에서도 '미설치' 분기를 검증하도록 설치 판정을 끈다
    monkeypatch.setattr(ad.SileroVadAdapter, "is_installed", classmethod(lambda cls: False))
    out = vad.analyze_auto(_wav(0.3))
    assert out.backend == "energy_rms" and out.speech_probability is None
    monkeypatch.setattr(ad.SileroVadAdapter, "is_installed", classmethod(lambda cls: True))

    fake_silero = types.ModuleType("silero_vad")
    fake_silero.load_silero_vad = lambda: (_ for _ in ()).throw(RuntimeError("model missing"))
    fake_torch = types.ModuleType("torch")
    fake_torch.float32 = "f32"
    fake_torch.tensor = lambda xs, dtype=None: list(xs)
    monkeypatch.setitem(sys.modules, "silero_vad", fake_silero)
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    out = vad.analyze_auto(_wav(0.3))
    assert out.backend == "energy_rms"  # 실패를 성공으로 표시하지 않고 음량 VAD로 내려간다


def test_openvoice_requires_consent_and_checkpoints(monkeypatch, tmp_path):
    ckpt = tmp_path / "ckpt"
    ckpt.mkdir()
    (ckpt / "config.json").write_text("{}")
    monkeypatch.setenv("VOICE_OPENVOICE_CHECKPOINTS", str(ckpt))
    monkeypatch.delenv("VOICE_OPENVOICE_REFERENCE", raising=False)

    ov = ad.OpenVoiceAdapter()
    with pytest.raises(VoiceProviderError) as e1:
        ov.convert(b"RIFF", reference_voice=b"RIFF", consent_record=None)
    assert e1.value.code == "tts_adapter_unavailable"  # openvoice 패키지 없음

    converted = {}

    class FakeConverter:
        def __init__(self, config, device):
            converted["config"] = config

        def load_ckpt(self, path):
            converted["ckpt"] = path

        def convert(self, *, audio_src_path, src_se, tgt_se, output_path):
            converted["tgt"] = tgt_se
            open(output_path, "wb").write(b"RIFFconverted")

    fake_openvoice = types.ModuleType("openvoice")
    fake_api = types.ModuleType("openvoice.api")
    fake_api.ToneColorConverter = FakeConverter
    fake_se = types.ModuleType("openvoice.se_extractor")
    fake_se.get_se = lambda path, conv, vad=True: ("SE", "audio")
    fake_torch = types.ModuleType("torch")
    fake_torch.load = lambda path, map_location=None: "SRC_SE"
    monkeypatch.setitem(sys.modules, "openvoice", fake_openvoice)
    monkeypatch.setitem(sys.modules, "openvoice.api", fake_api)
    monkeypatch.setitem(sys.modules, "openvoice.se_extractor", fake_se)
    monkeypatch.setitem(sys.modules, "torch", fake_torch)

    with pytest.raises(VoiceProviderError) as e2:
        ov.convert(b"RIFF", reference_voice=b"RIFF", consent_record={"consent": False})
    assert e2.value.code == "voice_consent_required"
    with pytest.raises(VoiceProviderError) as e3:
        ov.convert(
            b"RIFF",
            reference_voice=None,
            consent_record={"consent": True, "source": "self_recorded", "reference": "me.wav"},
        )
    assert e3.value.code == "voice_consent_required"

    out = ov.convert(
        b"RIFF",
        reference_voice=b"RIFF",
        consent_record={"consent": True, "source": "self_recorded", "reference": "me.wav"},
    )
    assert out == b"RIFFconverted"
    assert converted["tgt"] == "SE" and converted["ckpt"].endswith("checkpoint.pth")


def test_openvoice_status_only_available_with_consent_sidecar(monkeypatch, tmp_path):
    ckpt = tmp_path / "ckpt"
    ckpt.mkdir()
    ref = tmp_path / "char.wav"
    ref.write_bytes(b"RIFF")
    monkeypatch.setenv("VOICE_OPENVOICE_CHECKPOINTS", str(ckpt))
    monkeypatch.setenv("VOICE_OPENVOICE_REFERENCE", str(ref))
    monkeypatch.setitem(sys.modules, "openvoice", types.ModuleType("openvoice"))

    st = ad.OpenVoiceAdapter.status()
    assert st.installed is True and st.available is False
    assert "consent_required" in st.reason

    (tmp_path / "char.wav.consent.json").write_text(
        json.dumps({"consent": True, "source": "self_recorded", "reference": "char.wav"})
    )
    st2 = ad.OpenVoiceAdapter.status()
    assert st2.available is True and st2.reason.startswith("ready")


def test_voice_local_setup_status_and_commands(monkeypatch, capsys, tmp_path):
    import scripts.voice_local_setup as setup

    monkeypatch.setattr(setup, "_installed", lambda name: name in ("faster_whisper",))
    st = setup.collect_status(tmp_path)
    assert st["core_ready"] is False and st["missing_core"] == ["melo"]
    assert st["dirs"]["whisper"] == str(tmp_path / "whisper")
    assert "python" in st["platform"]
    ps = "\n".join(setup.install_commands("powershell"))
    assert "uv pip install -r requirements-voice-local.txt" in ps
    assert "VOICE_MODEL_CACHE" in ps and "voice_local_check.py" in ps
    bs = "\n".join(setup.install_commands("bash"))
    assert "export VOICE_MODEL_CACHE" in bs

    # 핵심 패키지가 없으면 --check·--download 모두 종료 코드 2 (가짜 성공 없음)
    assert setup.main(["--check", "--cache-dir", str(tmp_path)]) == 2
    capsys.readouterr()
    assert setup.main(["--download", "--cache-dir", str(tmp_path), "--json"]) == 2
    out = json.loads(capsys.readouterr().out)
    assert out["downloaded"] == [] and "없어" in out["note"]
    # PowerShell 스크립트와 requirements에 선택 설치 항목이 있다
    root = setup.PROJECT_BACKEND
    assert (root / "scripts" / "voice_local_setup.ps1").exists()
    req = (root / "requirements-voice-local.txt").read_text(encoding="utf-8")
    assert "faster-whisper" in req and "MeloTTS" in req and "silero-vad" in req


def test_voice_local_setup_download_records_real_results_and_manifest(monkeypatch, tmp_path):
    import scripts.voice_local_setup as setup

    monkeypatch.setattr(setup, "_installed", lambda name: name in ("faster_whisper", "melo"))
    res = setup.download_models(
        tmp_path,
        load_whisper=lambda model, root: None,
        load_melo=lambda root: None,
    )
    by = {r["name"]: r for r in res}
    assert by["faster-whisper"]["ok"] is True and by["melotts-kr"]["ok"] is True
    assert by["silero-vad"]["ok"] is False and by["silero-vad"].get("skipped") == "optional"
    assert (tmp_path / "whisper").is_dir() and (tmp_path / "melo").is_dir()

    def failing_load(model, root):
        raise OSError("blocked")

    res2 = setup.download_models(tmp_path, load_whisper=failing_load, load_melo=lambda r: None)
    by2 = {r["name"]: r for r in res2}
    assert by2["faster-whisper"]["ok"] is False and by2["faster-whisper"]["error"] == "OSError"

    monkeypatch.setattr(setup, "download_models", lambda cache, stt_model="small": res)
    code = setup.main(["--download", "--cache-dir", str(tmp_path), "--json"])
    assert code == 0
    manifest = tmp_path / "voice_setup_manifest.json"
    assert manifest.exists() and json.loads(manifest.read_text())["downloaded"][0]["ok"] is True


def test_silero_vad_passes_fixed_32ms_chunks_and_resets_state(monkeypatch):
    """실제 silero-vad는 16kHz 512샘플 창만 받는다.

    통째로 넣으면 ValueError가 나고 늘 음량 VAD로 대체됐다(실측).
    """
    calls = {"lens": [], "resets": 0}

    class FakeModel:
        def reset_states(self):
            calls["resets"] += 1

        def __call__(self, tensor, sr):
            calls["lens"].append(len(tensor))
            return types.SimpleNamespace(item=lambda: 0.9 if len(calls["lens"]) > 1 else 0.1)

    fake_silero = types.ModuleType("silero_vad")
    fake_silero.load_silero_vad = lambda: FakeModel()
    fake_torch = types.ModuleType("torch")
    fake_torch.float32 = "f32"
    fake_torch.tensor = lambda xs, dtype=None: list(xs)
    monkeypatch.setitem(sys.modules, "silero_vad", fake_silero)
    monkeypatch.setitem(sys.modules, "torch", fake_torch)

    prob = ad.SileroVadAdapter().speech_probability(_wav(0.1))
    assert calls["resets"] == 1 and len(calls["lens"]) >= 2
    assert set(calls["lens"]) == {512}  # 마지막 자투리도 0으로 채워 512
    assert prob == pytest.approx(0.9)  # 창 중 최댓값(어느 창에든 발화가 있으면 발화)


def test_melo_tts_speed_follows_style_instruction_not_voice_id(monkeypatch):
    from app.voice import preferences as vprefs

    speeds: list[float] = []

    class FakeTTS:
        def __init__(self, language, device):
            assert language == "KR"
            self.hps = types.SimpleNamespace(data=types.SimpleNamespace(spk2id={"KR": 0}))

        def tts_to_file(self, text, speaker, path, speed):
            speeds.append(speed)
            open(path, "wb").write(b"RIFFfake")

    melo = types.ModuleType("melo")
    melo.api = types.SimpleNamespace(TTS=FakeTTS)
    monkeypatch.setitem(sys.modules, "melo", melo)
    monkeypatch.setitem(sys.modules, "melo.api", melo.api)
    monkeypatch.setattr(ad.MeloTTSAdapter, "is_installed", classmethod(lambda cls: True))

    a = ad.MeloTTSAdapter(device="cpu", speed=1.0)
    a.synthesize("안녕하세요", voice="alloy", instructions=vprefs.STYLES["careful"])
    a.synthesize("안녕하세요", voice="alloy", instructions=vprefs.STYLES["bright"])
    a.synthesize("안녕하세요", voice="calm")  # 기존 호출 관례(voice에 style 키)도 유지
    a.synthesize("안녕하세요", voice="alloy")  # 말하기 방식 없음 → 기본 속도
    assert speeds == [
        ad.LOCAL_SPEEDS["careful"],
        ad.LOCAL_SPEEDS["bright"],
        ad.LOCAL_SPEEDS["calm"],
        1.0,
    ]
