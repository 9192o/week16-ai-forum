# AI 게시판 도우미

크래프톤 정글 16주차 과제입니다. Flask가 HTML과 JSON API를 제공하고, 브라우저는 JavaScript의 `fetch`로 API를 호출합니다. 글과 댓글은 SQLite에 저장합니다.

## 현재 구현

- **목록과 상세**에서 최신 글을 20개씩 탐색하고, 목록 하단의 페이지 번호로 이동할 수 있습니다. 상세 화면에서 본문과 댓글을 읽고 원문 링크를 새 탭으로 열 수 있습니다.
- **글과 댓글 작성** 시 입력 오류를 입력칸 아래에 표시하고 작성 중인 내용을 유지합니다. 저장된 새 글의 상세로 이동하며, 새 댓글은 상세 목록 맨 위에 표시합니다.
- **수정과 삭제**는 같은 브라우저에서 작성한 항목에만 허용합니다. 글은 별도 화면에서 수정하고, 댓글은 해당 자리에서 수정합니다. 글을 삭제하면 목록에서 숨기고 상세 주소에는 삭제 안내와 기존 댓글을 남깁니다.
- **뒤로 가기**로 브라우저가 이전 목록이나 상세 화면을 복원하면 API에서 최신 상태를 다시 가져옵니다.

Day 1 게시판 기능은 구현을 마쳤습니다. Day 2에는 Gemini 연결을 확인하고 SQLite 게시글을 검색 문서로 변환합니다.

## 로컬 실행

Python 3.9 이상이 필요합니다. 저장소 루트에서 가상환경을 만들고 의존성을 설치합니다.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

같은 터미널에서 Flask를 실행합니다.

```bash
python -m flask --app backend.app run
```

브라우저에서 [http://127.0.0.1:5000/](http://127.0.0.1:5000/)을 엽니다. 처음 실행하면 `instance/forum.sqlite3`가 생성됩니다.

## Gemini 연결 확인

[Google AI Studio](https://aistudio.google.com/apikey)에서 무료 프로젝트의 API 키를 발급받습니다. macOS 기본 셸인 zsh에서 아래 명령을 실행하면 키가 화면에 표시되지 않습니다.

```zsh
read -rs 'GEMINI_API_KEY?Gemini API 키: '
export GEMINI_API_KEY
python -m flask --app backend.app gemini-check
```

`gemini-3.1-flash-lite`가 짧은 테스트 질문에 답하면 연결된 것입니다. 이 명령은 게시글이나 댓글을 전송하지 않습니다.

## 예시 데이터 넣기

예시 글과 댓글을 보려면 가상환경을 활성화한 상태에서 다음 명령을 실행합니다.

```bash
python -m flask --app backend.app seed
```

[예시 데이터](backend/seed_posts.json)는 정글 LMS 포럼에 공유된 공개 학습 글 30개와 공개 댓글 2건을 요약해 담았습니다. 각 글에 원문 링크를 남겼습니다. 명령을 다시 실행하면 이미 넣은 예시 글은 건너뜁니다. 실패하면 이번 실행에서 추가한 글과 댓글을 모두 되돌립니다.

### 공개 원문 다시 수집하기

수집 스크립트에는 Node.js 20 이상, Google Chrome, Playwright가 필요합니다. 저장소 루트에서 실행합니다.

```bash
npm install --no-save --no-package-lock playwright
node scripts/collect_seed.mjs
```

기본 실행은 `backend/seed_posts.json`의 링크에서 화면에 표시되는 본문 전체와 읽을 수 있는 공개 댓글을 수집합니다. 본문은 제목, 문단, 코드 블록 등을 텍스트로 저장합니다. 원문 30개를 모두 읽으면 Git에서 제외된 `instance/seed_posts.json`을 생성합니다. `--output /tmp/jungle-seed.json`으로 출력 위치를 지정할 수 있습니다.

수집 명령은 JSON 파일을 생성합니다. Flask의 `seed` 명령은 저장소의 `backend/seed_posts.json`을 읽고 기존 시드 글은 건너뜁니다. 기존 DB의 시드 글을 로컬 원문 파일로 갱신하는 작업은 따로 수행합니다. 화면에서 직접 쓴 글과 댓글은 SQLite에 저장합니다.

LMS 목록에서 링크를 다시 모으려면 `node scripts/collect_seed.mjs --forum`을 실행합니다. 열린 Chrome 창에서 직접 로그인하고 포럼을 연 뒤 터미널에서 Enter를 누릅니다. 이 명령은 현재 포럼 목록의 링크를 열어 공개 원문을 확인합니다.

## 자동 테스트

```bash
python -m unittest discover -s tests -v
```

테스트는 Flask 테스트 클라이언트와 임시 SQLite 파일을 사용합니다. 글·댓글 등록과 조회, 페이지 이동, 입력 검증, 작성자별 수정·삭제 권한, 예시 데이터 중복 방지와 롤백을 확인합니다.

## Day 1 설계

화면 흐름, API 응답, SQLite 구조는 [Day 1 설계 문서](DAY1_DESIGN.md)에 정리했습니다. 쿠키와 서버 권한 검사는 [작성 권한 문서](GUEST_OWNERSHIP.md)를, 전체 범위는 [16주차 과제](WEEK16_ASSIGNMENT.md)를 확인하세요.
