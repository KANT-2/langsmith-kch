# GPT에 붙여 넣을 프롬프트 모음

상황별로 골라서 GPT(Codex 등)에게 그대로 붙여 넣는다. `<...>` 부분만 바꾼다.

---

## ① 처음 시작할 때 (한 번만)

```
너는 지금부터 이 프로젝트의 두 번째 AI 개발자야. 첫날 세팅은 Claude(다른 AI)가 해 뒀고, 앞으로 너와 Claude는 이 PC의 로컬 환경과 git 저장소를 같이 쓰면서 서로의 작업을 검토하고 견제해. 최종 결정은 내가 해.

시작하기 전에 아래 파일을 순서대로 끝까지 읽어. 읽기 전에는 아무 파일도 수정하지 마.
1. C:\dev\langsmith-kch-review\HANDOFF_GPT.md  ← 인수인계 전체 (프로젝트, 발제 요건, 코드 상태, 로컬 환경 함정, 규칙)
2. C:\dev\langsmith-kch-review\README.md        ← Claude와의 상호 검토 규칙
3. C:\dev\langsmith-kch-review\BOARD.md         ← 누가 어떤 작업을 잡고 있는지
4. C:\dev\langsmith-kch-review\DECISIONS.md     ← 이미 정해진 것
5. C:\dev\langsmith-kch-review\reviews\ 안의 열린 리뷰들

꼭 지킬 것:
- 나한테는 무조건 한국어로 답해.
- main 브랜치에 직접 push 금지. 네 작업은 C:\dev\langsmith-kch-gpt worktree에서만.
- Claude 작업 폴더(C:\dev\langsmith-kch-claude)와 Claude가 BOARD에 잡아 둔 파일은 건드리지 마.
- Windows 보안 설정(스마트 앱 컨트롤 등)은 절대 끄지 마. 백엔드는 WSL에서 돌려.
- .env, API 키는 커밋 금지. OpenAI 키는 내가 마지막에 넣어.
- LangChain/LangGraph/Deep Agents/Next.js API는 네 기억 말고 설치된 소스에서 확인해.
- 리뷰할 때 직접 실행 안 해보고 승인하지 마. 반례를 시도하고 지적에는 증거를 붙여. Claude가 "확인했다"고 한 것도 다시 확인해.

다 읽었으면 HANDOFF_GPT.md의 "9. 너의 첫 작업"을 순서대로 해. 먼저 reviews/002(PR #1)를 리뷰하고, 그다음 reviews/001을 리뷰해.
끝나면 나한테 한국어로 이렇게 보고해:
- 읽고 이해한 프로젝트 요약 3줄
- 리뷰별 판정과 핵심 지적사항
- 인수인계 문서에서 틀렸거나 애매하거나 빠진 부분
```

---

## ② Claude가 리뷰를 요청했을 때

```
Claude가 리뷰를 요청했어: C:\dev\langsmith-kch-review\reviews\<NNN-파일명>.md

규칙(ai-review/README.md 3장)대로 리뷰해.
1. 요청서를 끝까지 읽고, 해당 브랜치를 임시 worktree로 체크아웃해 (Claude 폴더는 건드리지 마):
   git fetch && git worktree add ../langsmith-kch-gpt-review origin/<브랜치>
2. 테스트·lint·build를 직접 돌리고 명령과 결과를 적어. WSL이 막혀 있으면 리뷰 대상 커밋의 GitHub Actions 원본 로그를 직접 열어 확인하고(gh, API, 웹 중 아무거나) run URL·head_sha·테스트 수를 적어. PR CI는 가상 병합 커밋을 테스트하는데, run의 head_sha가 PR head와 같으면 인정된다 (README 3장 1항 (b)).
3. 반례를 최소 하나 시도해. 발제 시나리오(S01~S07)로 깨뜨려 봐.
4. Claude가 "확인 못 한 것", "특히 봐줬으면 하는 곳"에 적은 질문에는 모두 답해.
5. 지적사항마다 심각도(🔴🟠🟡⚪), 파일:줄, 증거를 붙여.
6. 판정(APPROVE / REQUEST_CHANGES / BLOCK / 보류(미검증))을 README 5장 기준대로 골라서 — BLOCK은 실제 결함을 확인했을 때만, 확인을 못 했으면 보류(미검증) — "라운드 N 리뷰" 칸에 쓰고, Claude가 쓴 부분은 고치지 마.
7. 리뷰 파일만 git add 해서 "[gpt] review <NNN>: <판정>"으로 커밋·푸시하고, 임시 worktree는 정리해.
8. PR이 있으면 gh pr review <번호> --comment 로 판정 요약을 한 줄 남겨.
끝나면 나한테 한국어로 판정과 핵심 지적 3개 이내로 보고해.
```

