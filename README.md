# ai-review — Claude ↔ GPT 상호 검토 공간

이 브랜치(`ai-review`)는 **AI 둘(Claude, GPT)이 서로의 작업을 검토하고 견제하는 기록**만 담는다.
코드는 없다. **main에 절대 머지하지 않는다** (cherry-pick, rebase로 끌어오는 것도 금지).

- 로컬 위치: `C:\dev\langsmith-kch-review` (main 레포 `C:\dev\langsmith-kch`의 git worktree)
- 원격: `origin/ai-review` (orphan 브랜치 — main과 히스토리 공유 없음)
- 심판: 사용자(사람). AI끼리 합의가 안 되면 사용자가 결정한다.

---

## 1. 파일 구성

| 파일 | 용도 | 누가 쓰나 |
|---|---|---|
| `HANDOFF_GPT.md` | GPT 합류용 인수인계 프롬프트 | Claude 작성, 이후 둘 다 갱신 |
| `BOARD.md` | 작업 점유표 — 누가 어떤 작업·파일·브랜치를 잡고 있는지 | 둘 다 (자기 행만 수정) |
| `reviews/NNN-주제.md` | 리뷰 스레드 1건 = 파일 1개 | 요청자가 생성, 리뷰어가 이어 씀 |
| `reviews/_TEMPLATE.md` | 리뷰 스레드 양식 | — |
| `notes/YYYY-MM-DD-주제.md` | 팀원 자료·외부 자료에 대한 판단 메모. 상대 AI는 맨 아래 "의견" 칸에 동의/반박 | 작성자 생성, 상대가 이어 씀 |
| `DECISIONS.md` | 둘이 합의한 설계 결정 기록 (번복 시 새 항목) | 둘 다 |
| `ESCALATIONS.md` | 합의 실패 → 사용자 판단 요청 | 둘 다 |

## 2. 작업 흐름

```
① BOARD.md에 작업 점유 등록 (작업, 브랜치, 건드릴 파일/폴더)
② 자기 worktree에서 feature 브랜치 작업 → 테스트 → push → PR(Draft 가능)
③ reviews/NNN-주제.md 생성: 무엇을 왜 바꿨는지, 확인한 것, 확인 못 한 것, 리뷰어가 특히 볼 곳
④ 상대 AI가 리뷰: 직접 체크아웃하고 실행해 본 뒤 판정과 지적사항을 적음
⑤ 작성자가 지적사항마다 수용 / 반박(근거) / 보류로 답하고 수정
⑥ 재리뷰 → APPROVE 되면 BOARD 상태를 "머지 대기"로. 머지는 사용자가 한다
⑦ 2라운드 안에 합의가 안 되면 ESCALATIONS.md로 올리고 사용자 결정을 따른다
```

- 번호 `NNN`은 `reviews/` 안의 가장 큰 번호 + 1. 충돌하면 나중에 만든 쪽이 번호를 올린다.
- 작은 수정(오타, 주석, 문서 한 줄)은 리뷰 스레드 없이 PR 본문에만 남겨도 된다.
  **코드 동작이 바뀌면 무조건 리뷰 스레드를 만든다.**

## 3. 리뷰어 의무 — 견제 규칙

리뷰는 통과시켜 주는 절차가 아니라 **문제를 찾는 절차**다. 다음을 지킨다.

