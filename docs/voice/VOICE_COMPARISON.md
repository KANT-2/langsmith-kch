# 음성 3·4·5단계 — 구현 상태와 기술 비교 (2026-12-22 갱신, 브랜치 `feat/v15-voice-and-pdf`, #93 `c0101c6` 위)

> **0원 무료 배포 경로(2026-12-22 추가)**: HF 무료 계정은 CPU Basic Gradio Space를 만들 수 없고(PRO 유료)
> **ZeroGPU Gradio Space(무료, 최대 2개)** 만 가능하다 — 0원 Gradio 앱(`voice_server/gradio_app.py` + `hf_space/`),
> 무료 대체 TTS 6종 비교, `edge-tts` 실제 한국어 샘플 실측, 무료 배포 체크리스트는
> [FREE_0KRW_VOICE_ARCHITECTURE.md](FREE_0KRW_VOICE_ARCHITECTURE.md)에 정리했다.


> RC5 최종(2026-12-22, main `e4c99a3`): 음성 6종 연결 상태·모델 경로·무료 기본/폴백 정책·설치 명령은
> [VOICE_6_SETUP.md](VOICE_6_SETUP.md)에 정리했다. 기본 `VOICE_PROVIDER=auto`는 로컬 STT·TTS(faster-whisper+MeloTTS)가
> 설치돼 있으면 OpenAI 키 유무와 무관하게 로컬을 먼저 고르고, 없을 때만 OpenAI → stub로 내려간다.
> 화면은 서버 STT 502(2회 재시도 뒤)·503 → 브라우저 Web Speech, 서버 TTS 실패 → 브라우저 speechSynthesis → 글로 내려간다.
> 음성 대화 응답(`/api/agent/chat`·`/stream`)은 규칙 기반(`voice/assistant.py`)이라 GPT-6 Luna를 부르지 않는다.

학교 OpenAI 키로는 음성 모델(gpt-4o-mini-tts·gpt-4o-mini-transcribe·whisper-1·gpt-realtime)이 404여서, 기존 OpenAI Provider는 **그대로 두고** 무료 대안을 추가했어요. 이 작업 환경에서는 **실제 소리를 듣거나 실제 음성 모델을 돌린 적이 없어요**(브라우저 음성 엔진 없음, Hugging Face 차단). 아래 "실측"은 PM PC에서 채울 칸이에요.

## Provider 표

| Provider | STT | TTS | 어디서 도나 | 비용 | 개인정보 | 상태 (이 PR) |
|---|---|---|---|---|---|---|
| OpenAI (기존) | gpt-4o-mini-transcribe | gpt-4o-mini-tts | OpenAI 서버 | 유료 (서비스 하루 500회 한도) | 음성이 OpenAI로 전송 | 코드 유지. 학교 키 404 → 자동 대체. `VOICE_PROVIDER=auto`에서는 로컬 패키지가 설치돼 있으면 로컬을 먼저 쓴다 |
| 브라우저 Web Speech | `SpeechRecognition` | `speechSynthesis` | 사용자 브라우저 | 0원 | **STT는 브라우저 업체 서버(예: Chrome→Google)를 거칠 수 있음** — 설정 화면에 안내 | 구현·단위 테스트. 실제 소리 미청취 |
| 로컬 오픈소스 | faster-whisper (ko, CPU int8, VAD) | MeloTTS KR | 우리 서버/PC | 0원 (CPU·RAM) | 외부 전송 없음, 임시 wav 즉시 삭제 | 구현·Mock 테스트. 모델 실행 미검증 |
| whisper.cpp | ggml small/base | — | PC | 0원 | 외부 전송 없음 | 비교 후보(코드 미연결) |
| Silero VAD | 발화 구간 | — | 서버(선택 설치) | 0원 | — | 어댑터 구현(`voice/adapters.py` `SileroVadAdapter`). 설치 안 하면 음량 VAD로 자동 대체(`voice/vad.py` `analyze_auto`) |
| OpenVoice V2 | — | 목소리 변환 | PC | 0원 | — | **후보(기본 꺼짐)**: MIT 코드. 체크포인트 + `.consent.json`(자기 녹음·라이선스)이 있어야만 동작, 없으면 `voice_consent_required`·기본 미연결 |
| LiveKit OSS / WebSocket | 실시간 전송 | 실시간 전송 | 자체 서버 | 0원(자체 호스팅) | — | 비교만. LiveKit Cloud 가입 안 함 |

