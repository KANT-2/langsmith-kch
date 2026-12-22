# Postgres 전환 범위와 공수 (B)

작성 12/17 · 기준 main `6676459` (+ #25 그래프 브랜치)
목적: 12/18 P0 통합 게이트 전에 "무엇을 DB로 옮길지, 내일까지 어디까지 되는지"를 정해 두기.

## 1. 지금 상태

- 저장소는 세션(게스트 쿠키)마다 하나씩 생기는 `InMemoryStore`(`backend/app/approval/store.py`)뿐이다.
  서버가 다시 켜지거나 Render 무료 플랜이 잠들었다 깨면 **전부 사라진다**.
- 동시성은 세션별 `threading.RLock` 하나로 막는다. 서버 프로세스가 1개일 때만 맞다.
- `psycopg[binary,pool]`, `langgraph-checkpoint-postgres`는 이미 의존성에 있다. DB 코드는 아직 없다.
- 저장소 필드를 직접 읽고 쓰는 곳: main 38곳 + #25 그래프 14곳. 객체를 꺼내 고친 뒤 따로 저장하지 않는
  곳(`d.status = ...` 등)이 7곳 있어, 이 부분은 "고친 뒤 저장" 호출로 바꿔야 한다.

## 2. 저장 대상 (PM 12/17 17:28 목록 기준)

| 대상 | 지금 위치 | 테이블(안) | 키·제약 | 필수 |
|---|---|---|---|---|
| 세션 | `SessionRegistry` (메모리) | `sessions` | `session_id` PK, `last_seen`, 만료 | P0 |
| 이용권 | `store.passes` (fixture 시드) | `passes` | (`session_id`, `pass_id`) PK, JSON 본문 | P0 |
| 계약 버전 | `Pass.contract.version` | `passes` 안 | 버전 컬럼 따로 둠 | P0 |
| 공지·접수 순서 | `notices`, `notice_seq` | `notices` | `seq` 증가값 | P0 |
| 중복 키 | `seen_hashes` | `notice_dedup` | **UNIQUE(`session_id`, `pass_id`, `notice_hash`)** | P0 |
| 기준 공지 | `relevant_notice` | `pass_state` | (`session_id`, `pass_id`) PK | P0 |
| 사건(Case) | `cases` | `cases` | JSON + `pass_id`, `notice_id`, `supersedes` | P0 |
| 대기 요청서 | `drafts` | `drafts` | `status`, 스냅샷 4값, `row_version` | P0 |
| 발송함 | `outbox` | `outbox` | **UNIQUE(`draft_id`)** | P0 |
| 기록 | `records` | `records` | 추가만 | P0 |
| 처리 상태 | `runs`, `run_pass` | `runs` | 서버 재시작 시 `running` → `error` 정리 | P0 |
| 선호(Personal) | 아직 저장 없음 (#20) | `preferences` | `version`, `profile_version` | P1 (#20 머지 후) |
| 차용·상환 | 스키마만 (`loan.py`) | `loans`, `repayments` | `terms_version`, `repayment_version` | P1 |
| 진행 이벤트(SSE) | `events` | 저장 안 함 | 화면용, 재시작 시 사라져도 됨 | — |
| 그래프 체크포인트 | 없음 | `langgraph-checkpoint-postgres` | 나중에 | P2 |

## 3. PM이 요구한 보장과 방법

| 보장 | 방법 | 확인할 테스트 |
|---|---|---|
| 재시작해도 같은 공지를 두 번 처리 안 함 | `notice_dedup` UNIQUE. 넣을 때 충돌하면 기존 `case_id` 반환 | 서버 재시작 후 같은 공지 재전송 → 같은 case, 요청서 추가 0 |
| 옛 버전 요청서는 승인 불가 | 지금처럼 승인 직전 스냅샷 재계산 비교(S03). 비교 대상 값을 DB에서 읽음 | 정정 공지 → 재시작 → 옛 요청서 승인 → 409 stale |
| 동시에 승인해도 발송 1건 | 한 트랜잭션에서 `SELECT … FOR UPDATE`로 요청서 행 잠금 + `outbox(draft_id)` UNIQUE | 승인 2개 동시 요청 → 발송함 1건, 둘 다 같은 결과 |
| 처리 중이면 승인 대기 | `runs`에 `running` 있으면 409 busy (지금과 같음) | 기존 테스트 유지 |
| 세션 격리 | 모든 테이블에 `session_id`, 모든 조회에 조건 | B 세션이 A 사건 조회 → 404 (기존 테스트를 DB로 재실행) |

## 4. 방식

1. `Store` 인터페이스를 정한다: 지금 `InMemoryStore`가 하는 일을 메서드로 묶는다
   (`get_draft`, `save_draft`, `add_outbox`, `claim_notice` …). 메모리 구현은 그대로 남겨 테스트·키 없는 시연에 쓴다.
2. `PgStore`를 같은 인터페이스로 만든다. 행은 JSON(jsonb) + 조회·제약에 필요한 컬럼만.
3. `DATABASE_URL`이 있으면 `PgStore`, 없으면 메모리. 배포 환경 변수 하나로 바꾼다.
4. 기존 테스트 전체를 두 저장소로 각각 돌린다(Postgres는 CI에서 서비스 컨테이너).

## 5. 공수

| 묶음 | 내용 | 예상 |
|---|---|---|
| ① 인터페이스 정리 | 직접 접근 52곳을 메서드로, "고친 뒤 저장" 7곳 | 0.5일 |
| ② PgStore + 스키마 | 테이블 9개, 트랜잭션·잠금, 재시작 정리 | 1일 |
| ③ 보장 테스트 | 재시작 중복·옛 버전·동시 승인·격리, CI Postgres | 0.5일 |
| ④ 배포 연결 | 관리형 Postgres, `DATABASE_URL`, 점검 스크립트 | 0.25일 |
| ⑤ Personal·차용 | #20 머지 후 선호·차용 테이블 | 0.5일 (#20 이후) |

**P0(①~④) 합계 약 2.25일.** #25(그래프)가 먼저 머지돼야 ①을 한 번에 할 수 있다.

## 6. 내일(12/18)까지 되는 것 · 제안

- 12/18 게이트까지 P0 전체는 **어렵다**. ①은 내일 끝낼 수 있다.
- 제안 A (권장): 12/18 게이트는 메모리 저장소로 통과, ①을 12/18, ②③을 12/19 S17까지, ④를 12/20 동결 전.
  ⑤는 동결 이후로 미루고 시연에서는 "저장 안 됨"으로 표시.
- 제안 B: 동결까지 메모리 저장소 유지, "재시작하면 초기화"를 시연 안내에 명시. DB는 제출 후.
- 어느 쪽이든 **동시 승인 1건 보장은 지금도 메모리 + 잠금으로 지켜진다** (서버 1개 기준).

## 7. 정해 줘야 할 것 (PM)

1. 제안 A / B 중 어느 쪽인지
2. Postgres를 어디에 둘지 (배포 플랫폼과 같이 정함. 무료 플랜은 기간·용량 제한이 있어 확인 필요)
3. 시연용 데이터가 재시작 후에도 남아야 하는지, 아니면 매번 fixture로 다시 시작해도 되는지
