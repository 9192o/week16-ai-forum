# AI 게시판 도우미

정글 학습 Q&A와 프로젝트 회고를 나누는 익명 게시판이다. 게시글과 댓글을 근거로 질문에 답하고, 새 글을 작성할 때 유사한 글을 찾아 중복 가능성과 제목·태그를 제안하는 것이 목표다. [프로젝트 목표와 5일 일정](docs/GOAL.md)

## 현재 상태

Day 1 개발 환경과 SQLite 스키마 초기화를 구현했다. React 시작 화면은 `GET /api/health`를 호출해 FastAPI와 SQLite 연결 상태를 표시한다. 다음 작업은 게시글 시드 30개 이상을 추가하는 것이다. 게시글·댓글 CRUD와 검색·태그 필터도 Day 1 구현 범위에 포함된다. 글과 댓글은 계정 없이 작성하고, 각각의 작성 비밀번호로 수정·삭제하는 방식으로 설계했다. [게시판 기능과 API 명세](docs/FEATURES_FORUM.md)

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
| `http://127.0.0.1:8000/docs` | FastAPI 대화형 API 문서 |
| `http://127.0.0.1:8000/api/health` | 백엔드와 SQLite 연결 확인 |

Vite는 `/api` 요청을 백엔드로 전달한다. 프런트엔드 타입 검사와 빌드는 `frontend/`에서 `npm.cmd run build`로 실행한다.

## 레포 구조

| 경로 | 역할 |
| --- | --- |
| `frontend/` | React·TypeScript 화면과 Vite 개발 서버 설정 |
| `backend/` | FastAPI 앱, SQLite 연결 코드, Python 의존성 |
| `db/` | SQLite 스키마와 로컬에서 생성되는 DB 파일 |
| `docs/` | 프로젝트 목표와 기능 명세 |