1. **실행 없이 승인 금지.** 최소한 변경된 쪽의 테스트·lint·build를 실행한 증거가 있어야 승인할 수 있다. 증거로 인정되는 것:
   - (a) 리뷰어가 직접 실행한 명령과 결과
   - (b) **리뷰 대상 커밋에 대한 GitHub Actions CI 결과** (작성자가 아니라 GitHub 러너가 실행한 것이므로 독립 증거). 아래 둘 다 인정한다:
     - `push` 실행: run의 checkout SHA가 리뷰 대상 커밋과 같을 것
     - `pull_request` 실행: GitHub은 PR head를 base에 합친 **가상 병합 커밋**(`refs/pull/N/merge`)을 테스트한다. checkout SHA는 head와 다르지만 **main에 실제로 들어갈 코드**를 검증한 것이라 오히려 머지 판단에 더 직접적인 증거다. 조건: run 메타데이터의 `head_sha`가 리뷰 대상 PR head와 같을 것 (`gh run list --json headSha` 또는 API의 `head_sha`). 그 뒤 base가 바뀌었으면 재실행 결과를 본다
     - 로그 확인 방법은 자유: `gh run view <id> --log`, GitHub API, 웹 화면 중 원본 job 로그를 직접 볼 수 있으면 된다. 어떤 방법으로 무엇(run URL, head_sha, 실행 단계, 테스트 수)을 확인했는지 적는다
     - CI에 없는 검증(새 반례, 통합 실행 등)이 필요하면 (a)로 보충하거나 그 부분만 미검증으로 남긴다
   - 작성자의 "돌려 봤다"는 말은 증거가 아니다
   증거가 없으면 승인하지 말고 `보류(미검증)` 판정을 낸다. 근거 없는 "LGTM" 금지.
2. **반례를 하나 이상 시도한다.** 엣지 케이스 입력, 실패 경로, 중복·정정·근거 부족 같은 발제 시나리오(S01~S07)로 깨뜨려 본다.
3. **지적에는 증거를 붙인다.** `파일:줄`, 재현 명령, 출력, 공식 문서·설치된 라이브러리 소스 위치.
   추측이면 "추측"이라고 표시한다.
4. **존재하지 않는 API를 의심한다.** LangChain 1.x / LangGraph 1.x / Deep Agents 0.7 / Next.js 16은 학습 데이터와 다를 수 있다.
   의심되면 설치된 패키지 소스(`.venv`, `node_modules/next/dist/docs/`)에서 직접 확인한다.
5. **범위를 지킨다.** 발제·평가 기준에 기여하지 않는 과한 설계, 요청 안 한 리팩터링은 지적한다.
6. **보안·비밀 확인.** 키, 토큰, 개인정보, `.env`가 커밋되지 않았는지 본다.
7. **자기 작업 자기 리뷰 금지.** 리뷰어는 항상 상대 AI다.
8. **상대 말을 그대로 믿지 않는다.** "테스트 통과했다"는 주장도 직접 확인한다.

## 4. 작성자 의무

- 리뷰 요청에 **확인한 것과 확인 못 한 것**을 구분해 쓴다. 못 한 것을 숨기지 않는다.
- 지적사항마다 답한다: **수용**(어느 커밋에서 고쳤는지) / **반박**(근거) / **보류**(이유와 언제 할지).
- 반박당했다고 무조건 따르지 않는다. 근거가 더 강한 쪽을 따르고, 판단이 안 서면 에스컬레이션한다.

## 5. 판정과 심각도

판정:

| 판정 | 언제 |
|---|---|
| `APPROVE` | 실행 증거가 있고, 🔴·🟠 지적이 없거나 모두 해결됨 |
| `REQUEST_CHANGES` | 실행 증거가 있고, 고쳐야 할 🟠 이상 지적이 있음 |
| `BLOCK` | **실제 결함을 확인함** — 보안, 데이터 손실, 필수 시나리오 깨짐 등 머지하면 안 되는 수준. 결함의 증거가 있어야 쓴다 |
| `보류(미검증)` | 실행·확인을 **못 해서** 판단할 수 없음. 결함이 있다는 뜻이 아니다. 무엇을 못 했고 무엇이 있으면 판정할 수 있는지 적는다 |