재생 순서(`frontend/lib/voice-play.ts`): 서버 TTS가 실제 오디오를 주면 재생 → 아니면(키 없음·404·대체) 브라우저 음성 → 둘 다 없으면 글로만. 자동 재생 없음(버튼을 눌렀을 때만), 음성으로 승인·발송·금전 이동 불가.

## 실행 명령 (PM PC)

```bash
# 1) 브라우저 음성: 별도 설치 없음. Chrome/Edge/Safari에서 설정 → '브라우저 음성'에서 한국어 목소리 선택
# 2) 로컬 오픈소스 (선택 설치, uv.lock·배포 이미지에는 넣지 않음)
cd backend
uv pip install -r requirements-voice-local.txt
uv run python scripts/voice_local_check.py --out ../docs/pm/runs/voice_local   # 폴더에 샘플 wav·CER·숫자 일치·지연·메모리 기록, 패키지 없으면 종료 코드 2
VOICE_PROVIDER=local uv run uvicorn app.main:app   # 또는 기본 auto(로컬 패키지가 있으면 자동으로 로컬) · 패키지 설치는 위 1)·2)
```

Pickle 같은 "켜 두면 말로 이어지는" 경험을 **목표로 한 UX**이며, 같은 기술을 쓴다고 주장하지 않아요.

## 비용·배포 비교

| 항목 | OpenAI | 브라우저 | 로컬(faster-whisper+MeloTTS) |
|---|---|---|---|
| 1회 비용 | 유료(분·문자 비례) | 0 | 0 |
| Render 무료 배포 | 가능(키 필요) | 가능(서버 무관) | 어려움 — small 모델+torch로 메모리 1GB 이상 예상(미측정), 무료 인스턴스 한도 초과 가능 |
| 한국어 품질 | 미측정(404) | 브라우저·OS 목소리에 따라 다름 | 미측정 |
| 지연 | 미측정 | 미측정 | 미측정 (`voice_local_check.py`로 측정) |
| 제출 권장 | 키 정상화 시 | **기본 대체** | 로컬 시연용 |

## V3-02 한국어 목소리 후보 비교 (실측 대기)
같은 대본: "안녕하세요, 떼돈이에요. 미리 낸 돈과 약속한 날짜, 제가 같이 챙길게요." (`app/voice/preferences.py` `PREVIEW_SCRIPT`)

| 후보 | 화면 이름 | 발음 | 억양 | 속도 | 캐릭터 적합 | 비용 |
|---|---|---|---|---|---|---|
| alloy | 떼돈 기본 | 미측정 | 미측정 | 미측정 | 미측정 | 같은 모델 단가 |
| coral | 포근한 | 미측정 | 미측정 | 미측정 | 미측정 | 〃 |
| sage | 차분한 | 미측정 | 미측정 | 미측정 | 미측정 | 〃 |
| nova | 밝은 | 미측정 | 미측정 | 미측정 | 미측정 | 〃 |

측정 방법: 키를 넣고 설정 → 목소리 → 각 "미리 듣기". 4개 모두 같은 TTS 모델이라 단가는 같고 문자 수에 비례해요. PM이 듣고 기본값을 정하면 `VOICE_TTS_VOICE`만 바꾸면 돼요.

## V5-07 연속 대화 기술 비교

| 기준 | 턴 기반 루프 (STT → Agent → TTS) | OpenAI Realtime |
|---|---|---|
| 한국어 품질 | STT·TTS 전용 모델, 답은 기존 Agent(근거·정책 그대로) | 음성-음성 모델이 직접 답함 → 기존 판단 정책·근거 검증을 거치지 않을 위험 |
| 응답 속도 | 발화 끝 감지(0.9초) + STT + Agent + TTS, 몇 초 | 수백 ms 수준(공식 설명 기준, 미측정) |
| 비용 | 기존 단가·기존 한도 그대로 | 오디오 토큰 단가가 높고 세션 시간 비례 — 별도 승인 필요 |
| 안정성 | HTTP 요청 단위, 실패하면 그 턴만 다시 | WebRTC/WebSocket 연결 유지·재연결 필요 |
| 도구 연동 | 기존 `/api/agent/chat` 읽기 도구·확인 카드 그대로 | 도구 호출을 다시 연결해야 함 |
| 보안 | 장기 키는 서버에만 | 브라우저에 짧은 세션 자격 증명 발급 서버가 필요 |

