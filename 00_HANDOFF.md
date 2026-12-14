# 00 HANDOFF — 정글 포트폴리오 게시판 + AI 도우미 (Week16)

> 에이전트는 이 문서를 가장 먼저 읽는다. 그다음 `01_결정사항.md`(설계 결정과 이유), `02_과제_원문.md`(필수 요구사항) 순서로 읽는다.
> 디자인은 Figma MCP로 직접 읽는다 (아래 2장).

## 0. 작업 규칙

- 사용자: 류선우 (크래프톤 정글 수강생). **항상 한국어로 답한다.**
- 궁금한 게 생기면 추측하지 말고 **즉시 사용자에게 질문한다.**
- GitHub 레포는 사용자가 알려 주기 전에는 따로 찾아보지 않는다.
- 과제의 목적은 **AI 활용 기술(RAG, MCP, Agent)을 직접 구현하고 설명하는 것**이다. 웹 프레임워크를 새로 배우는 것이 아니다.
  - 아래는 라이브러리(LangChain, LlamaIndex 등)에 맡기지 않고 코드로 직접 작성한다.
    - 청킹
    - 임베딩 비교와 top-k 검색
    - 유사도 계산
    - MCP tool의 입력 검증, 오류 응답, 호출 로그
    - Agent 루프
  - 화면 HTML/CSS는 AI 도움을 받아도 된다.
  - 사용자가 목요일 발표에서 설명할 수 있도록, 핵심 로직에는 "왜 이렇게 했는지"가 보이는 짧은 주석을 단다. 단계가 끝날 때마다 무엇을 만들었는지 쉬운 말로 요약한다.
- 단계마다 실행해서 확인한 뒤 다음 단계로 넘어간다. 동작하지 않는 코드를 쌓지 않는다.

## 1. 일정 (2026년 12월)

| 언제 | 무엇 |
| --- | --- |
| 월 12/14 저녁 | 구현 시작 (아래 6장 1~2단계) |
| 화 12/15 10:00~18:00 | AWS 특강. 저녁만 작업 가능 |
| 수 12/16 | 집중 구현 |
| **목 12/17 13:00** | **발표** (4분, README 중심) |
| 목 12/17 18:00 | WIL 제출 (태그 WEEK16) |

목요일 오전까지 과제 필수 범위가 돌아가야 한다. 시간이 부족하면 6장의 선택 항목부터 뺀다.

## 2. 디자인 — Figma

