# AI 게시판 도우미

크래프톤 정글 16주차 과제입니다. Flask와 SQLite로 글·댓글 게시판을 만들고, Gemini를 연결해 게시글에 근거한 답변, 글쓰기 점검, 댓글 요약을 제공합니다.

## 구현한 기능

| 기능 | 현재 동작 |
| --- | --- |
| Day 1 · 게시판 | 최신순 목록을 20개씩 탐색합니다. 글·댓글을 작성, 수정, 삭제할 수 있고, 작성 권한은 서명된 세션 쿠키와 SQLite에서 확인합니다. 상세에는 Markdown 본문과 원문 링크를 표시합니다. |
| Day 2 · 검색 데이터 | 활성 글·댓글을 검색용 JSON으로 내보냅니다. 로컬에서 검증한 원문 시드는 GitHub 14건, MDN 한국어 10건, Microsoft 한국어 학습 자료 5건, Kubernetes 한국어 문서 1건입니다. |
| Day 3 · RAG | 게시글 본문과 댓글을 각각 청킹하고 Gemini의 768차원 임베딩을 JSON 인덱스에 저장합니다. 질문과 코사인 유사도가 높은 조각을 최대 5개 찾아 근거와 출처를 붙여 답합니다. |
| Day 4 · MCP | 외부 앱에서 `get_post`, `search_posts`, `suggest_tags`를 로컬 MCP 서버의 표준 입출력(`stdio`)으로 호출할 수 있습니다. |
| Day 5 · Agent | Gemini가 자유 입력을 분류하고 Python이 그 유형의 도구 순서를 실행합니다. 게시판 질문 답변, 중복 확인, 글쓰기 보조, 댓글 요약을 지원합니다. |

### RAG와 Agent의 차이

**RAG는 게시판 자료를 찾아 답변에 근거를 제공하는 기능**입니다. **Agent는 사용자 요청에 맞는 처리 흐름을 실행하는 기능**입니다. 예를 들어 게시판 질문에는 RAG를 쓰고, 특정 글의 댓글을 요약할 때는 `get_post`로 글을 바로 읽습니다. 새 글을 점검할 때는 RAG로 후보를 찾은 후 `get_post`로 상세를 확인합니다.

Agent는 Flask 안에서 MCP 서버와 같은 Python 도구 함수를 호출합니다. 외부 앱에 게시판 도구를 연결할 때 별도의 MCP 서버를 사용합니다. [RAG 구현](RAG.md) · [MCP 구현](mcp.md) · [Agent 구현](agent.md)

## 로컬 실행

Python 3.9 이상이 필요합니다. 저장소 루트에서 가상환경을 만들고 의존성을 설치합니다.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

게시판만 열려면 같은 터미널에서 Flask를 실행합니다. AI 도우미를 사용할 때는 아래 Gemini 키 설정을 먼저 완료합니다.

```bash
python -m flask --app backend.app run --port 8000
```