**선택: 제출 범위는 턴 기반 루프.** Realtime은 키·비용 승인 후 같은 화면(`VoiceConversation`)의 다른 엔진으로 붙이고, 연결이 끊기면 턴 기반으로 돌아오는 구조를 유지해요. Realtime용 서버 엔드포인트는 아직 만들지 않았어요(미구현).

## F01~F06 이번 작업으로 추가한 것 (2026-12-22 · `feat/v15-voice-and-pdf`)

- **F01 무료 실행 환경**: `voice/adapters.py`에 faster-whisper(캐시 경로 `download_root`) · MeloTTS · OpenVoice V2(동의 게이트) · Silero VAD 어댑터. `scripts/voice_local_setup.py`(+ `voice_local_setup.ps1`/`.sh`)로 설치 확인·모델 다운로드·캐시(`VOICE_MODEL_CACHE`) 준비, Windows 조건(짧은 경로·git for Windows·ExecutionPolicy) 안내. 패키지가 없으면 종료 코드 2로 끝나고 가짜 성공을 만들지 않는다. `requirements-voice-local.txt`에 라이선스(MIT)와 선택 항목 명시. 브라우저 Web Speech fallback은 기존 `lib/voice-play.ts`·`voice/capabilities.py` 그대로.
- **F02 캐릭터 음성**: 목소리 4종·말하기 방식 4종, 미리 듣기 연타 시 이전 응답 무시(`voice-settings.tsx` `previewSeq`, `lib/voice-play.ts` 세대 번호 `seq`), 재생은 버튼을 눌렀을 때만. 민감 금전 정보 읽기 제어는 `voice/privacy.py` `filter_for_speech`(summary: 금액→"금액", 이름→"고객님", 연락처 마스킹)로 브리핑·능동 안내·**스트리밍 채팅** 모두에 적용.
- **F03 연속 대화**: 부분 인식 = 브라우저 interim 표시 + 서버 모드 `POST /api/voice/transcribe/partial`(로컬 STT일 때만, PCM→WAV 0.7초 간격), VAD로 발화 시작/끝, 끼어들기 시 `interruptStream()`, 끝내기·오류 시 `releaseMic()`로 마이크 트랙 정지, `busy` 플래그로 중복 요청 차단, 재연결은 스트림 클라이언트가 처리.
- **F04 스트리밍**: `POST /api/agent/chat/stream`(SSE: `start` → 문장별 `text` → 문장별 합성 `audio` → `done`), `GET /api/agent/chat/stream/{id}?after=N`(끊김 재개), `POST /api/agent/chat/stream/{id}/cancel`(중단). 문장마다 `provider.synthesize`를 따로 호출(전체를 한 파일로 합성하지 않음), 응답 600자·청크 6개 제한, stub은 audio 이벤트를 만들지 않음. 화면은 `lib/voice-stream.ts` `AudioChunkQueue`로 index 순서대로 하나씩 재생, 끼어들기·'말 끊기' 시 현재 소리 정지 + 대기 청크 전부 폐기, 같은 index는 두 번 재생하지 않음, 끊기면 `after=N`으로 이어받아 이미 받은 index를 버림. ReadableStream이 없는 환경·서버 구버전(404)은 기존 `/api/agent/chat`으로 fallback.
- **F05 안전성**: 읽기 도구만 실행(기존), 음성·스트림으로 "승인·보내 줘" 요청 시 확인 카드/차단만 돌려주고 outbox·기록 0건(`tests/test_voice_streaming.py`), 스트림 소유자(세션 저장소) 격리(`StreamHub`, 다른 세션은 404), 한도(음성 시간당 60회·채팅 120회/6만 토큰·서비스 일일 500회·스트림 6청크·600자), 원본 오디오는 메모리 처리 후 디스크에 남기지 않음(로컬 TTS 임시 wav 즉시 삭제).
- **F06 품질 측정**: `voice/quality.py`(백분위·요약·SSE 시각 해석), `scripts/voice_quality_check.py`(실서버 스트림 첫 텍스트/첫 오디오/완료 지연·STT 시간·CER·금액/날짜/이름 일치; 서버 없으면 `ran=false` 종료 코드 2, 실오디오 0개면 종료 코드 3), `scripts/voice_local_check.py`에 `first_response_ms`·`latency_ms` 요약 추가.

