# Day 1 게시판 개발 환경

[게시판 기능 명세](./FEATURES_FORUM.md)를 구현할 로컬 환경이다. Node.js 22.12 이상, npm, Python 3.12 이상, uv가 필요하다. SQLite는 Python 표준 라이브러리의 `sqlite3`를 사용한다.

## 백엔드 실행

레포 루트에서 첫 번째 터미널을 연다.

```powershell
cd backend
uv sync --locked
uv run --no-sync uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- API 문서 `http://127.0.0.1:8000/docs`
- 연결 확인 `http://127.0.0.1:8000/api/health`

uv 기본 캐시의 접근 권한 오류가 발생하면 `uv --no-cache sync --locked`, `uv --no-cache run --no-sync uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`으로 실행한다.

SQLite 연결 경로는 `backend/forum.sqlite3`이며, 첫 연결 시 파일이 만들어진다. 백엔드는 SQLite 연결마다 외래 키 검사를 켠다. 터미널에서 DB를 직접 수정할 때도 해당 연결에서 `PRAGMA foreign_keys = ON;`을 실행한다.

## 프런트엔드 실행

레포 루트에서 두 번째 터미널을 연다.

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

Windows 외 환경에서는 `npm.cmd` 대신 `npm`을 사용한다. `http://127.0.0.1:5173`을 열면 API와 SQLite 연결 상태가 표시된다. Vite는 `/api` 요청을 `127.0.0.1:8000`에 전달하므로 프런트엔드에서는 `/api/posts` 같은 상대 경로를 사용한다.

프런트엔드 타입 검사와 빌드는 `frontend/`에서 `npm.cmd run build`로 실행한다. 백엔드 테스트를 추가한 뒤에는 `backend/`에서 `uv run --no-sync pytest`로 실행한다.