브라우저에서 [http://127.0.0.1:8000/](http://127.0.0.1:8000/)을 엽니다. AI 도우미는 글 목록과 페이지 번호 아래에 있습니다. 처음 실행하면 `instance/forum.sqlite3`가 생성됩니다.

## Gemini 연결 확인

[Google AI Studio](https://aistudio.google.com/apikey)에서 무료 프로젝트의 API 키를 발급받습니다. macOS 기본 셸인 zsh에서 아래 명령을 실행하면 키가 화면에 표시되지 않습니다.

```zsh
read -rs 'GEMINI_API_KEY?Gemini API 키: '
export GEMINI_API_KEY
python -m flask --app backend.app gemini-check
```

`gemini-3.1-flash-lite`가 짧은 테스트 질문에 답하면 연결된 것입니다. 이 명령은 게시글이나 댓글을 전송하지 않습니다.

키를 로컬에 저장해 쓰려면 Git에서 제외된 `instance/gemini.env`에 `export GEMINI_API_KEY='본인 키'` 형식으로 적습니다. 서버나 RAG 명령을 실행하기 전에 같은 터미널에서 `source instance/gemini.env`를 실행합니다.

## AI 기능 처음 실행하기

가상환경을 활성화하고 Gemini 키를 설정한 같은 터미널에서 실행합니다. 예시 글이 필요하면 인덱스를 만들기 전에 `seed`를 실행합니다. 기존 인덱스가 준비돼 있으면 내보내기와 빌드를 건너뛰고 Flask를 실행할 수 있습니다.

```bash
python -m flask --app backend.app seed
python -m flask --app backend.app export-rag
python -m flask --app backend.app build-rag-index
python -m flask --app backend.app run --port 8000
```

인덱스 생성은 Gemini 임베딩을 호출합니다. 중단되면 같은 빌드 명령을 실행해 캐시에 기록한 벡터를 재사용할 수 있습니다. 글·댓글의 추가와 수정, 댓글 삭제를 검색에 반영하려면 `export-rag`와 `build-rag-index`를 다시 실행합니다. 게시글 삭제는 검색 시 SQLite에서 확인해 바로 제외합니다. [인덱스 갱신과 반영 범위](RAG.md#6-게시판-변경과-검색-반영)

### 화면에서 확인하기

| 화면 | 해볼 작업 | 확인할 결과 |
| --- | --- | --- |
| [게시글 목록](http://127.0.0.1:8000/) 하단의 **게시판 AI 도우미** | “같은 파드 안에서 localhost로 통신할 수 있어?” | 관련 글이 인덱스에 있으면 답변과 출처가 표시됩니다. |
| 같은 질문 칸 | “75번 글의 댓글을 요약해줘” | `get_post`가 호출되고 댓글 요약이나 댓글 없음 안내가 나옵니다. 현재 DB의 게시글 번호로 바꿔서 확인할 수 있습니다. |
| 같은 질문 칸 | “Flask에서 SQLite 연결을 요청마다 여닫는 이유를 정리했어. 제목과 태그를 추천해줘” | `suggest_tags` 호출과 제목·태그 추천이 표시됩니다. |
| [새 글 작성](http://127.0.0.1:8000/posts/new) | 초안을 입력하고 태그 아래의 **AI로 점검** 클릭 | 유사 글, 중복 가능성, 작성 제안과 추천 제목·태그가 표시됩니다. 초안은 유지되며 **저장**을 누르면 게시됩니다. |

Agent는 한 요청에 도구를 최대 4회 실행하고, 같은 입력으로 같은 도구를 다시 실행하려는 경우 건너뜁니다. 실패 이유와 호출 도구는 화면에 표시하고, 실행 과정은 `instance/agent_runs.jsonl`에 기록합니다. [Agent 실행과 검증](agent.md#실행과-확인)

### 터미널에서 RAG 확인하기

```bash
python -m flask --app backend.app rag-embedding-check
python -m flask --app backend.app rag-search '같은 파드 안에서 localhost로 통신할 수 있어?'
python -m flask --app backend.app rag-ask '같은 파드 안에서 localhost로 통신할 수 있어?'
```

같은 질문 5개로 태그 유무의 순위 차이를 확인하려면 `build-rag-index --without-tags`로 비교 인덱스를 만든 뒤 `rag-compare-tags`를 실행합니다. [비교 방법과 결과](DAY3_RESULTS.md)

### 외부 앱에서 MCP 사용하기

Python 3.12 환경을 기준으로, 프로젝트 루트에서 MCP 전용 환경을 준비합니다.

```bash
python3.12 -m venv instance/mcp-venv
instance/mcp-venv/bin/python -m pip install -r requirements-mcp.txt
```

로컬 MCP를 지원하는 앱에서 프로젝트 루트를 작업 디렉터리로 설정하고, `instance/mcp-venv/bin/python -m backend.mcp_server`를 실행하도록 등록합니다. 앱이 서버를 실행하는 방식에서는 Flask 웹 서버를 따로 켤 필요가 없습니다. `suggest_tags`를 사용하려면 MCP 프로세스에 Gemini 키도 전달합니다. [외부 앱 연결과 도구 입력·출력](mcp.md#실행-방법)

## 예시 데이터 넣기

예시 글과 댓글을 보려면 가상환경을 활성화한 상태에서 다음 명령을 실행합니다.

```bash
python -m flask --app backend.app seed
```

[예시 데이터](backend/seed_posts.json)는 정글 LMS 포럼에 공유된 공개 학습 글 30개와 공개 댓글 2건을 요약해 담았습니다. 각 글에 원문 링크를 남겼습니다. 명령을 다시 실행하면 이미 넣은 예시 글은 건너뜁니다. 실패하면 이번 실행에서 추가한 글과 댓글을 모두 되돌립니다.

SQLite 파일과 같은 폴더에 `seed_posts_source_text.json`이 있으면 `seed` 명령은 그 파일을 우선 사용합니다. 현재 게시판에 선택한 파일과 다른 시드가 있으면 명령을 중단합니다. 출처 구성과 SQLite 반영 과정은 [Day 2 작업 기록](DAY2_DESIGN.md#검색-비교용-시드-데이터-수집)에서 확인할 수 있습니다.

### 공개 원문 다시 수집하기

수집 스크립트에는 Node.js 20 이상, Google Chrome, Playwright가 필요합니다. 저장소 루트에서 실행합니다.

```bash
npm install --no-save --no-package-lock playwright
node scripts/collect_seed.mjs
```

기본 실행은 `backend/seed_posts.json`의 링크에서 화면에 표시되는 본문 전체와 읽을 수 있는 공개 댓글을 수집합니다. 본문은 제목, 문단, 코드 블록 등을 텍스트로 저장합니다. 원문 30개를 모두 읽으면 Git에서 제외된 `instance/seed_posts.json`을 생성합니다. `--output /tmp/jungle-seed.json`으로 출력 위치를 지정할 수 있습니다.

수집 명령은 JSON 파일을 생성합니다. Flask의 `seed` 명령은 선택한 파일에서 이미 들어 있는 시드 키를 건너뜁니다. 기존 시드의 본문 갱신과 데이터셋 교체는 별도 작업입니다. 화면에서 직접 쓴 글과 댓글은 SQLite에 저장합니다.

LMS 목록에서 링크를 다시 모으려면 `node scripts/collect_seed.mjs --forum`을 실행합니다. 열린 Chrome 창에서 직접 로그인하고 포럼을 연 뒤 터미널에서 Enter를 누릅니다. 이 명령은 현재 포럼 목록의 링크를 열어 공개 원문을 확인합니다.

## 주요 API

| 메서드와 경로 | 동작 |
| --- | --- |
| `GET /api/posts?page=1` | 최신순 목록과 페이지 정보 |
| `POST /api/posts` | 글 등록과 새 글 ID 반환 |
| `GET /api/posts/<id>` | 글 상세, 댓글, 작성자 수정 권한 조회 |
| `PUT /api/posts/<id>`, `DELETE /api/posts/<id>` | 게시글 수정·삭제 |
| `POST /api/posts/<id>/comments` | 댓글 등록과 새 댓글 ID 반환 |
| `PUT /api/posts/<id>/comments/<comment_id>`, `DELETE /api/posts/<id>/comments/<comment_id>` | 댓글 수정·삭제 |
| `POST /api/agent` | 자유 입력 또는 새 글 초안을 받아 답변, 참고 글, 사용 도구를 반환 |
| `POST /api/rag/ask` | `{"question": "..."}`을 받아 답변, 근거 충분 여부, 게시글 출처 반환 |

## 로컬 파일

기본 경로는 `instance/`이며 Git에서 제외됩니다.

| 파일 | 내용 |
| --- | --- |
| `forum.sqlite3` | 게시글·댓글과 작성 권한 정보 |
| `seed_posts_source_text.json` | 전체 원문을 담은 로컬 시드 30건 |
| `rag_documents.json` | 활성 글과 댓글의 검색용 스냅숏 |
| `rag_index.json`, `rag_index_without_tags.json` | 태그 포함·제외 검색 인덱스 |
| `rag_embedding_cache.sqlite3` | 완료한 임베딩을 재사용하는 캐시 |
| `rag_tag_comparison.md` | 실제 질문 5개의 양쪽 검색 순위와 태그 포함 인덱스의 답변 |
| `agent_runs.jsonl` | Agent 요청 유형, 도구 호출 순서, 결과와 종료 상태 |

## 테스트와 검증

```bash
python -m unittest discover -s tests -v
python -m unittest discover -s tests -p 'test_agent.py' -v
```

전체 자동 테스트는 임시 SQLite에서 게시판 권한과 CRUD, 시드, RAG, MCP 도구 및 Agent를 확인합니다. 실제 Gemini와 브라우저로는 파드 통신 질문의 근거 답변과 출처, 초안 중복 점검, 초안 유지와 저장 흐름을 검증했습니다. 공개 원문 시드 30건으로 만든 Day 3 인덱스에서 448개 조각을 확인했습니다. 전체 본문·댓글 비교와 MCP 프로토콜 호출 결과는 상세 문서에 남겨 두었습니다. [Day 3 실험](DAY3_RESULTS.md) · [MCP 검증](mcp.md#구현-검증-기록) · [Agent 검증](agent.md#검증-기록)

## 상세 문서

- [게시판 동작과 Day 1 검증](DAY1_DESIGN.md) · [작성 권한과 쿠키](GUEST_OWNERSHIP.md)
- [Day 2 Gemini 연결, 시드와 검색 문서](DAY2_DESIGN.md)
- [RAG 구현과 실행 방법](RAG.md)
- [MCP 도구와 외부 앱 연결](mcp.md)
- [Agent 구현과 시연](agent.md) · [Day 5 설계 결정](DAY5_DESIGN.md)
- [16주차 과제 명세](WEEK16_ASSIGNMENT.md)