## WBS 35개 상태 (개별 ID · 2026-12-22 `feat/v15-voice-and-pdf`)

상태: **완료** = 코드 + 자동 테스트로 닫힘 · **실기기 대기** = 코드·단위 테스트 완료, 사람이 실제로 듣고/말해야 최종 확인(이 작업 환경엔 스피커·마이크·모델 다운로드 없음) · **부분** · **미완료**
이번 갱신 후: **완료 18 · 실기기 대기 17 · 부분 0 · 미완료 0** (35개). 실기기 대기 항목도 "코드 경로 + 자동 테스트"는 아래에 모두 적었다.

| ID | 내용 | 상태 | 코드 경로 | 자동 테스트 / 확인 |
|---|---|---|---|---|
| V3-01 | 캐릭터 기본 목소리 정의 | 실기기 대기 | `backend/app/voice/preferences.py` `VOICE_CATALOG·default_prefs`, `frontend/lib/browser-voice.ts` | `tests/test_voice_personalization.py`, `lib/browser-voice.test.ts` · 기본 음성 확정은 듣고 결정 |
| V3-02 | 후보 3종 이상 비교 | 실기기 대기 | `preferences.VOICE_CATALOG`(4종), 이 문서 후보 표 | `test_voice_personalization.py` · 음질 실측은 PM PC |
| V3-03 | 첫 만남에서 목소리 선택 | 완료 | `frontend/components/first-meet.tsx`, `voice-settings.tsx` | 기존 브라우저 증빙 + `npm run build` |
| V3-04 | 설정에서 변경 | 완료 | `frontend/app/settings/page.tsx`, `components/voice-settings.tsx` | `test_voice_personalization.py::test_choose_voice_persists_and_versions` |
| V3-05 | 미리 듣기·중복 재생 방지 | 실기기 대기 | `voice-settings.tsx`(`previewSeq`), `lib/voice-play.ts`(`seq` 세대), `lib/voice-stream.ts`(`AudioChunkQueue` 중복 index 무시) | `lib/voice-stream.test.ts`, `lib/browser-voice.test.ts` · 실제 소리 겹침은 기기 확인 |
| V3-06 | 사용자별 저장·격리 | 완료 | `voice.py` `/api/voice/preferences`, `preferences.current/put_doc` | `test_voice_personalization.py`, `test_voice_streaming.py::test_streams_are_isolated_between_sessions` |
| V3-07 | 실제 TTS 반영(목소리·말투·속도) | 실기기 대기 | `voice/provider.py`, `adapters.py` `LOCAL_SPEEDS`, `browser-voice.ts` `STYLE_PROSODY` | `test_voice_personalization.py::test_preview_reads_fixed_script_with_chosen_voice`, `lib/browser-voice.test.ts` |
| V3-08 | 모바일·오류·접근성 | 실기기 대기 | `voice-settings.tsx`(role=radio/switch·aria), `voice-conversation.tsx`(aria-live) | 기존 320~430px 브라우저 증빙 · 휴대폰 실기기 필요 |
| V4-01 | 능동 음성 정책 | 완료 | `voice.py` `/api/voice/proactive` (`PROACTIVE_PRIORITIES`) | `test_voice_personalization.py::test_proactive_requires_consent` 외 |
| V4-02 | 첫 만남 음성 인사 | 실기기 대기 | `components/first-meet.tsx`, `voice.py` `/api/voice/preview` | `test_voice_personalization.py::test_preview_reads_fixed_script_with_chosen_voice` |
| V4-03 | 홈 개인화 음성 브리핑 | 실기기 대기 | `voice/briefing.py`, `voice/privacy.py`, `voice.py` `/api/voice/briefing` | `test_voice_personalization.py::test_briefing_summary_privacy_omits_name_and_money`, `test_voice_quality.py::test_voice_privacy_filter_summary_vs_full` |
| V4-04 | 중요 사건 음성 안내 | 실기기 대기 | `components/proactive-voice.tsx`, `voice.py` `/api/voice/proactive/{id}/ack` | `test_voice_personalization.py::test_proactive_uses_situation_line_for_closure` 외 |
| V4-05 | 상황별 대사 9종 | 완료 | `voice/preferences.py` `SITUATION_LINES`·`CODE_SITUATION`(17개 코드) | `test_voice_personalization.py::test_nine_situation_lines_are_safe_and_mapped` |
| V4-06 | 상황별 말하기 방식 | 실기기 대기 | `preferences.STYLES`, `adapters.LOCAL_SPEEDS`, `browser-voice.ts` `STYLE_PROSODY` | `test_voice_personalization.py` · 실제 높낮이·속도 차이는 듣고 확인 |
| V4-07 | 캐릭터 표정 연결 | 완료 | `lib/voice-agent.ts` `VOICE_FACE`, `voice-conversation.tsx` | `lib/voice-agent.test.ts` |
| V4-08 | 음성 동의·끄기 | 완료 | `preferences.default_prefs`(기본 꺼짐), `voice-settings.tsx` 스위치 | `test_voice_personalization.py::test_default_preferences_are_safe` |
| V4-09 | 빈도·중복 방지 | 완료 | `preferences.spoken_ids/mark_spoken`, `voice.py` `/proactive`·`/ack` | `test_voice_personalization.py::test_proactive_summary_hides_amounts_and_never_repeats` |
| V4-10 | 자동 재생 제한 | 완료 | `proactive-voice.tsx`·`voice-play.ts`(버튼에서만 재생, autoplay 없음) | `lib/voice.test.ts` · `voice/capabilities.py` `browser_fallback.autoplay=false` |
| V4-11 | 민감 정보 보호 | 완료 | `voice/privacy.py` `filter_for_speech`, `briefing._script(privacy=summary)`, `streaming.py` | `test_voice_personalization.py::test_briefing_summary_privacy_omits_name_and_money`, `test_voice_streaming.py::test_stream_privacy_summary_redacts_money_and_names`, `test_voice_quality.py::test_voice_privacy_filter_summary_vs_full` |
| V4-12 | 실제 사용자 흐름 | 실기기 대기 | 첫 만남→설정→홈 카드(기존 화면) | 브라우저 증빙 있음 · 실제 소리·중요 사건은 기기 확인 |
| V5-01 | 연속 대화 UX | 완료 | `components/voice-conversation.tsx` | `npm run build`, `lib/voice-agent.test.ts` |
| V5-02 | 시작한 동안만 마이크 | 완료 | `voice-conversation.tsx` `start()`·`releaseMic()` (트랙 stop·AudioContext close) | `npm run build` · 실제 마이크 표시등은 기기 확인 |
| V5-03 | VAD(발화 감지) | 완료 | `lib/voice-agent.ts` `vadStep`, `backend/app/voice/vad.py`(음량 RMS + `analyze_auto` Silero), `adapters.SileroVadAdapter` | `lib/voice-agent.test.ts`, `tests/test_voice_adapters_v2.py::test_silero_vad_adapter_and_auto_backend`·fallback |
| V5-04 | 자동 대화 루프(STT→Agent→TTS) | 실기기 대기 | `voice-conversation.tsx` `browserLoop`·`answer`·`answerStreaming`·`turn` | `test_voice_streaming.py`, `lib/voice-stream.test.ts` · 실제 소리 왕복은 기기 확인 |
| V5-05 | 이전 대화 문맥 유지(최근 3턴) | 완료 | `lib/voice-agent.ts` `contextual` | `lib/voice-agent.test.ts` |
| V5-06 | 중지·재시작 | 완료 | `voice-conversation.tsx` `end()`·`cleanup()`·`interrupt()` | `npm run build` · 실제 마이크 해제 표시는 기기 확인 |
| V5-07 | 기술 비교·선정(턴 기반) | 실기기 대기 | 이 문서 `V5-07` 표, `scripts/voice_quality_check.py`(지연 실측 하네스) | `tests/test_voice_quality.py` · 실측 숫자는 PM PC |
| V5-08 | 스트리밍 응답·문장별 음성 청크 | 실기기 대기 | `backend/app/voice/streaming.py`, `api/voice.py` `/api/agent/chat/stream`·`/{id}`·`/{id}/cancel`, `frontend/lib/voice-stream.ts`, `voice-conversation.tsx` `answerStreaming` | `tests/test_voice_streaming.py`(14), `lib/voice-stream.test.ts`(9), `test_voice_quality.py` · 처음부터 소리가 흘러나오는지는 실기기 확인 |
| V5-09 | 말 시작 시 재생 중단(Barge-in) | 실기기 대기 | `voice-conversation.tsx` `onTick` speech_start→`interruptStream()`·`AudioChunkQueue.interrupt()` | `lib/voice-stream.test.ts`(중단 시 현재 정지·대기 폐기), `test_voice_streaming.py::test_stream_cancel_stops_remaining_audio_chunks` |
| V5-10 | 에코·자기 음성 재인식 방지 | 실기기 대기 | `voice-conversation.tsx` `echoCancellation`+재생 중 `BARGE_IN_FACTOR`, `lib/voice-agent.ts` | `lib/voice-agent.test.ts::while the reply plays…` · 스피커 실측 필요 |
| V5-11 | 네트워크 연결 복구 | 실기기 대기 | `lib/voice-stream.ts` `consumeVoiceStream`(after=N 재개·지수 대기 2회·중복 index 제거), `voice-conversation.tsx` `conversationError` | `lib/voice-stream.test.ts`(재개·실패), `lib/voice-agent.test.ts`(오류 안내) |
| V5-12 | 대화 중 도구 호출 결과 검증 | 완료 | `voice/assistant.py`(읽기 도구만), `streaming.py` `done.tool_calls` | `test_voice_api.py::test_chat_reads_passes_tool`, `test_voice_streaming.py::test_stream_text_chunks_in_order_and_done_stub` |
| V5-13 | 음성으로 승인 우회 금지 | 완료 | `assistant.detect_intent`(blocked_send·blocked_payment·action_confirm 카드만), `streaming.py` | `test_voice_personalization.py::test_voice_utterance_cannot_approve_or_send`, `test_voice_hardening.py::test_voice_transcript_cannot_send_or_pay`, `test_voice_streaming.py::test_stream_voice_command_cannot_approve_or_send` |
| V5-14 | 비용·사용량 제한 | 완료 | `api/voice.py` `_take_voice_budget`(시간당 60), `assistant._budget_view`(120회·6만 토큰), `usage/service_budget.py`(일일 500), `streaming.py` `MAX_STREAM_CHUNKS=6`·`MAX_STREAM_CHARS=600` | `test_voice_api.py::test_chat_budget_limits`, `test_voice_hardening.py::test_voice_budget_*`, `test_voice_streaming.py::test_stream_budget_*`·`test_stream_invalid_and_budget_429` |
| V5-15 | 실제 모바일·장시간 대화 | 실기기 대기 | `voice-conversation.tsx` `CONVERSATION_LIMITS`(5분·20턴·1분 무응답) | `lib/voice-agent.test.ts` · 휴대폰 5분 연속 대화는 기기 확인 |