- fileKey: `TyeqVsDicq8dJCR7TVIsid` ([링크](https://www.figma.com/design/TyeqVsDicq8dJCR7TVIsid/))
- Page 1, 섹션 **「프로토타입 v1」** (`48:171`)이 확정 디자인이다. 다른 섹션(시안)은 참고용이다.
- 화면 노드 ID

| 화면 | 노드 | 화면 | 노드 |
| --- | --- | --- | --- |
| 01 게시글 목록 | `48:172` | 03-5 AI 초안 만드는 중 | `92:2150` |
| 02 게시글 상세 | `48:212` | 03-6 AI 초안 실패 | `92:2198` |
| 02-1 AI 요약 중 | `92:2260` | 04 챗봇 첫 화면 (상세) | `52:777` |
| 02-2 AI 요약 실패 | `92:2329` | 04-1 챗봇 (글쓰기) | `99:2301` |
| 03 게시글 작성 | `48:394` | 04-2 챗봇 (목록) | `100:2434` |
| 03-1 AI 초안 채운 뒤 | `73:971` | 05 챗봇 답변 | `52:819` |
| 03-2 AI 검토 중 | `91:1618` | 05-1 답변 생성 중 | `92:1841` |
| 03-3 AI 검토 결과 | `91:1637` | 05-2 근거 부족 | `92:1938` |
| 03-4 AI 검토 실패 | `91:1656` | 05-3 tool 실패 | `92:2045` |
| 06 검색 결과 | `80:1087` | 06-1 검색 결과 없음 | `80:1294` |

- 주요 컴포넌트: `Button`, `topBar`, `input`, `tagInput`, `aiReviewPanel`, `aiSummaryBox`, `chatPanel`, `popularBanner`, `likeButton`, `filterChip`, `toolChip`, `refPostItem`, `tooltip`, 태그 칩 `Frame 1`
- 색 변수(로컬 변수): `mainColor` #02B86F, `mainColor_dark` #00844F, `mainColor_light` #02B86F 40%, `subGreen` #05D182 8%, `greyColor` #F2F4F6, `lightBg` #FFFFFF, `subText` #757575, `disabledText` #B0B8C1 (비활성 버튼 글자, 바탕은 `greyColor`), `dangerText` #A32D2D, `dangerBg` #FCEBEB, `dangerBorder` #E24B4A, `dangerBorderSoft` #F09595. CSS 변수로 같은 이름을 쓴다.
- 폰트: Noto Sans KR. 본문 폭 1200px 가운데 정렬, 탑바 높이 60px.
- **주의:** 스크린샷이 최신 상태를 늦게 반영할 때가 있다. 예를 들어 03-3의 tool 칩이 모두 "게시글 검색"으로 찍혔지만, 실제 노드는 "유사도 판단 / 상세 조회 / 태그 추천"이다. 스크린샷과 노드 데이터가 다르면 노드 데이터(`get_design_context`, `get_metadata`)를 믿는다.
- 화면 문구는 Figma 텍스트를 그대로 쓴다. 회색 칸의 "제목 / AI 요약 / 날짜 / 글쓴이"는 자리표시이고, 실제 데이터로 채운다.
- 프로토타입 연결(클릭 → 다음 화면, 1.5초 뒤 넘어가는 로딩 화면)이 곧 동작 명세다. 흐름은 `01_결정사항.md` 3장에 있다.

## 3. 아직 정하지 않은 것 — 시작 전에 사용자에게 묻기

1. **팀 레포 URL과 개인 브랜치 이름** (과제: 팀 레포에서 개인 브랜치로 작업)
2. **DB**: 입학시험 때 쓴 DB가 있으면 그것. 없으면 SQLite를 추천한다 (설치 없음, 파일 하나).
3. **LLM·임베딩 제공사와 API 키**: 과제 기본 권장은 OpenAI다. 모델 이름은 사용자의 키와 크레딧에 맞춰 확인한다. 키는 `.env`에만 두고 커밋하지 않는다.
4. **좋아요 순위 기간**: 지금은 전체 기간으로 가정했다. 최근 일주일로 바꿀지 확인한다.
5. 핵심 로직(RAG, 유사도, Agent 루프) 중 **사용자가 직접 타이핑하고 싶은 부분**이 있는지 확인한다. 있으면 그 부분은 뼈대와 설명만 주고 사용자가 채우게 한다.

## 4. 기술 구성 (추천안 — 사용자 확인 후 확정)

- Backend: Flask. Frontend: HTML + CSS + 바닐라 JS, `fetch`로 API 호출 (과제 권장 스택).
- 벡터 검색: 별도 벡터 DB 없이, 임베딩을 DB에 저장하고 코사인 유사도로 직접 top-k를 구한다 (과제의 "단순 벡터 검색").
- MCP: tool을 Python 함수와 JSON 입력 스키마로 정의한 레지스트리를 만들고, Agent가 같은 프로세스 안에서 호출한다.
  - 과제는 실제 MCP 클라이언트 연결이 없어도 된다고 한다. tool 요청과 응답은 테스트 코드나 로컬 스크립트로 보여 주면 된다.
  - 시간이 남으면 같은 함수를 공식 Python MCP SDK로 감싸 stdio 서버로도 노출한다 (선택).

폴더 구조 예시:

```text
app.py                # Flask 진입점, 라우트
db.py                 # 연결, 스키마, 쿼리
seed/posts.json       # seed 30개 이상
seed/load_seed.py     # seed 적재, AI 요약, 임베딩 생성
rag/chunker.py        # 게시글 → 문서 → chunk
rag/embedder.py       # 임베딩 API 호출
rag/retriever.py      # 코사인 유사도, top-k, 근거 부족 판단
rag/similarity.py     # 유사도 3단계 판단 (+ 태그 Jaccard)
mcp_tools/registry.py # tool 등록, 입력 검증, 오류 응답, 호출 로그
mcp_tools/*.py        # tool 하나에 파일 하나
agent/agent.py        # 요청 분류 → tool 선택 → 실행 → 결과 확인 → 답변
agent/prompts.py
static/css, static/js # 화면 (components.js: chatPanel 등 공통)
templates/            # list, detail, write, search
tests/                # tool 검증·오류, 유사도, Agent 반복 방지
experiments/similarity_threshold.py  # 기준값 실험
README.md
```

## 5. 구현 명세 (추천안)

### 5.1 데이터

필드의 뜻과 입력 방식은 `01_결정사항.md` 2장을 따른다. 관계형 DB 기준 예시:

| 테이블 | 컬럼 |
| --- | --- |
| `posts` | id, title, body, author, link_url, thumbnail_url, ai_summary, likes(기본 0), created_at |
| `comments` | id, post_id, author, body, created_at |
| `tags` / `post_tags` | 태그 이름은 입력한 표기 그대로 저장. 비교와 검색은 대소문자 무시 |
| `chunks` | id, post_id, kind(post/comment), text, embedding |
| `tool_logs` | id, run_id, tool, input, output, status(ok/failed), error, duration_ms, created_at |
| `agent_runs` | id, request, page_context, request_type, steps, used_tools, final_answer, created_at |

### 5.2 API

| Method | Path | 역할 | 화면 |
| --- | --- | --- | --- |
| GET | `/api/posts?q=&tags=&page=` | 목록·검색 (키워드는 제목·본문·태그, 태그 필터) | 01, 06 |
| GET | `/api/posts/popular?limit=4` | 좋아요 순 상위 2~4개 | 01 배너 |
| GET | `/api/posts/<id>` | 상세 + 댓글 | 02 |
| POST | `/api/posts` | 작성 (저장 시 AI 요약 생성, 임베딩 생성) | 03 |
| POST | `/api/posts/<id>/comments` | 댓글 작성 (임베딩 갱신) | 02 |
| POST·DELETE | `/api/posts/<id>/like` | 좋아요 / 취소. 중복 방지는 브라우저 localStorage | 02 |
| POST | `/api/posts/<id>/summary` | 저장된 요약이 없을 때만 생성 (`summarize_post`) | 02 |
| POST | `/api/draft` | 링크 → 초안 (`create_post_draft`) | 03 |
| POST | `/api/rag/ask` | 게시판 데이터 기반 질문 답변 | 챗봇 |
| POST | `/api/agent/run` | Agent 실행 (챗봇, AI 검토) | 03, 챗봇 |

`/api/agent/run` 요청과 응답 예시:

```json
// 요청
{ "request": "React로 만든 프로젝트 찾아줘",
  "page": { "type": "list|detail|write", "post_id": 12 },
  "mode": "chat|review",
  "draft": { "title": "", "body": "", "tags": [], "author": "", "link_url": "" } }

// 응답 (화면이 이 필드를 그대로 그린다)
{ "request_type": "board_qa|duplicate_check|writing_help|comment_summary|weekly_report",
  "answer": "...",
  "insufficient": false,
  "references": [{ "id": 12, "title": "...", "author": "...", "created_at": "...", "level": "high|mid|low", "score": 0.83 }],
  "used_tools": [{ "name": "search_posts", "status": "ok|failed", "reason": null }],
  "review": { "level": "high|mid|low", "verdict": "중복 가능성 높음|유사 프로젝트 있음|새 프로젝트",
              "suggestion": "...", "improved_title": "...", "suggested_tags": ["..."] },
  "run_id": "..." }
```

- 화면에는 `level`을 "유사도 높음 / 중간 / 낮음"으로 표시하고 `score` 숫자는 보여 주지 않는다. 숫자는 로그와 README에만 남긴다.
- tool 칩은 쉬운 이름 + 원래 이름(작게)으로 그린다. 실패한 tool은 빨간 글씨 "· 실패". 쉬운 이름 대응표는 `01_결정사항.md` 3장에 있다.

### 5.3 MCP tool 우선순위

과제는 아래 목록 중 최소 3개를 요구한다. `summarize_post`는 과제 목록에 없는 우리 서비스의 추가 tool이다.

| 우선 | tool | 용도 |
| --- | --- | --- |
| P0 | `search_posts` | 키워드·태그(·기간은 선택 인자)로 검색. 검색 화면과 챗봇 |
| P0 | `get_post` | ID로 본문과 댓글 조회 |
| P0 | `detect_duplicate` | 초안과 기존 글의 유사도 → 3단계 (AI 검토, 통합 시나리오) |
| P1 | `suggest_tags` | 태그 추천 (AI 검토) |
| P1 | `summarize_thread` | 댓글 요약 (챗봇 "댓글 피드백 정리해줘") |
| P1 | `summarize_post` | 게시글 요약 (02 AI 요약, 저장 시 생성) |
| P2 | `create_post_draft` | GitHub/배포 링크 메타데이터 → 초안. 보안 조건은 결정사항 6장 |

모든 tool에 공통으로 넣는다.
- 입력 검증: 타입, 필수 값, 길이, URL 형식
- 오류 응답: `{ "ok": false, "error": { "code": "...", "message": "..." } }`
- 호출 로그: `tool_logs`
- 타임아웃: 시간 초과는 실패로 처리하고, 실패 이유를 화면 문구에 쓸 수 있게 돌려준다

### 5.4 Agent

- 요청 유형 최소 4개: **게시판 질문 답변, 중복 글 확인, 글쓰기 보조, 댓글 요약**. 주간 리포트는 선택이다.
- 유형 분류: LLM이 JSON으로 분류한다. 실패하면 키워드 규칙으로 대신 분류한다.
- 페이지 맥락(`page`)을 반영한다. 상세 화면의 "이 프로젝트"는 `post_id`를 가리킨다.
- 최대 반복 5회. 같은 tool을 같은 인자로 다시 부르지 못하게 막는다.
- tool 실패 이유를 최종 답변과 `used_tools`에 넣는다. 실행 과정은 `agent_runs`에 저장한다.
- AI 검토(`mode: review`, 과제 10장 통합 시나리오):
  1. `search_posts`
  2. `detect_duplicate`
  3. 상위 글을 `get_post`로 조회
  4. `suggest_tags`
  5. LLM이 개선된 제목과 제안을 작성
- 과제의 "AI로 점검" 버튼을 우리는 **"AI 검토"**라고 부른다. README에 한 줄로 밝힌다.

### 5.5 RAG와 유사도

- 문서는 제목 + 태그 + 본문으로 만들고, 댓글은 따로 chunk로 만든다 (`post_id` 유지). 긴 본문은 chunk 크기와 overlap을 두고 나눈다. 정한 값과 이유를 README에 적는다.
- 질문 임베딩과 chunk 임베딩의 코사인 유사도로 top-k를 구한 뒤 게시글 단위로 묶는다. 답변에는 참고 게시글 ID와 제목을 넣는다.
- 최고 유사도가 기준보다 낮으면 근거가 부족하다고 답한다 (화면 05-2).
- 3단계 기준값은 `experiments/similarity_threshold.py`로 seed의 "거의 같은 글 쌍 / 비슷한 주제 쌍 / 무관한 쌍" 점수 분포를 보고 정한다. 기준값을 미리 정해 두지 않는다. 결과 표는 README에 넣는다.

### 5.6 seed 데이터 (30개 이상)

- 정글 수강생 포트폴리오 글: 제목, 본문, 태그, 글쓴이, 링크, 썸네일, 댓글 0~4개, 좋아요 수는 고르게 다르게, 작성일은 여러 주에 걸쳐
- 꼭 넣을 것
  - 거의 같은 글 쌍 2~3개 (같은 글쓴이 포함)
  - 비슷한 주제 쌍 여러 개
  - React, 백엔드, RAG 프로젝트를 여러 개씩 (01 추천 질문 시연용)
  - Svelte 글은 넣지 않는다 (05-2 근거 부족 시연용)
- 링크와 썸네일은 가짜 주소여도 된다. 이미지가 깨질 때 보여 줄 대체 이미지를 준비한다.

### 5.7 화면 동작 중 구현 때 처리할 것 (휴리스틱 평가 #4, #9, #11)

- 03 작성
  - 필수 입력 검증과 링크 형식 검사 (`input` error 상태 + 도움말)
  - 취소 버튼과 작성 중 이탈 확인 (`beforeunload`)
- 01 배너: 5초 자동 넘김. 마우스를 올리거나 포커스가 있으면 멈춘다.
- 버튼 활성화 규칙
  - "AI 초안 만들기": 링크가 비면 비활성
  - "AI 검토": 모든 입력이 채워지기 전에는 비활성
  - 요청 중에는 중복 클릭 방지
- "AI 초안" 배지: AI 초안으로 채운 칸에만 붙이고, 사용자가 그 칸을 고치면(input 이벤트) 없앤다.

## 6. 작업 순서와 완료 기준

| 단계 | 내용 | 완료 기준 |
| --- | --- | --- |
| 1 | 3장 질문, 프로젝트 뼈대, DB 스키마, `.env.example` | `flask run`이 뜨고 테이블이 생긴다 |
| 2 | 게시글·댓글·좋아요 API와 01·02·03·06 화면 (AI 없이) | 브라우저에서 목록 → 상세 → 작성 → 검색이 된다 |
| 3 | seed 30개 이상, 적재 스크립트 | 목록에 30개 이상, 인기 배너 동작 |
| 4 | LLM·임베딩 연결, 청킹, top-k, `/api/rag/ask`, 근거 부족 | 질문하면 출처 있는 답이 나온다 |
| 5 | tool 레지스트리 + P0 tool 3개 + 테스트 | 검증·오류·로그 테스트 통과 |
| 6 | Agent 4유형, `/api/agent/run`, 챗봇 패널(04·04-1·04-2·05 계열) | 페이지별 추천 질문이 동작하고 tool 칩이 표시된다 |
| 7 | AI 검토 통합 시나리오 (03-2·03-3·03-4) | 과제 10장 예시 입력으로 결과 6항목이 모두 나온다 |
| 8 | P1 tool, AI 요약(02 계열), 로딩·실패 상태 | 상태 화면이 Figma와 일치한다 |
| 9 (선택) | P2 `create_post_draft` (03-5·03-6·03-1), MCP stdio 서버 | |
| 10 | 유사도 기준값 실험, README | 과제 12장 항목 모두 포함 |

README에 넣을 테스트 질문 5개 (추천):
1. "React로 만든 프로젝트 찾아줘" (목록 챗봇, 게시판 질문 답변)
2. "RAG를 써 본 프로젝트 있어?" (게시판 질문 답변)
3. 상세 화면에서 "댓글 피드백 정리해줘" (댓글 요약)
4. 거의 같은 글 쌍으로 AI 검토 (중복 글 확인, 통합 시나리오)
5. "Svelte로 만든 포트폴리오 있어?" (근거 부족)

## 7. 같이 넘기는 파일

| 파일 | 내용 |
| --- | --- |
| `00_HANDOFF.md` | 이 문서 |
| `01_결정사항.md` | 확정된 설계 결정, 데이터 필드, 화면과 과제 대응, 유사도·추천 질문·AI 초안·검색·AI 상태 설계, 변경 기록, 남은 일 |
| `02_과제_원문.md` | 과제 원문 (필수 요구사항, 필수 API, README 항목) |

사용자의 claude.ai 프로젝트 「크래프톤 정글」에도 같은 결정사항 문서와 휴리스틱 평가 문서가 있다.
