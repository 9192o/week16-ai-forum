# AI 게시판 도우미

정글 학습 Q&A와 프로젝트 회고를 나누는 익명 게시판이다. 게시글과 댓글을 근거로 질문에 답하고, 새 글을 작성할 때 유사한 글을 찾아 중복 가능성과 제목·태그를 제안하는 것이 목표다. [프로젝트 목표와 5일 일정](docs/GOAL.md)

## 현재 상태

Day 1 게시판 구현과 통합 검증을 마쳤다. 목록에서 제목·본문을 검색하고 태그 하나로 결과를 좁힐 수 있다. 글과 댓글은 계정 없이 작성하며, 각각 작성할 때 정한 비밀번호로 수정·삭제한다. CS1QA 시드 스크립트는 게시글 2,770건과 댓글 2,770건을 생성한다. React 시작 화면은 `GET /api/health`로 FastAPI와 SQLite 연결 상태를 표시한다. [게시판 기능과 API 명세](docs/FEATURES_FORUM.md) · [Day 1 검증 결과](docs/FEATURES_FORUM.md#기능별-구현-현황)

RAG는 게시글·댓글 벡터 인덱스를 자동 갱신한다. 상단 **게시판 도우미** 버튼을 눌러 모달을 열면 유사 글 검색과 질의응답을 실행하고 발췌의 원문을 열 수 있다. 의미 검색 인덱스가 준비 중이거나 임베딩 서버에 일시 장애가 발생하면 키워드 검색으로 전환한다. 질의응답은 한국어 답변과 항목별 원문 인용을 표시하고 부분 답변과 근거 부족을 구분한다. [RAG 진행 상황](docs/FEATURES_RAG.md#구현-티켓) · [검색·질의응답 품질 검증](docs/rag-evaluation/README.md)

Day 4 MCP 도구 6개를 구현하고 로컬 `stdio` 검증을 마쳤다. 도구는 게시글 검색·조회, 스레드 요약, 태그 추천, 중복 탐지, 초안 생성을 제공한다. [도구 명세·실행·검증 결과](docs/FEATURES_MCP.md)

## Docker Compose로 실행

Windows에서는 Docker Desktop의 WSL 2 Linux 엔진과 NVIDIA GPU가 필요하다. 레포의 `models/`에 `Qwen3-Embedding-4B-Q4_K_M.gguf`와 `EXAONE-3.5-2.4B-Instruct-Q4_K_M.gguf`를 둔다. 모델 다운로드는 [로컬 모델 서버 실행](docs/FEATURES_RAG.md#로컬-모델-서버-실행)을 참고한다. 기존 로컬 모델 서버나 GPU를 사용 중인 프로그램을 종료하면 두 모델에 VRAM을 확보할 수 있다. [Docker Desktop GPU 지원](https://docs.docker.com/desktop/features/gpu/)

레포 루트에서 처음 실행할 때 아래 명령으로 앱을 올리고 시드와 벡터 인덱스를 생성한다.

```cmd
docker compose up --build -d --wait
docker compose exec web python -m app.forum.seed_cs1qa /data/forum.sqlite3
docker compose exec web python -m app.rag.index
```

게시판은 `http://127.0.0.1:8000/`, Swagger는 `http://127.0.0.1:8000/docs`에서 연다. 같은 포트를 쓰는 앱이 있으면 CMD에서 `set FORUM_PORT=18000`을 실행하고 그 포트로 접속한다. SQLite는 `forum-data` 볼륨에 저장된다. 기존 볼륨으로 다시 시작할 때는 첫 명령만 실행한다. 초기 인덱스 준비 중에는 키워드 검색을 사용할 수 있다. 적재가 중단되면 인덱스 명령을 다시 실행해 저장된 벡터부터 이어 간다.

임베딩을 CPU로 실행하려면 다음 명령을 사용한다. 답변 서버는 GPU를 사용하며, 두 모드는 동일한 DB 볼륨을 사용한다.

```cmd
docker compose -f compose.yaml -f compose.embedding-cpu.yaml up -d --wait
```

`docker compose down`으로 종료하면 볼륨의 게시판과 인덱스가 보존된다. 볼륨까지 삭제하는 `down -v` 명령은 DB 초기화가 필요할 때 사용한다.

## 로컬 실행

Node.js 22.12 이상, npm, Python 3.12 이상, uv가 필요하다. 레포 루트에서 터미널 두 개를 열어 백엔드와 프런트엔드를 각각 실행한다.

**백엔드**

```powershell
cd backend
uv sync --locked
uv run --no-sync python -m app.db
uv run --no-sync uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

`python -m app.db`는 `db/schema.sql`을 실행해 `db/forum.sqlite3`에 `posts`, `comments`, `post_tags` 테이블을 생성한다. 같은 명령을 다시 실행해도 기존 데이터는 유지된다.

**프런트엔드**

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

Windows 외 환경에서는 `npm.cmd` 대신 `npm`을 사용한다.

| 주소 | 용도 |
| --- | --- |
| `http://127.0.0.1:5173/` | 시작 화면에서 API와 SQLite 연결 상태 확인 |
| `http://127.0.0.1:8000/docs` | FastAPI Swagger UI. 게시판·RAG API를 실행하고 MCP 도구 목록과 `stdio` 연결 방법을 확인할 수 있다. |
| `http://127.0.0.1:8000/api/health` | 백엔드와 SQLite 연결 확인 |

Vite는 `/api` 요청을 백엔드로 전달한다. 프런트엔드 타입 검사와 빌드는 `frontend/`에서 `npm.cmd run build`로 실행한다.

질의응답을 실행하려면 두 로컬 모델 서버를 띄우고 초기 벡터 인덱스를 준비한다. 웹앱의 **게시판 도우미 → 질의응답**에서 `tuple은 어떻게 list에 append 하나요?`를 입력해 확인할 수 있다. [모델 서버 실행](docs/FEATURES_RAG.md#로컬-모델-서버-실행) · [초기 벡터 인덱스 준비](docs/FEATURES_RAG.md#rag-03-실행과-검증-결과)

## CS1QA 시드 생성

`backend/`에서 아래 명령을 실행하면 CS1QA의 한국어 원본 문답을 내려받아 `db/forum.seed.sqlite3`를 생성한다. 앱에서 사용하려면 마지막 인자로 `../db/forum.sqlite3`를 지정한다. 게시글이 있는 DB에는 추가로 적재하지 않는다.

```powershell
uv run --no-sync python -m app.forum.seed_cs1qa
```

학생 질문을 게시글로, 조교 답변을 댓글로 저장한다. 제목은 질문 첫 줄에서 만들고, 본문에는 질문과 실습·과제 번호, 원본 코드를 넣는다. 태그는 `python`과 원본 질문 유형이다. 원본에 작성 시각이 없어 실습·과제 순으로 2026년 11월 1일 UTC부터 데모용 게시글 시각을 배정하고, 댓글 시각은 해당 게시글의 1~12분 뒤로 잡는다. 같은 원본을 다시 적재하면 같은 시각이 생성된다.

질문과 답변 양쪽에 한글이 있는 문답을 선별하고, 개인정보일 수 있는 연락처·경로·학번 형태나 URL이 있는 행을 제외한다. 원본과 생성된 SQLite 파일은 로컬에서 다루고, 데이터를 공개하기 전에는 개인정보를 검토한다. [CS1QA 원본](https://github.com/cyoon47/CS1QA/tree/80e2bfc7426a75b4c672452216cfcd4d3028065d) · [논문 (Lee et al., NAACL 2022)](https://aclanthology.org/2022.naacl-main.148/) · [MIT 라이선스](db/CS1QA-LICENSE.txt)

## 레포 구조

| 경로 | 역할 |
| --- | --- |
| `frontend/src/forum/` | 게시글 목록·상세·작성 화면, 댓글, 게시판 타입 |
| `frontend/src/rag/` | 게시판 도우미 채팅 UI와 검색·질의응답 응답 타입 |
| `backend/app/routers/` | 게시글·댓글·RAG HTTP API |
| `backend/app/forum/` | 게시글 조회, 비밀번호 처리, CS1QA 시드 적재 |
| `backend/app/rag/` | 청킹, 벡터 인덱스, 검색, 근거 기반 답변 생성 |
| `backend/app/mcp/` | 요약·초안 생성, 태그 추천·중복 탐지 구현. stdio 진입점은 `backend/app/mcp_server.py` |
| `backend/tests/`, `backend/evaluation/` | 백엔드 회귀 테스트와 RAG·MCP 검증 스크립트 |
| `db/` | SQLite 스키마와 로컬에서 생성되는 DB 파일 |
| `models/` | 로컬에서 내려받는 GGUF 모델 |
| `docs/` | 프로젝트 목표와 기능 명세 |
| `Dockerfile`, `compose*.yaml` | 앱 이미지 빌드와 서비스 실행 설정 |