참고: **부분 인식**은 두 경로예요. ① 브라우저 Web Speech의 interim 결과를 "듣는 중: …"으로 바로 표시(`voice-conversation.tsx` `partial`). ② 서버 모드에서는 발화 중 마이크 PCM을 0.7초마다 16bit WAV로 만들어 `POST /api/voice/transcribe/partial`로 보내 최근 8초 부분 전사를 표시해요(`lib/voice.ts` `encodeWavPcm16`, `backend/app/api/voice.py`). 이 엔드포인트는 유료 호출을 늘리지 않기 위해 **로컬 provider(faster-whisper)일 때만** 동작하고 stub·openai는 422 `partial_unsupported` → 화면은 부분 인식 없이 기존 발화 단위 전사로 이어 가요.

## F01 설치·실행 명령 (PC / Windows)

```powershell
# Windows PowerShell (backend 폴더에서)
powershell -ExecutionPolicy Bypass -File scripts\voice_local_setup.ps1            # 설치 + 모델 캐시 + 왕복 측정
powershell -ExecutionPolicy Bypass -File scripts\voice_local_setup.ps1 -CheckOnly # 설치 상태만(패키지 없으면 코드 2)
uv run python scripts\voice_local_setup.py --print-commands                        # 명령만 출력
```
```bash
# macOS·Linux
cd backend
uv run python scripts/voice_local_setup.py --check     # 없으면 종료 코드 2
bash scripts/voice_local_setup.sh                       # requirements 설치 + --download + voice_local_check
uv run uvicorn app.main:app --port 8000                 # 다른 창에서 서버 실행 후:
uv run python scripts/voice_quality_check.py --out ../docs/pm/runs/voice_quality.json
```
- 캐시: `VOICE_MODEL_CACHE`(Windows 기본 `%LOCALAPPDATA%\ttedon-voice`, macOS `~/Library/Caches/ttedon-voice`, Linux `~/.cache/ttedon-voice`). 폴더: `whisper/` `melo/` `silero/` `openvoice/`.
- CPU/GPU: 기본 `VOICE_LOCAL_DEVICE=cpu`(faster-whisper `int8`, MeloTTS CPU). GPU는 NVIDIA CUDA + torch가 있을 때만 `cuda`·`float16` 시도. small 모델+torch는 RAM 1~2GB 이상 예상(실측은 `voice_local_check.py` `peak_memory_mb`).
- Windows 조건: 짧은 캐시 경로(260자 제한), `git+https` 설치를 위한 git for Windows, PowerShell ExecutionPolicy, 마이크는 브라우저(https/localhost)에서만.
- 라이선스: faster-whisper MIT · MeloTTS MIT · Silero VAD MIT · OpenVoice V2 MIT(코드) — 목소리 자체 사용 권한은 `.consent.json`으로 별도 확인. NanumGothic OFL(`backend/app/reports/fonts/OFL.txt`).
- 품질 하네스 종료 코드: 0=실측 완료(오디오 청크 있음) · 2=서버 연결 실패(`ran=false`, 숫자 없음) · 3=턴은 끝났지만 실제 오디오 청크 0개(provider stub 등 → 실측으로 표시하지 않음).