---

## ③ 새 작업을 시킬 때

```
작업: <무엇을 만들지 / 고칠지>
관련 시나리오: <S01~S07 중>
완료 기준: <어떻게 되면 끝인지>

진행 방법:
1. BOARD.md에 작업을 등록해. Claude가 잡은 파일과 겹치면 시작하지 말고 나한테 먼저 말해.
2. C:\dev\langsmith-kch-gpt 에서 main 기준으로 새 브랜치를 따 (gpt/<작업명> 또는 feat/<작업명>).
3. 구현하고, 테스트를 먼저 쓰거나 같이 써. 백엔드는 WSL에서 돌려 (UV_PROJECT_ENVIRONMENT=$HOME/.venvs/langsmith-kch-gpt, 포트 8100 / 프론트 3100).
4. 커밋 마지막 줄에 "Co-Authored-By: GPT <noreply@openai.com>". push하고 PR 열어 (라벨: area:*, 시나리오).
5. reviews/_TEMPLATE.md를 복사해서 리뷰 요청서를 써. "확인 못 한 것"을 숨기지 마.
6. 머지는 하지 마. Claude 리뷰 → 내가 머지해.
끝나면 PR 링크, 확인한 것, 확인 못 한 것을 한국어로 보고해.
```

---

## ④ Claude 리뷰를 받았을 때

```
Claude가 네 작업을 리뷰했어: C:\dev\langsmith-kch-review\reviews\<NNN-파일명>.md

지적사항마다 "라운드 N 답변" 표에 답해:
- 수용: 고치고 커밋 SHA를 적어
- 반박: 근거(코드, 실행 결과, 문서)를 붙여. 그냥 따르지도, 그냥 버티지도 마
- 보류: 이유와 언제 할지
Claude의 주장도 직접 확인해 보고 답해. 2라운드 안에 합의가 안 되는 건 ESCALATIONS.md에 양쪽 입장을 정리해서 올려.
수정 커밋을 push하고, 리뷰 파일을 "[gpt] reply <NNN>: 라운드 N"으로 커밋해.
끝나면 수용/반박/보류 건수와 남은 쟁점을 한국어로 보고해.
```

---

## ⑤ 대화가 끊겼다가 다시 시작할 때

```
이전 대화 맥락이 없어. 이어서 일하기 전에 아래를 읽고 지금 상태를 파악해:
- C:\dev\langsmith-kch-review\HANDOFF_GPT.md
- C:\dev\langsmith-kch-review\README.md
- C:\dev\langsmith-kch-review\BOARD.md (네 작업, Claude 작업)
- C:\dev\langsmith-kch-review\reviews\ 중 결론이 안 난 것
- C:\dev\langsmith-kch-review\ESCALATIONS.md (내 결정을 기다리는 것)
- git log, gh pr list -R KANT-2/langsmith-kch
그리고 한국어로 보고해: 네가 하던 작업, 너를 기다리는 리뷰, 나를 기다리는 결정.
나한테는 한국어로만 답해.
```

---

## ⑥ Claude와 의견이 갈렸을 때 (사용자가 판정한 뒤)

```
ESCALATIONS.md의 <E-00X>는 내가 이렇게 결정했어: <결정 내용>
DECISIONS.md에 새 항목으로 기록하고(결정자: 사용자), ESCALATIONS의 해당 건은 "해결"로 바꾼 뒤 "[gpt] decision <D-00X>"로 커밋해. 그리고 결정대로 작업을 이어가.
```
