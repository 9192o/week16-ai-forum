# AI 게시판 도우미

정글 학습 Q&A와 프로젝트 회고를 나누는 익명 게시판이다. 게시글과 댓글을 근거로 질문에 답하고, 새 글을 작성할 때 유사한 글을 찾아 중복 가능성과 제목·태그를 제안하는 것이 목표다. [프로젝트 목표와 5일 일정](docs/GOAL.md)

## 현재 상태

Day 1 게시판 구현과 통합 검증을 마쳤다. 목록에서 제목·본문을 검색하고 태그 하나로 결과를 좁힐 수 있다. 글과 댓글은 계정 없이 작성하며, 각각 작성할 때 정한 비밀번호로 수정·삭제한다. CS1QA 시드 스크립트는 게시글 2,770건과 댓글 2,770건을 생성한다. React 시작 화면은 `GET /api/health`로 FastAPI와 SQLite 연결 상태를 표시한다. [게시판 기능과 API 명세](docs/FEATURES_FORUM.md) · [Day 1 검증 결과](docs/FEATURES_FORUM.md#기능별-구현-현황)

RAG는 게시글·댓글 벡터 인덱스를 자동 갱신한다. `POST /api/rag/search`는 유사 게시글과 원문 발췌를 반환하며, 인덱스 준비 중이나 임베딩 서버 일시 장애에는 기존 키워드 검색으로 전환한다. `POST /api/rag/ask`는 한국어 답변과 항목별 원문 인용을 반환하며, 부분 답변과 근거 부족을 구분한다. 다음 작업은 검색·질의응답 화면이다. [RAG 진행 상황](docs/FEATURES_RAG.md#구현-티켓) · [모델 서버 CMD 실행과 설정](docs/FEATURES_RAG.md#로컬-모델-서버-실행)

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
| `http://127.0.0.1:8000/docs` | FastAPI Swagger UI. `RAG`에서 유사 게시글 검색과 근거 기반 질의응답을 실행하고 응답 예시를 확인할 수 있다. |
| `http://127.0.0.1:8000/api/health` | 백엔드와 SQLite 연결 확인 |

Vite는 `/api` 요청을 백엔드로 전달한다. 프런트엔드 타입 검사와 빌드는 `frontend/`에서 `npm.cmd run build`로 실행한다.

질의응답을 실행하려면 [로컬 모델 서버 실행과 설정](docs/FEATURES_RAG.md#로컬-모델-서버-실행)에 따라 두 모델을 띄우고 [초기 벡터 인덱스](docs/FEATURES_RAG.md#rag-03-실행과-검증-결과)를 준비한다. Swagger의 **RAG → POST /api/rag/ask → Try it out**에서 `tuple은 어떻게 list에 append 하나요?` 예시를 실행할 수 있다.

## CS1QA 시드 생성

`backend/`에서 아래 명령을 실행하면 CS1QA의 한국어 원본 문답을 내려받아 `db/forum.seed.sqlite3`를 생성한다. 앱에서 사용하려면 마지막 인자로 `../db/forum.sqlite3`를 지정한다. 게시글이 있는 DB에는 추가로 적재하지 않는다.

```powershell
uv run --no-sync python -m app.seed_cs1qa
```

학생 질문을 게시글로, 조교 답변을 댓글로 저장한다. 제목은 질문 첫 줄에서 만들고, 본문에는 질문과 실습·과제 번호, 원본 코드를 넣는다. 태그는 `python`과 원본 질문 유형이다. 원본에 작성 시각이 없어 실습·과제 순으로 2026년 11월 1일 UTC부터 데모용 게시글 시각을 배정하고, 댓글 시각은 해당 게시글의 1~12분 뒤로 잡는다. 같은 원본을 다시 적재하면 같은 시각이 생성된다.

질문과 답변 양쪽에 한글이 있는 문답을 선별하고, 개인정보일 수 있는 연락처·경로·학번 형태나 URL이 있는 행을 제외한다. 원본과 생성된 SQLite 파일은 로컬에서 다루고, 데이터를 공개하기 전에는 개인정보를 검토한다. [CS1QA 원본](https://github.com/cyoon47/CS1QA/tree/80e2bfc7426a75b4c672452216cfcd4d3028065d) · [논문 (Lee et al., NAACL 2022)](https://aclanthology.org/2022.naacl-main.148/) · [MIT 라이선스](db/CS1QA-LICENSE.txt)

## 레포 구조

| 경로 | 역할 |
| --- | --- |
| `frontend/` | React·TypeScript 화면과 Vite 개발 서버 설정 |
| `backend/` | FastAPI 앱, SQLite 연결 코드, Python 의존성 |
| `db/` | SQLite 스키마와 로컬에서 생성되는 DB 파일 |
| `docs/` | 프로젝트 목표와 기능 명세 |