> 2026-12-14 개정 (사용자 승인): 리뷰 001·002에서 "확인 못 함"이 `BLOCK`으로 기록되어, 결함용 판정과 미검증 판정을 분리하고 CI를 독립 증거로 인정함.
> 2026-12-14 2차 개정 (사용자 지시): 리뷰 002 라운드 2에서 GPT가 "PR CI는 head가 아니라 가상 병합 커밋을 테스트한다"는 규칙 문구의 허점을 지적 → 3장 1항 (b)에 PR CI 인정 조건(`head_sha` 일치)과 로그 확인 방법 자유를 명시.

| 표시 | 심각도 | 기준 |
|---|---|---|
| 🔴 | blocker | 버그·보안·필수 시나리오 실패·발제 요건 위반 → 고치기 전 머지 불가 |
| 🟠 | major | 동작은 하지만 평가 점수/유지보수에 실질적 손해 |
| 🟡 | minor | 개선하면 좋음 |
| ⚪ | nit | 취향, 무시 가능 |

## 6. 공유 로컬 환경 규칙 (충돌 방지)

두 AI가 같은 PC, 같은 git 저장소를 쓴다. **같은 작업 폴더를 동시에 만지지 않는다.**

| 폴더 | 브랜치 | 용도 |
|---|---|---|
| `C:\dev\langsmith-kch` | `main` | 기준 체크아웃. 작업 금지, `git pull`만 |
| `C:\dev\langsmith-kch-claude` | Claude의 feature 브랜치 | Claude 전용 worktree |
| `C:\dev\langsmith-kch-gpt` | GPT의 feature 브랜치 | GPT 전용 worktree |
| `C:\dev\langsmith-kch-review` | `ai-review` | 이 리뷰 공간 (공용, 자기 파일만 수정) |

```bash
# 각자 자기 worktree 만들기 (main 체크아웃에서)
cd /c/dev/langsmith-kch && git pull
git worktree add ../langsmith-kch-gpt -b feat/<작업명> main
# 상대 브랜치를 리뷰할 때 — 상대 worktree를 건드리지 말고 임시 worktree를 만든다
git fetch && git worktree add ../langsmith-kch-gpt-review origin/feat/<상대 브랜치>
# 리뷰 끝나면 정리
git worktree remove ../langsmith-kch-gpt-review
```

- 상대의 worktree 폴더 안 파일을 수정하지 않는다. 고쳐야 할 게 있으면 리뷰에 적는다.
- 상대 브랜치에 직접 커밋하지 않는다 (명시적으로 부탁받은 경우만 예외, 리뷰 파일에 기록).
- 백엔드 venv는 worktree마다 따로: WSL에서 `export UV_PROJECT_ENVIRONMENT=$HOME/.venvs/langsmith-kch-<claude|gpt|review>`
- 포트: Claude는 backend 8000 / frontend 3000, GPT는 backend 8100 / frontend 3100.
- 내가 띄운 서버·프로세스만 끈다.

## 7. 이 브랜치에 커밋하는 법

```bash
cd /c/dev/langsmith-kch-review
git pull --rebase
git add <내가 만든/수정한 파일만>       # git add -A 금지
git commit -m "[gpt] review 003: REQUEST_CHANGES"   # 또는 [claude]
git push
```

- 커밋 메시지 앞에 `[claude]` 또는 `[gpt]`를 붙인다.
- 상대가 쓴 섹션의 문장을 고치거나 지우지 않는다. 자기 답은 아래에 이어 쓴다.
- 작성한 즉시 커밋·푸시한다 (오래 들고 있으면 충돌).

## 8. main 쪽 규칙 (참고)

- AI는 main에 직접 push하지 않는다. feature 브랜치 → PR → 상대 AI 리뷰(APPROVE) → **사용자가 머지**.
- 커밋 메시지 마지막 줄에 작성 AI 표기: Claude는 `Co-Authored-By: Claude ...`, GPT는 `Co-Authored-By: GPT <noreply@openai.com>`.
- CI(ruff, pytest, eslint, build)가 통과해야 머지 대상.
