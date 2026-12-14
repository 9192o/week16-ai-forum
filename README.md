# AI 게시판 도우미

크래프톤 정글 16주차 과제입니다. Flask가 HTML과 JSON API를 제공하고, 브라우저는 JavaScript의 `fetch`로 API를 호출합니다. 글과 댓글은 SQLite에 저장합니다.

## Day 1 · 게시판

- **목록과 상세**에서 최신 글을 20개씩 탐색하고, 목록 하단의 페이지 번호로 이동할 수 있습니다. 상세 화면은 Markdown 본문을 제목·표·코드 블록으로 렌더링하고 원문 링크를 새 탭으로 엽니다.
- **글과 댓글 작성** 시 입력 오류를 입력칸 아래에 표시하고 작성 중인 내용을 유지합니다. 저장된 새 글의 상세로 이동하며, 새 댓글은 상세 목록 맨 위에 표시합니다.
- **수정과 삭제**는 Flask의 서명된 세션 쿠키와 SQLite에 저장된 작성자 정보를 대조해 권한을 확인합니다. 글은 별도 화면에서, 댓글은 해당 자리에서 수정합니다. 삭제된 글은 목록에서 빠지고 기존 상세 주소에는 삭제 안내와 남아 있는 댓글이 표시됩니다. 삭제된 댓글은 상세 화면에서 숨깁니다.
- **Markdown 미리보기**는 저장된 본문을 브라우저에서 렌더링합니다. MDN 전용 매크로를 읽을 수 있는 문구로 표시하고, 문서 내부 링크를 해당 제목에 연결합니다. 외부 이미지와 원문 링크도 표시합니다.
- **뒤로 가기**로 브라우저가 이전 목록이나 상세 화면을 복원하면 API에서 최신 상태를 다시 가져옵니다.

## Day 2 · Gemini 연결과 검색 문서

- Gemini 무료 프로젝트에서 `gemini-3.1-flash-lite` 테스트 호출을 확인했습니다.
- 요약 자료를 재사용 가능한 한국어 원문으로 교체했습니다. 현재 로컬 시드 30건은 GitHub 기술 자료 14건, MDN 한국어 10건, Microsoft 한국어 학습 자료 5건, 쿠버네티스 한국어 문서 1건입니다. 전체 본문, 원문 링크, 라이선스 정보를 `instance/seed_posts_source_text.json`에 기록했습니다.
- SQLite의 활성 게시글을 글 한 건당 JSON 항목 하나로 내보냅니다. 제목·본문·태그·활성 댓글을 담고, 게시판 상세 주소와 외부 원문 주소를 따로 보관합니다. 작성자 닉네임과 삭제된 글·댓글은 검색 문서에서 제외합니다.

## Day 3 · 게시글 RAG

1. **청킹.** 게시글 Markdown을 소제목과 문단 기준으로 나눕니다. 조각은 1,000자 목표, 최대 1,500자이며, 같은 절을 나눌 때 직전 문단을 최대 150자까지 겹칩니다. 긴 코드 블록과 표는 줄을 기준으로 나누고 코드 펜스와 표 머리글을 유지합니다. 댓글은 본문과 별도 조각으로 처리하고 원래 글 ID를 붙입니다.
2. **임베딩.** Gemini의 `gemini-embedding-2`가 조각마다 768차원 벡터를 만듭니다. 현재 로컬 인덱스에는 전체 본문 시드 30건의 조각 448개가 있습니다. 같은 모델과 입력으로 만든 벡터는 캐시에서 불러옵니다.
3. **검색.** 질문을 같은 모델로 임베딩하고, SQLite에서 삭제된 글의 조각을 제외한 뒤 코사인 유사도 상위 5개를 선택합니다.
4. **답변과 출처.** 관련 조각과 질문을 Gemini에 전달합니다. 근거가 부족하면 안내문과 빈 출처 목록을 반환합니다. 같은 글의 조각이 여러 개 쓰여도 게시글 ID 기준으로 출처를 한 번만 표시합니다.
5. **인덱스 갱신.** 글·댓글 저장과 임베딩 실행을 분리했습니다. 검색에 반영할 때 `export-rag`와 `build-rag-index`를 순서대로 실행합니다. 새로 생겼거나 임베딩 입력이 달라진 조각만 다시 요청합니다. 글 본문 수정과 댓글 삭제도 다음 인덱스 갱신 때 반영합니다.

Flask와 SQLite를 유지하면서 청킹, 캐시, 검색 순위, 근거 구성은 Python 코드로 직접 구현했습니다. 임베딩과 답변 생성에 Gemini API를 사용합니다. MCP 도구와 Agent는 각각 Day 4, Day 5 범위입니다.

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

## RAG 검색 문서 내보내기

```bash
python -m flask --app backend.app export-rag
```

현재 게시판에서 삭제되지 않은 글과 댓글을 읽어 `instance/rag_documents.json`에 저장합니다. 게시글의 상세 주소와 외부 원문 주소가 포함됩니다. 최신 게시글을 반영하려면 명령을 다시 실행하세요.

### 임베딩 확인과 인덱스 생성

`GEMINI_API_KEY`를 설정한 같은 터미널에서 두 명령을 실행합니다.

```bash
python -m flask --app backend.app rag-embedding-check
python -m flask --app backend.app build-rag-index
```