## PM 실기기 확인표 — 실기기 대기 17개를 '완료'로 올리는 방법 (12-22)

준비: `feat/v15-voice-and-pdf`를 띄우고 Chrome(PC)과 휴대폰 Chrome·Safari에서 연다. 키 없이도 브라우저 음성으로 확인 가능.

| ID | 확인 동작 | 통과 기준 | 결과 |
|---|---|---|---|
| V3-01·02 | 설정 → 브라우저 음성 → 한국어 목소리 3개 이상 미리 듣기 | 발음·속도 메모, 기본 목소리 하나 고름 | |
| V3-05 | 미리 듣기 연타, 대화 중 두 번 재생 | 소리가 겹치지 않음 | |
| V3-07 | 말하기 방식 calm·bright·careful·relief 바꿔 듣기 | 속도·높낮이 차이가 들림 | |
| V3-08 | 휴대폰 320~430px에서 설정·첫 만남 | 넘침 없음, VoiceOver/TalkBack 버튼 이름 읽힘 | |
| V4-02 | 첫 만남 카드 미리 듣기 | 버튼 누를 때만 인사, 자동 재생 없음 | |
| V4-03 | 홈 브리핑 듣기 | 공용 공간 보호 켜면 금액·이름이 안 읽힘 | |
| V4-04·06 | 공지 넣어 ACTION 사건 → 홈 음성 안내 | 상황 대사가 숫자·이름 없이, 말투 차이 들림 | |
| V4-12 | 첫 만남→설정→새로고침→홈 카드 | 목소리 설정 유지 | |
| V5-04 | 대화 시작 → 질문 → 답 듣기 → 다시 질문 (3턴) | 끊기지 않고 이어짐 | |
| V5-07 | 위 결과로 턴 기반 유지 여부 결정 | 지연(초)·첫 소리 시간 기록 | |
| V5-08 | 긴 답(브리핑) 듣기 | 첫 문장 소리가 나머지보다 먼저 들리고, 도중에 끊겼다 이어짐 | |
| V5-09 | 읽는 중 '말 끊기' 또는 말 걸기 | 즉시 멈추고 남은 문장 소리가 뒤이어 안 나옴 | |
| V5-10 | 이어폰 없이 스피커로 대화 | 자기 목소리를 다시 받아쓰지 않음 | |
| V5-11 | 대화 중 와이파이 끄고 켜기 | 끊긴 지점 다음 문장부터 이어 들림 또는 재시도 안내 | |
| V5-15 | 휴대폰에서 5분 연속 대화 | 5분 한도 안내 후 종료, 발열·끊김 메모 | |

로컬 오픈소스 음성은 따로: `cd backend && uv pip install -r requirements-voice-local.txt && uv run python scripts/voice_local_setup.py --download --cache-dir <폴더>` → `uv run python scripts/voice_local_check.py --out ../docs/pm/runs/voice_local` → 생성 wav를 듣고 `voice_local_check.json`의 `cer·entity_exact·latency_ms·peak_memory_mb`를 위 Provider 표에 옮긴다. 실서버 지연은 `uv run python scripts/voice_quality_check.py --out ../docs/pm/runs/voice_quality.json`(provider가 stub이면 종료 코드 3).