첫 명령은 예시 문장과 질문의 유사도를 출력합니다. 두 번째 명령은 내보낸 게시글의 검색용 텍스트를 Gemini에 보내고 `instance/rag_index.json`을 만듭니다. 기본 요청 간격은 16초입니다. 일시적인 HTTP 429는 대기 후 최대 두 번 다시 시도합니다. 제한이 계속되거나 연결이 끊기면 같은 명령을 다시 실행하세요. 완료한 벡터를 재사용합니다. 태그가 빠진 인덱스를 비교용으로 만들려면 `build-rag-index --without-tags`를 실행하세요.

### 게시글에 질문하기

Gemini API 키가 설정된 터미널에서 Flask를 실행한 뒤 목록 하단의 **게시판 AI 도우미**를 사용합니다. 답변에 쓰인 게시글은 상세 주소와 원문 링크를 한 번씩 표시합니다. 터미널에서 같은 흐름을 실행할 수도 있습니다.

```bash
python -m flask --app backend.app rag-ask '같은 파드 안에서 localhost로 통신할 수 있어?'
```

답변 생성 전에 검색된 조각만 확인하려면 `rag-search`를 사용합니다. 태그 포함·제외 인덱스를 같은 질문 5개로 비교할 때는 아래 명령을 실행합니다.

```bash
python -m flask --app backend.app rag-search '같은 파드 안에서 localhost로 통신할 수 있어?'
python -m flask --app backend.app build-rag-index --without-tags
python -m flask --app backend.app rag-compare-tags
```

### 로컬 파일

기본 경로는 `instance/`이며 Git에서 제외됩니다.

| 파일 | 내용 |
| --- | --- |
| `forum.sqlite3` | 게시글·댓글과 작성 권한 정보 |
| `seed_posts_source_text.json` | 전체 원문을 담은 로컬 시드 30건 |
| `rag_documents.json` | 활성 글과 댓글의 검색용 스냅숏 |
| `rag_index.json`, `rag_index_without_tags.json` | 태그 포함·제외 검색 인덱스 |
| `rag_embedding_cache.sqlite3` | 완료한 임베딩을 재사용하는 캐시 |
| `rag_tag_comparison.md` | 실제 질문 5개의 양쪽 검색 순위와 태그 포함 인덱스의 답변 |

## 주요 API

| 메서드와 경로 | 동작 |
| --- | --- |
| `GET /api/posts?page=1` | 최신순 목록과 페이지 정보 |
| `POST /api/posts` | 글 등록과 새 글 ID 반환 |
| `GET /api/posts/<id>` | 글 상세, 댓글, 작성자 수정 권한 조회 |
| `PUT /api/posts/<id>`, `DELETE /api/posts/<id>` | 게시글 수정·삭제 |
| `POST /api/posts/<id>/comments` | 댓글 등록과 새 댓글 ID 반환 |
| `PUT /api/posts/<id>/comments/<comment_id>`, `DELETE /api/posts/<id>/comments/<comment_id>` | 댓글 수정·삭제 |
| `POST /api/rag/ask` | `{"question": "..."}`을 받아 답변, 근거 충분 여부, 게시글 출처 반환 |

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

## 자동 테스트

```bash
python -m unittest discover -s tests -v
```

테스트는 Flask 테스트 클라이언트와 임시 SQLite 파일을 사용합니다. 게시판의 등록·조회·수정·삭제, 페이지 이동, 입력 검증, 권한, 시드 중복 방지와 롤백을 확인합니다. 검색 쪽은 문서 내보내기, 청킹, 임베딩 요청과 재시도, 캐시 재사용, 삭제된 글 제외, 출처 중복 제거와 근거 부족 응답도 확인합니다.

## 실제 검증 결과

- **검색과 답변.** 파드의 localhost 통신 질문은 파드 네트워킹 조각이 0.8025로 1위였고, 답변에는 쿠버네티스 파드 글이 출처로 한 번 표시됐습니다. 게시판에 관련 자료가 없는 한양 쌀값 질문에서는 근거 부족을 안내했습니다.
- **태그 비교.** 실제 질문 5개를 두 인덱스에 동일하게 입력했습니다. 관련 자료가 있는 4개 질문은 태그 유무와 관계없이 기대 게시글이 1위였고, 일부 하위 순위가 달라졌습니다. [Day 3 실험 기록](DAY3_RESULTS.md)
- **댓글 검색.** DB 복사본에 테스트 댓글을 달고 갱신하니 조각 수가 448개에서 449개로 늘었습니다. 댓글에만 나온 실습 별칭을 물었을 때 댓글 조각이 0.8499로 1위였고, 답변은 원래 게시글 `/posts/75`를 출처로 반환했습니다. 실제 DB와 검색 인덱스는 그대로 보존했습니다.

## 작업 기록과 설계

- [RAG 구현 상세](RAG.md)
- [Day 1 — 게시판 구현과 검증](DAY1_DESIGN.md)
- [Day 2 — Gemini 연결, 시드 수집, 검색 문서 설계](DAY2_DESIGN.md)
- [Day 3 — RAG 완료 기준, 태그 비교, 실행 방법](DAY3_RESULTS.md)
- [작성 권한 문서](GUEST_OWNERSHIP.md) · [16주차 과제](WEEK16_ASSIGNMENT.md)
