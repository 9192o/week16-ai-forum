# RAG 기능 명세

**진행 상태** · 구현·검증 티켓 9/9 완료 · [검색·질의응답 평가와 품질 한계](rag-evaluation/README.md)

[프로젝트 목표](./GOAL.md)의 Day 2·3 범위다. 검증에는 [Day 1에서 적재한 CS1QA 게시글과 댓글](./FEATURES_FORUM.md)을 사용한다. 시드에는 학생 질문 2,770건과 조교 답변 2,770건이 있다.

| 단계 | 완료 기준 |
| --- | --- |
| Day 2 · 로컬 모델 연결과 검색 문서 준비 | FastAPI에서 임베딩·답변 서버를 호출하고 게시글과 댓글을 청크로 변환할 수 있다. |
| Day 3 · 유사 글 검색과 질의응답 | 유사 게시글과 원문 발췌를 검색할 수 있다. 질문에 항목별 근거가 있는 한국어 답변을 반환하고, 근거가 부족하면 이를 안내한다. |

## 실행 환경과 모델

| 역할 | 모델 | GGUF 파일 크기 |
| --- | --- | ---: |
| 게시판 임베딩 | [Qwen3-Embedding-4B `Q4_K_M`](https://huggingface.co/Qwen/Qwen3-Embedding-4B-GGUF/tree/main) | 2.50 GB |
| 한국어 답변 | [EXAONE 3.5 2.4B Instruct `Q4_K_M`](https://huggingface.co/LGAI-EXAONE/EXAONE-3.5-2.4B-Instruct-GGUF/tree/main) | 1.64 GB |
| Day 5 Agent 오케스트레이션 | [LFM3-1.7B `Q4_K_M`](https://huggingface.co/LiquidAI/LFM3-1.7B-GGUF/tree/main) | 1.10 GB |

- FastAPI와 별도로 `llama.cpp` 임베딩 서버와 답변 서버를 띄운다. FastAPI는 OpenAI Python SDK로 모델 서버를 호출하고, 임베딩에는 `/v1/embeddings`를 사용한다. 임베딩은 GPU가 기본이며 CPU도 선택할 수 있다.
- 사전학습 모델을 사용한다. 청킹, 인덱스 갱신, 검색, 근거 구성과 답변 호출은 백엔드에서 직접 구현한다. 벡터는 SQLite BLOB에 저장하고 NumPy로 코사인 유사도를 계산한다.
- RTX 5070 Ti 12GB VRAM, RAM 32GB, Ryzen AI 350에서 로컬 모델 호출, 임베딩 CPU 모드, 두 모델 동시 실행 시 피크 VRAM과 응답 시간을 확인한다. 로컬 설정을 Docker Compose로 옮겨 모델 연결과 GPU 사용을 다시 확인한다.
- Day 5에는 LFM3를 연결해 요청 분류와 도구 선택을 검증한다. 세 모델의 GGUF 파일 합계는 5.24 GB이며, 실행 시 피크 VRAM은 별도로 측정한다.

### 로컬 모델 서버 실행

두 GGUF 파일을 `models/`에 두고, 해당 폴더에서 CMD 창을 모델별로 하나씩 연다. 검증 장비에서는 `llama-server --list-devices`에 RTX 5070 Ti가 `Vulkan0`으로 표시됐다. 다른 환경에서는 장치 이름을 확인해 `--device` 값을 맞춘다.

```cmd
llama-server -m ".\Qwen3-Embedding-4B-Q4_K_M.gguf" --embedding --pooling last --device Vulkan0 -ngl 99 -c 2048 --host 127.0.0.1 --port 8081
```

```cmd
llama-server -m ".\EXAONE-3.5-2.4B-Instruct-Q4_K_M.gguf" --device Vulkan0 -ngl 99 -c 2048 --host 127.0.0.1 --port 8082
```

임베딩을 CPU로 실행할 때는 첫 명령의 `--device Vulkan0 -ngl 99`를 `--device none -ngl 0`으로 바꾼다. 각각 `/health`에서 `{"status":"ok"}`를 확인한다.

| 백엔드 환경변수 | 기본값 |
| --- | --- |
| `EMBEDDING_MODEL_URL` | `http://127.0.0.1:8081/v1` |
| `RAG_MODEL_URL` | `http://127.0.0.1:8082/v1` |
| `EMBEDDING_MODEL_ID` | `.\Qwen3-Embedding-4B-Q4_K_M.gguf` |
| `RAG_MODEL_ID` | `.\EXAONE-3.5-2.4B-Instruct-Q4_K_M.gguf` |

기본 명령으로 실행하면 백엔드 기본값을 쓸 수 있다. 주소나 모델 별칭을 변경하면 백엔드를 시작할 CMD에서 `set "환경변수=값"`으로 설정한다. 모델 ID는 각 서버의 `/v1/models` 응답에서 확인한다.

## 검색 문서와 청킹

| 검색 문서 | 임베딩 입력 | 원문 연결 |
| --- | --- | --- |
| 게시글 | 제목, 태그, 본문 청크 | `post_id` |
| 댓글 | 원본 게시글 제목, 해당 댓글의 본문 청크 | `post_id`, `comment_id` |

1. 게시글과 각 댓글은 각각 검색 문서로 만든다. 댓글이 여러 개 달리거나 비슷한 답변이 있어도 각 댓글의 원문 ID를 유지한다.
2. 초기 청크 상한은 **512토큰**, 인접 청크의 겹침은 **0**으로 둔다. 짧은 설명과 인접 코드는 한 청크에 담고, 한도를 넘으면 설명과 코드 사이에서 먼저 나눈다.
3. 긴 설명은 문단·문장, 긴 코드는 함수·클래스 경계를 우선한다. 필요하면 빈 줄과 줄 경계에서 나누고, 미완성 코드에도 적용한다.
4. 청크에 원문 위치를 남긴다. 답변에 추가 문맥이 필요하면 인접 설명이나 코드를 원문에서 가져온다. 프롬프트 예산에 들어가면 코드 블록 전체를 전달할 수 있다.
5. 질의와 문서 벡터는 동일한 모델과 설정을 사용한다. 모델 또는 임베딩 설정을 바꾸면 기존 문서 벡터를 다시 생성한다.

## 검색 인덱스 갱신

기존 로컬 DB에는 `backend`에서 `uv run --no-sync python -m app.db`를 다시 실행해 대기 테이블을 추가한다.

게시글과 댓글을 작성·수정·삭제할 때, 원문 변경과 같은 SQLite 트랜잭션에서 `rag_index_jobs`에 게시글당 대기 항목 하나를 기록한다. 댓글 변경도 소속 게시글의 `post_id`로 기록한다. 변경마다 새 UUID를 `version`에 넣고, `retry_count`와 `next_attempt_at`을 초기화해 즉시 시도할 수 있게 한다. 갱신 시 입력이 같은 청크는 기존 벡터를 재사용한다.

백그라운드 루프는 재시도 시각이 지난 항목을 찾아 원문과 버전을 읽고, 임베딩은 트랜잭션 밖에서 호출한다. 완료되면 같은 쓰기 트랜잭션 안에서 버전을 다시 확인하고, 일치할 때 벡터 교체와 대기 항목 제거를 함께 커밋한다. 버전이 바뀌었으면 계산 결과를 버리고 최신 대기 항목을 다음 순회에서 처리한다. 임베딩이 실패하면 다음 재시도 시각을 기록하고 대기 항목을 유지한다.

워커는 FastAPI와 함께 시작하고 종료한다. 현재 설정의 초기 인덱스가 준비되면 대기 항목을 처리한다. 처리할 항목이 없으면 1초 후 다시 확인한다. 실패 후 대기는 1초부터 두 배씩 늘려 최대 300초로 제한한다. 다음 실행에서는 SQLite에 남은 대기 항목을 이어서 처리한다.

`rag_searchable_chunks` 뷰는 원문이 삭제됐거나 갱신을 기다리는 게시글의 벡터를 검색 후보에서 제외한다. 이렇게 하면 갱신 중인 글에 이전 댓글의 벡터가 연결되는 일을 막을 수 있다. 게시글이 삭제돼도 대기 항목은 남아 있어야 하므로 `rag_index_jobs.post_id`에는 외래 키를 두지 않는다. 갱신 루프는 변경 버전을 확인한 뒤 벡터 제거와 대기 항목 제거를 함께 반영한다.

## 검색과 답변 생성

### 유사 글 검색

1. 게시글·댓글의 청크를 함께 비교한다. 청크 유사도 순으로 서로 다른 `post_id`를 최대 **5개** 선택한다. 게시글 순서는 그 게시글에서 가장 높은 청크 유사도를 따른다.
2. 게시글당 카드 하나를 만들고, 본문과 댓글이 모두 검색됐으면 각 유형의 최상위 발췌를 하나씩 담는다. 한 유형만 검색됐으면 그 유형의 최상위 발췌를 하나 담는다.
3. 최소 유사도 기준을 통과한 게시글만 반환한다. 통과한 글이 없으면 빈 목록을 반환한다. 기준값은 Day 3 실측으로 정하고, 유사도 점수는 평가 기록에 사용한다.

### 근거 기반 질의응답

1. 초기 검색은 게시글·댓글을 통틀어 코사인 유사도 상위 **5개 청크**를 사용한다. 직접 검색된 근거를 우선 담는다.
2. 본문만 검색된 게시글에는 해당 글의 댓글 중 유사도가 가장 높은 청크 **최대 1개**를 보강 후보로 추가한다. 처음 계산한 점수를 재사용하고, 실제로 질문에 답할 근거가 있는지 확인한다. 직접 검색된 댓글은 원본 게시글에 연결한다.
3. 남은 프롬프트 예산 내에서 원문 설명이나 인접 코드를 보강한다. 앞 댓글을 참조하는 답변에 필요한 문맥의 범위는 Day 3에 확인한다.
4. 서버는 모델에 전달하는 원문 구간마다 요청 내 근거 ID를 부여한다. EXAONE은 한국어 주장과 해당 근거 ID·인용문을 구조화해 반환한다. 별도의 코드 예시는 사용자가 요청했을 때 포함한다.
5. 서버는 근거 ID가 이번 요청에 포함됐는지와 인용문이 해당 원문에 있는지를 확인한 후 답변을 조립한다. 게시글 ID와 제목은 서버의 원문 정보에서 가져온다. 인용문이 주장 자체를 뒷받침하는지는 [Day 3 검증](#day-3-검증)에서 평가한다.

초기 최소 유사도는 유사 글 검색과 같은 `0.5`다. 그 기준을 통과한 상위 5개 청크를 먼저 담고, 본문만 검색된 글의 최고 점수 댓글을 추가 후보로 삼는다. 직접 찾은 청크와 보강할 원문은 같은 SQLite 읽기 트랜잭션에서 가져온다. EXAONE 호출 전에는 읽기 트랜잭션을 닫는다.

EXAONE 토크나이저로 프롬프트 길이를 확인하고 서버의 컨텍스트에서 답변용 768토큰과 채팅 템플릿 여유를 확보한다. 남은 공간에 직접 검색 청크, 원본 질문의 일부, 인접 설명·코드를 담는다. 질문과 근거가 모델 설정에 들어가지 않으면 `502 model_bad_response`를 반환한다. 입력 허용 길이 4,000자는 HTTP 입력 기준이며, 긴 질문을 다루는 실행 환경에서는 두 모델 서버의 컨텍스트 설정도 확인한다. 답변 생성 요청의 제한 시간은 60초이며 임베딩 요청은 기존 30초를 사용한다.

## API 계약

| API | 요청 | 최대 길이 | 역할 |
| --- | --- | ---: | --- |
| `POST /api/rag/search` | `query` 문자열 | 1,000자 | 사용자 질의와 유사한 게시글과 원문 발췌를 반환한다. |
| `POST /api/rag/ask` | `question` 문자열 | 4,000자 | 질문을 검색하고 근거 기반 답변과 항목별 출처를 반환한다. |

두 요청 모두 문자열 필드 하나를 받는다. 앞뒤 공백을 제거한 뒤 빈 문자열과 최대 길이를 초과한 입력을 검증 오류로 처리한다. 언어, 오류 이름, 주제 등 검색에 필요한 맥락은 해당 문자열에 함께 표현한다.

게시판 상단 **게시판 AI**에서 **유사 글 검색** 또는 **질의응답**을 선택하고 실행한다. 결과의 게시글 제목이나 답변 출처를 누르면 기존 게시글 상세 화면이 열린다. **목록으로** 돌아오면 실행한 결과를 다시 확인할 수 있다. Day 5에는 두 기능을 Agent가 선택할 수 있는 도구로 연결한다. Agent 도구와 HTTP API는 동일한 백엔드 검색·질의응답 로직을 호출한다.

### 유사 글 검색 응답

`/search`의 정상 응답은 `mode`, `fallback_reason`, `results`를 포함한다. `mode`는 `semantic` 또는 `keyword`다. `fallback_reason`은 의미 검색 결과에서 `null`이고, 키워드 전환 시 `index_preparing`, `model_unavailable`, `model_timeout` 중 하나다. `results`는 최대 5개의 게시글 카드 목록이며, 각 카드는 `post_id`, `post_title`, `excerpts`를 포함한다.

로컬 API의 Swagger UI(`/docs`)에서 **RAG → POST /api/rag/search → Try it out**을 열고 다음 요청을 실행할 수 있다.

```json
{"query": "파이썬 리스트 끝에 원소 하나를 추가하려면 어떻게 하나요?"}
```

Swagger의 응답 예시에는 의미 검색 결과와 빈 목록, 세 가지 키워드 전환 사유, 빈 검색어와 길이 초과 입력의 `422`가 있다. 키워드가 제목에만 일치하면 해당 카드의 `excerpts`는 빈 배열이다.

**초기 인덱싱 중 동작** — 의미 검색 인덱스를 처음 준비하는 동안 `POST /api/rag/search`는 기존 게시판 키워드 검색 로직으로 자동 전환해 결과를 최대 5개 반환한다. 화면에 의미 검색 준비 중임과 현재 목록이 키워드 검색 결과임을 표시할 수 있도록 응답에 검색 방식과 준비 상태를 포함한다. `POST /api/rag/ask`는 이 기간에 HTTP `503`과 검색 데이터 준비 중 안내를 반환한다. 첫 인덱스 준비가 끝난 뒤 게시글이나 댓글을 개별 갱신하는 동안에는 기존 의미 검색을 계속 사용한다.

**임베딩 서버 일시 장애** — 인덱스 준비 후에도 임베딩 서버에 일시적으로 연결할 수 없거나 응답을 기다리다 시간 초과가 발생하면 `/search`는 키워드 결과를 반환한다. 응답에 전환 사유를 포함해 화면에서 초기 준비 중 안내와 구분한다. `/ask`는 모델 서버 오류로 처리한다.

### 질의응답 결과

`POST /api/rag/ask`가 요청을 정상 처리한 경우 HTTP `200`으로 답변 상태를 반환한다.

| `status` | 기준 |
| --- | --- |
| `answered` | 질문의 핵심에 답할 근거를 확보했다. |
| `partial` | 질문 일부에만 답할 근거를 확보했다. 근거가 있는 부분을 출처와 함께 답하고, 확인하지 못한 부분을 명시한다. |
| `insufficient_evidence` | 검색한 게시글과 댓글에서 질문의 핵심에 답할 근거를 확보하지 못했다. |

`/ask`의 정상 응답은 `status`, `items`, `message`를 포함한다. `items`는 답변 항목과 각 항목에 연결된 근거 발췌 목록이다. `message`는 답하지 못한 부분이나 근거 부족을 안내하며, 안내가 없는 경우 `null`을 사용한다. `partial`은 근거 있는 `items`와 안내를 함께 반환하고, `insufficient_evidence`는 빈 `items`와 안내를 반환한다.

각 항목은 `kind`, `text`, `excerpts`를 갖는다. 전달한 원문 구간에서 인용을 하나도 확인하지 못하면 해당 항목을 제외한다. 일부 항목이 남으면 `partial`, 모두 제외되면 `insufficient_evidence`로 반환한다.

Swagger UI의 **RAG → POST /api/rag/ask → Try it out**에서 아래 요청 예시를 선택해 실행할 수 있다. 두 로컬 모델 서버와 초기 인덱스가 준비된 상태에서 시드 게시판을 사용한다.

| 요청 예시 | 시드 DB 확인 결과 |
| --- | --- |
| `tuple은 어떻게 list에 append 하나요?` | `answered` · 튜플을 인자로 전달하라는 답변과 조교 댓글 인용을 받았다. |
| `파이썬 리스트에 튜플 하나를 추가하는 방법과 서울의 내일 날씨를 각각 알려줘.` | `partial` · 튜플 추가 방법에 대해 원문 인용이 있는 답변을 받았다. |
| `서울의 내일 날씨는 어떤가요?` | `insufficient_evidence` · 빈 `items`와 근거 부족 안내를 받았다. |

**Responses**에서 `200`의 세 가지 응답 예시를 선택할 수 있다. 실제 답변의 표현과 선택되는 인용은 모델 출력에 따라 달라질 수 있다.

`items[].kind`는 다음 네 값으로 제한한다. 필요한 항목만 반환하고 항목마다 검증 가능한 출처와 발췌를 연결한다.

| `kind` | 내용 |
| --- | --- |
| `explanation` | 개념이나 코드 동작 설명, 코드 비교, 실행 결과 해석, 과제 요구사항 확인 |
| `cause` | 오류나 예상과 다른 동작이 발생한 원인 |
| `solution` | 해결 방향이나 구체적인 수정 제안 |
| `code_example` | 사용자가 요청한 별도의 코드 예시 |

초기 항목은 CS1QA 시드 전체의 질문 유형 분포와 유형별 발췌 5건씩 총 30건을 검토해 정했다.

### 오류 응답

`/ask` 오류 응답은 다음 기준을 따른다.

| HTTP 상태 | 오류 코드 | 조건 |
| --- | --- | --- |
| `503` | `index_preparing` | 첫 의미 검색 인덱스가 아직 준비되지 않았다. |
| `502` | `model_unavailable` | 임베딩 또는 답변 모델 서버에 연결할 수 없다. |
| `502` | `model_bad_response` | 모델 서버가 보낸 응답을 요청 처리에 사용할 수 없다. |
| `504` | `model_timeout` | 정해진 시간 안에 모델 서버 응답을 받지 못했다. |

RAG 서비스 오류 응답 본문은 `{"detail":{"code":"model_timeout","message":"질문에 답하는 데 시간이 초과됐어요. 잠시 뒤 다시 시도해 주세요."}}` 형태로 반환한다. `detail.code`는 오류 코드이고 `detail.message`는 사용자 안내다. 요청 입력 검증에는 백엔드의 공통 검증 오류 응답을 사용한다.

Swagger에서 `502`의 두 오류 코드와 `503`·`504` 응답 예시를 확인할 수 있다. `422`에는 `question` 누락, 빈 질문, 4,000자 초과, 추가 필드 예시가 있다. 입력 오류의 `detail`은 각 항목에 `loc`, `msg`, `type`을 담은 배열이다.

`/search`에서 키워드 전환에 성공하면 HTTP `200`으로 결과와 전환 사유를 반환한다.

### 공통 원문 발췌

`/search`의 게시글 카드와 `/ask`의 답변 항목에 붙이는 발췌는 `post_id`, `post_title`, `comment_id`, `excerpt`를 공통으로 사용한다. 게시글 본문 발췌의 `comment_id`는 `null`이고 댓글 발췌에는 실제 댓글 ID를 넣는다. 발췌와 출처 정보는 서버가 확인한 원문 구간에서 가져온다. 화면은 검색 카드 또는 답변 항목 아래에 연결된 발췌를 보여주고, 게시글 제목을 원문 링크로 표시한다.

## Day 3 검증

내부 검증 질문은 **50개**를 목표로 한다. 조정용 20개로 설정을 비교하고, 설정을 고른 뒤 최종 확인용 30개를 실행한다. 실행을 마친 확인용 사례 중 대표 5개를 제출용으로 고른다.

| 용도 | `answered` | `partial` | `insufficient_evidence` | 합계 |
| --- | ---: | ---: | ---: | ---: |
| 조정용 | 12 | 4 | 4 | 20 |
| 최종 확인용 | 18 | 6 | 6 | 30 |

한국어 표현을 바꾼 질문, Python 함수명이나 오류 메시지가 있는 질문, 관련 글은 있으나 답변 근거가 부족한 질문, 게시판 범위 밖 질문을 포함한다. 답할 수 있는 질문에는 기대 게시글 ID와 핵심 근거를, 부분 답변 질문에는 근거가 부족한 부분도 기록한다. 같은 게시글이나 문제의 질문 변형은 같은 세트에 둔다.

| 검증 대상 | 비교 방법 |
| --- | --- |
| 검색 품질 | 같은 질의로 `k=3·5·10`을 비교한다. 기대 게시글과 실제 해결 근거가 검색됐는지 기록하고, 관련 글이 있는 질의와 없는 질의의 유사도 분포로 최소 점수 기준을 정한다. 모호한 게시글 제목 때문에 댓글을 놓치면 댓글 임베딩에 질문 일부를 추가하는 방식을 비교한다. |
| 청킹과 결과 다양성 | 512토큰에서 설명과 관련 코드가 자주 분리돼 근거를 놓치면 같은 질의로 1,024토큰을 비교한다. 같은 글의 청크가 상위를 차지해 다른 출처가 빠지면 게시글별 선별이나 MMR을 비교한다. |
| 원문 보강 | 검색 결과와 입력 토큰 예산을 고정하고 보강 없음, 1위 게시글 우선, 여러 글에 소량 보강을 비교한다. 원인·해결 방향·출처가 맞는지 보고 보강 범위와 토큰 예산을 정한다. |
| 답변·유보 | 답할 수 있는 범위와 응답 상태가 일치하는지 확인한다. 같은 질문과 근거에서 코드 예시 조건부 포함과 기본 포함을 비교해 정확성, 출처 일치와 답변 분량을 확인한다. |
| 주장과 인용의 연결 | 충분한 근거, 관련 있지만 불충분한 근거, 주장과 모순되는 근거를 사람이 판정하고 NLI 판정과 비교한다. 결과를 보고 응답 흐름에 의미 검사를 추가할지 정한다. [ALCE](https://aclanthology.org/2023.emnlp-main.398/), [RAGChecker](https://proceedings.neurips.cc/paper_files/paper/2024/hash/27245589131d17368cccdfa990cbf16e-Abstract.html) |
| 실행과 오류 처리 | 시드 임베딩 시간, 질의 임베딩 시간, 피크 VRAM, GPU·CPU 동작, 백그라운드 재시도와 동시 수정, 키워드 전환 및 오류 응답을 확인한다. |

## 구현 티켓

게시글·댓글 CRUD, 게시판 키워드 검색과 CS1QA 시드 생성·적재를 재사용한다. 로컬 모델 연동, 게시글·댓글 청킹, 벡터 인덱스 구축·자동 갱신, 의미 검색과 근거 기반 질의응답 API 및 게시판 화면을 검증했다. Compose에서 두 모델과 웹앱을 함께 실행하고, 검색 결과와 생성 답변을 별도로 판정했다.

| 티켓 | 단계 | 작업 | 선행 티켓 | 상태 | 완료 기준 |
| --- | --- | --- | --- | --- | --- |
| RAG-01 | Day 2 | 로컬 모델 서버와 FastAPI 연결 | — | 완료 | FastAPI 검증 요청에서 Qwen 임베딩과 EXAONE 답변을 받았다. Qwen CPU 모드와 두 모델의 GPU 동시 실행을 확인했다. |
| RAG-02 | Day 2 | 게시글·댓글 청킹 | RAG-01 | 완료 | 게시글과 각 댓글을 독립적으로 청킹하고 원문 ID와 문자 위치를 기록했다. 일반 게시글과 시드로 설명·코드 경계, 토큰 상한, 겹침 없는 원문 복원을 확인했다. |
| RAG-03 | Day 3 | 초기 벡터 인덱스 구축 | RAG-02 | 완료 | 로컬 시드 전체에서 벡터 9,890개를 저장하고 준비 상태를 확인했다. 같은 설정으로 재실행했을 때 임베딩 호출 없이 같은 벡터를 재사용했다. 설정 변경 시 재구축은 임시 DB 테스트로 확인했다. |
| RAG-04 | Day 3 | 변경 감지와 백그라운드 갱신 | RAG-03 | 완료 | 글·댓글 CRUD가 대기 항목을 같은 트랜잭션에 기록하고, FastAPI 워커가 최신 버전만 반영한다. 실패 후 재시도와 재시작 후 재개, 글 제목 변경에 따른 댓글 벡터 갱신, 삭제된 원문의 검색 후보 제외를 검증했다. |
| RAG-05 | Day 3 | 의미 검색과 `/api/rag/search` | RAG-04 | 완료 | NumPy 코사인 유사도로 게시글·댓글 청크를 함께 검색한다. 서로 다른 게시글 최대 5개와 글당 발췌 최대 2개를 반환한다. 초기 준비 중·임베딩 연결 실패·시간 초과의 키워드 전환을 검증했다. |
| RAG-06 | Day 3 | 근거 기반 질의응답과 `/api/rag/ask` | RAG-05 | 완료 | 상위 5개 청크와 필요한 원문 문맥으로 한국어 답변을 만든다. 로컬 Qwen·EXAONE에서 3가지 답변 상태와 원문 인용을 확인했고, 자동 테스트로 인용 검증과 오류 응답을 확인했다. |
| RAG-07 | Day 3 | 검색·질의응답 화면 | RAG-05, RAG-06 | 완료 | 브라우저에서 검색 카드·답변 항목·근거 발췌와 원문 이동·복귀를 확인했다. 빈 결과, 부분 답변, 근거 부족, 준비 중·키워드 전환·장애 안내를 검증했다. |
| RAG-08 | Day 3 | Docker Compose 실행 | RAG-07 | 완료 | 기본 GPU 구성과 임베딩 CPU 전환, SQLite 볼륨 유지, 전체 시드 색인 및 브라우저 검색·질의응답을 확인했다. |
| RAG-09 | Day 3 | 품질 평가와 통합 검증 | RAG-07, RAG-08 | 완료 | 조정용 20개, 최종 확인용 30개를 실행했다. 검색·답변 품질과 한계, 대표 5개, 장애·갱신 동작 및 시간과 피크 VRAM을 기록했다. |

`대기` → `진행 중` → `검증 대기` → `완료` 순으로 갱신한다. 완료할 때는 실행 환경, 확인한 결과와 남은 이슈를 이 문서에 기록한다. RAG-09의 평가 질문 작성과 근거 라벨링은 검색 API 구현과 병행할 수 있다.

### RAG-01 검증 결과

- Windows에서 RTX 5070 Ti의 Vulkan 장치를 지정했다. 두 서버가 실행된 상태에서 Qwen 37/37레이어, EXAONE 31/31레이어가 GPU에 올라간 것을 로그로 확인했다.
- FastAPI `TestClient`의 검증용 요청에서 환경변수로 지정한 주소와 모델 별칭을 사용해 두 모델을 호출했다. 한국어 질문에서 Qwen은 2,560차원 벡터, EXAONE은 `append()`를 안내하는 한국어 답변을 반환했다. 기존 `/api/health`도 200으로 응답했다.
- 절전 모드 사용 중 단일 요청의 모델별 호출 시간은 Qwen 169ms, EXAONE 381ms였다. 요청 전후를 포함한 3개 표본에서 관측한 시스템 전체 VRAM 최고값은 5,330 / 12,227 MiB였다. 표본 사이의 순간 피크나 지속 부하 성능은 후속 검증에서 측정한다.
- Qwen CPU 전용 실행(`--device none -ngl 0`)에서도 같은 한국어 입력으로 2,560차원 벡터를 받았다. 서버 준비 후 단일 요청은 211ms였다.

### RAG-02 검증 결과

- 마크다운 코드 펜스와 CS1QA의 `Python 코드` 구분선을 처리한다. 일반 게시글과 미완성 코드, 긴 한 줄, 한 게시글의 여러 댓글을 테스트했다.
- 실제 Qwen 토크나이저로 긴 시드 게시글 12개와 댓글 12개를 검증했다. 121개 청크 중 최댓값은 제목·태그 등 문맥을 포함해 502토큰이었다. 원문 문자 위치로 복원할 수 있고 인접 구간에 겹침이 없음을 확인했다.

### RAG-03 실행과 검증 결과

Qwen 임베딩 서버를 실행한 상태에서 `backend` 디렉터리에서 아래 명령을 사용한다.

```cmd
uv run python -m app.db
uv run python -m app.rag_index
```

게시글 단위로 청크와 벡터를 커밋한다. 타임아웃이 발생한 뒤에는 같은 설정으로 다시 실행하면 이미 커밋한 벡터를 재사용한다. 인덱스 전체 적재가 끝나면 `rag_index_state.is_ready`가 `1`이 된다.

- Windows의 로컬 Qwen3-Embedding-4B Q4_K_M 서버와 `forum.sqlite3`를 사용했다. 최초 적재 도중 타임아웃이 발생했을 때 이미 커밋된 청크 69개가 남아 있었다. 이후 전체 적재가 끝나고 준비 상태가 `1`인 것을 확인했다.
- 게시글 2,770개에서 7,118청크, 댓글 2,770개에서 2,772청크가 생성됐다. 벡터 9,890개는 각각 2,560차원 `float32`로 10,240바이트였다. 모든 청크에서 원문이 존재하고, 각 원문의 시작부터 끝까지 겹치거나 빠진 구간이 없이 연결되는지 확인했다.
- 새 프로세스에서 같은 설정으로 재실행한 결과, 토큰화 요청 15,490회와 임베딩 요청 0회로 79.53초가 걸렸다. 청크 ID·출처·위치·입력 해시와 벡터 바이트의 해시가 실행 전후 일치했고, 9,890행과 준비 상태 `1`도 동일했다.
- 테스트 8개가 통과했다. 임시 DB에서 설정 변경에 따른 재구축, 임베딩 실패 시 게시글 단위 저장, 임베딩 도중 원문 수정 시 오래된 결과를 저장하지 않는 동작을 확인했다.

### RAG-04 검증 결과

- Windows에서 테스트 12개가 통과했다. 게시글·댓글 CRUD의 대기 행 등록, 대기 행 쓰기 실패 시 원문 롤백, 동시 수정 시 이전 버전 폐기, 모델 실패 후 재시도 시각 기록과 FastAPI 인스턴스 재시작 후 재개를 확인했다.
- 임시 SQLite DB와 실제 로컬 Qwen3-Embedding-4B 서버를 연결했다. 게시글·댓글 생성 후 각각 2,560차원 벡터가 생성됐고, 게시글 제목을 바꾸자 본문과 댓글의 입력 해시가 모두 바뀌었다. 게시글 삭제 후 대기 행과 벡터가 정리됐다.
- 삭제된 원문과 갱신 중 재사용된 댓글 ID가 검색 후보에서 제외되는 것을 테스트했다. RAG-05의 의미 검색은 `rag_searchable_chunks` 뷰를 읽는다.

### RAG-05 검증 결과

- 테스트 23개가 통과했다. 검색 API의 세 가지 키워드 전환 응답, 의미 검색 빈 결과, 입력 공백 제거와 1,000자 경계를 확인했다. Swagger의 성공 예시 5개를 응답 스키마로 검증하고, 입력 오류 예시 2개를 실제 `422` 응답과 대조했다.
- FastAPI 테스트 클라이언트와 실제 로컬 Qwen 서버로 한국어 요청을 실행했다. 리스트에 원소를 추가하는 질문은 게시글 카드 5개, 서울 날씨 질문은 빈 목록을 반환했다. 둘 다 의미 검색 모드에서 HTTP `200`이었다.
- 초기 유사도 기준은 `0.5`로 둔다. 탐색용 질의 4개에서 관련 프로그래밍 질의 2개의 최고 점수는 각각 `0.7145`, `0.8200`이었고, 게시판 범위 밖 질의 2개는 `0.3489`, `0.3576`이었다. 최종 기준은 RAG-09에서 평가한다.

### RAG-06 검증 결과

- 로컬 Qwen·EXAONE과 CS1QA 시드 DB에서 튜플을 리스트에 추가하는 질문은 `answered`, 튜플 추가와 서울 날씨를 함께 묻는 질문은 `partial`, 서울 날씨만 묻는 질문은 `insufficient_evidence`를 반환했다. 응답의 게시글·댓글 ID와 인용문을 DB 원문과 대조했다.
- 백엔드 테스트 34개가 통과했다. 상위 5개 청크와 댓글 보강, 프롬프트 예산, 코드 문맥 복원, 원문에 없는 인용과 다른 출처에 붙인 인용의 제외를 확인했다. Swagger의 `200` 예시는 응답 스키마로 검증했고, `422`·`502`·`503`·`504` 예시는 테스트에서 재현한 HTTP 응답 본문과 대조했다.
- 위 로컬 질의는 API 동작 점검용이다. 검색 점수와 주장·인용의 의미적 일치 평가는 RAG-09에서 진행한다.

### RAG-07 검증 결과

- Windows의 Edge에서 빌드한 React 화면과 FastAPI를 연결했다. CS1QA 인덱스가 있는 SQLite 복사본, 로컬 Qwen 임베딩(CPU), EXAONE 답변 모델(GPU)로 유사 글 카드와 항목별 원문 발췌가 있는 답변을 확인했다. 검색 카드와 답변 출처에서 각각 게시글 상세를 열고 돌아와 결과가 유지되는지 확인했다.
- 브라우저에 테스트 응답을 보내 답변 상태 세 가지, 빈 검색 결과, 키워드 전환 사유 세 가지, 질의응답 `502`·`503`·`504` 안내를 검증했다. 입력 제한, 요청 중 진행 표시 및 중복 제출 방지, 기존 게시판 목록과 제목 키워드 검색도 확인했다.
- 프런트엔드 빌드와 백엔드 자동 테스트 35개가 통과했다.

### RAG-08 검증 결과

- Windows Docker Desktop의 WSL 2 Linux 엔진에서 React 빌드를 FastAPI 이미지에 넣고, Qwen 임베딩과 EXAONE 답변 서버를 독립 컨테이너로 실행했다. SQLite는 Compose 볼륨에 보존하고 모델 파일은 호스트에서 읽기 전용으로 연결한다. 게시판과 Swagger는 하나의 루프백 포트에서 접근하고, 모델 서버는 Compose 내부 네트워크에서 호출한다. [실행 명령](../README.md#docker-compose로-실행)
- CUDA 13 이미지가 현재 드라이버에서 `cuda>=13.5` 조건을 충족하지 못했다. 공식 llama.cpp CUDA 12.8.1 이미지의 다이제스트를 고정하고 RTX 5070 Ti에서 두 서비스가 동시에 준비되는 것을 확인했다. Qwen은 컨텍스트 8,192토큰, EXAONE은 4,096토큰으로 실행했다. [공식 llama.cpp 이미지](https://github.com/ggml-org/llama.cpp/blob/master/docs/docker.md) · [Docker Compose GPU 지원](https://docs.docker.com/compose/how-tos/gpu-support/)
- 새 볼륨에서 게시글과 댓글을 각각 2,770건 적재하고, 평가 트래픽을 함께 처리하는 동안 816초에 벡터 9,890개를 구축했다. 인덱스 준비 중 키워드 전환과 질의응답의 준비 중 응답을 확인했다. Qwen을 CPU로 전환하자 2,560차원 벡터를 반환했고, 같은 볼륨에서 의미 검색이 계속 동작했다. GPU 구성으로 복귀한 뒤에도 9,890개 벡터와 준비 상태가 유지됐다.
- Edge에서 Compose가 제공한 게시판의 유사 글 카드와 `min()`·`max()` 질의응답을 확인했다. 카드와 답변 인용에서 각각 원문으로 이동하고, 목록으로 돌아왔을 때 기존 결과가 유지되는지 확인했다.

### RAG-09 검증 결과

- 조정 질문 20개와 설정 확정 후 확인 질문 30개를 실행했다. 알려진 근거가 있는 확인 질문 24개 중 21개는 상위 5개에서 기대 글과 해결 근거를 찾았다. 나머지 3개는 다른 글의 발췌에서 같은 해결 정보를 확인했다.
- 기대 답변 상태와 일치한 것은 17/30이었다. 근거 부족 질문 6개는 모두 유보했다. 답변이 원문과 반대되는 사례와 인용으로 뒷받침되지 않는 설명을 확인했다. API는 인용이 원문에 있는지 검사하며, 주장 자체의 사실성은 이번 평가에서 사례별로 판정했다.
- 검색·질의응답 HTTP 중앙값은 각각 386ms와 3.55초였다. 평가 세트, 비교 방식, 상위 3·5·10 결과, 대표 5개와 재현 명령은 [RAG 품질 검증](rag-evaluation/README.md)에 기록했다.
- 빈 볼륨에서 다시 구축한 인덱스로 글·댓글 생성, 연속 수정, 삭제를 실행했다. 최신 글 제목과 댓글을 기준으로 벡터가 갱신됐고 삭제 후 대기 행과 벡터가 정리됐다. 임베딩 컨테이너를 멈췄을 때 검색은 키워드 결과로 전환했다. 임베딩 또는 답변 컨테이너가 중단됐을 때 질의응답은 `502 model_unavailable`을 반환했다.
- 전체 인덱스 구축과 두 GPU 모델을 함께 구동하며 0.5초 간격으로 측정한 시스템 VRAM 최고 표본은 9,151 / 12,227 MiB였다. 최종 프런트엔드 이미지 빌드와 백엔드 자동 테스트 35개가 통과했다.

## 부록 · 설계 근거와 모델 비교

공개 연구와 모델 선정 과정의 비교 자료다. 위 본문이 초기 구현과 검증의 기준이다.

### 공개 구현과 연구에서 확인한 방식

| 자료 | 확인한 방식 |
| --- | --- |
| [Discourse AI 소스](https://github.com/discourse/discourse/blob/main/plugins/discourse-ai/lib/embeddings/strategies/truncation.rb) | 스레드 전체와 개별 글을 임베딩할 때 각각 다른 입력을 구성한다. 개별 글에도 스레드의 제목·카테고리·태그를 붙인다. |
| [Stack Overflow 엔지니어링 블로그](https://stackoverflow.blog/2023/07/31/ask-like-a-human-implementing-semantic-search-on-stack-overflow/) | 2023년 공개 설계에서 질문·답변을 임베딩할 텍스트를 실험하고 글마다 여러 임베딩을 만들 수 있도록 파이프라인을 구성했다. |
| [Stack Exchange 답변 검색 연구](https://aclanthology.org/2025.emnlp-main.840.pdf#page=6) | 질문에 대한 답변 글을 개별 검색 후보로 두고, 관련 답변을 찾는 과제와 채택 답변을 찾는 과제를 따로 평가했다. |
| [Azure AI Search](https://learn.microsoft.com/en-us/azure/search/vector-search-how-to-chunk-documents), [Anthropic Contextual Retrieval](https://www.anthropic.com/research/contextual-retrieval) | Azure는 문서 구조에 따른 분할과 청크에 제목을 붙이는 예를 제시한다. Anthropic은 원문에서 각 청크의 의미를 설명하는 짧은 맥락을 생성해 임베딩과 키워드 인덱싱 전에 붙인다. |
| [Amazon Bedrock](https://docs.aws.amazon.com/bedrock/latest/userguide/kb-chunking.html#kb-hierarchical-chunking), [LlamaIndex](https://developers.llamaindex.ai/python/framework/integrations/retrievers/auto_merging_retriever/) | 작은 청크로 검색하고 상위 청크를 사용해 답변에 필요한 문맥을 전달한다. LlamaIndex 예제는 같은 상위 청크에 속한 검색 결과가 일정 기준을 넘으면 상위 청크로 합친다. |
| [NAACL 2025 청킹 비교 연구](https://aclanthology.org/2025.findings-naacl.114/) | 문서 검색·근거 검색·답변 생성 실험에서 의미 기반 분할이 고정 길이 분할보다 일관되게 개선되지는 않았다. |

공개 사례에서 반복되는 패턴은 문서의 구조를 청킹에 활용하고, 개별 청크에 원문 맥락을 붙이거나 검색 후 원문을 더 가져오는 것이다. 게시글과 댓글을 각각 검색하고 원문을 함께 읽는 방식도 이 패턴을 적용한다.

[VoltAgent Markdown 청킹](https://voltagent.dev/docs/rag/chunkers/markdown/), [cAST 구조 기반 분할 연구](https://aclanthology.org/2025.findings-emnlp.430/), [LangChain 상위 문서 검색 패턴](https://reference.langchain.com/python/langchain-classic/retrievers/parent_document_retriever/ParentDocumentRetriever)

### 전체 검색 결과 수와 댓글 보강 수

| 공개 사례 | 설정 | 수치가 뜻하는 것 |
| --- | --- | --- |
| [LangChain VectorStore Retriever](https://reference.langchain.com/python/langchain-core/vectorstores/base/VectorStore/as_retriever) | 기본 `k=4`, MMR 사용 시 기본 `fetch_k=20` | 일반 검색에서는 최대 4개를 반환한다. MMR은 후보 20개에서 관련도와 결과 다양성을 고려해 최대 4개를 반환한다. |
| [Amazon Bedrock Managed Knowledge Bases](https://docs.aws.amazon.com/bedrock/latest/userguide/kb-managed-test-config.html), [OpenAI Vector Store Search](https://developers.openai.com/api/docs/guides/retrieval) | 기본 최대 5개, 기본 최대 10개 | 각 검색 API가 반환하는 결과 수다. |
| [Azure AI Search](https://learn.microsoft.com/en-us/azure/search/hybrid-search-how-to-query), [Azure RAG 샘플 앱](https://github.com/Azure-Samples/azure-search-openai-demo/releases) | 시맨틱 재순위화 입력 최대 50개, 샘플 앱의 기본 `top=5` | 재순위화에 넘기는 후보 수와 애플리케이션이 요청하는 반환 수를 따로 정할 수 있다. |
| [Anthropic Contextual Retrieval](https://www.anthropic.com/research/contextual-retrieval) | 실험에서 후보 150개를 재순위화한 후 상위 20개 선택 | 후보를 넓게 잡고 별도 모델로 순서를 매기는 실험 설정이다. |

### 로컬 실행 방식 비교

| 항목 | 별도 `llama.cpp` 임베딩 서버 | FastAPI에서 Sentence Transformers 실행 |
| --- | --- | --- |
| 호출 | FastAPI가 로컬 서버의 `/v1/embeddings`를 OpenAI Python SDK로 호출한다. 생성 LLM과 임베딩 모델은 별도 서버 인스턴스로 운영할 수 있다. | FastAPI 프로세스에서 모델을 로드하고 Python으로 문서와 질문을 벡터화한다. 임베딩을 위한 HTTP 요청이 없다. |
| Docker와 실행 장치 | 공식 `server-cuda` 이미지로 GPU를 쓰고, CPU 구성은 `server` 이미지로 전환할 수 있다. 모델을 별도 서비스에 두므로 API 이미지에 PyTorch를 추가할 필요가 없다. | API 이미지에 Sentence Transformers와 PyTorch를 설치하고 `device`를 `cuda` 또는 `cpu`로 지정한다. GPU 구성은 기준 장비의 Blackwell 아키텍처를 지원하는 PyTorch CUDA 빌드를 사용한다. |
| 운영상 차이 | Compose 서비스와 내부 HTTP 연결이 추가된다. API와 임베딩 모델의 시작·재시작을 독립적으로 관리할 수 있다. | 임베딩 서비스 한 개를 줄인다. API 워커마다 모델을 로드하는 구성에서는 메모리 사용이 늘 수 있다. |

실행 방식 근거는 [llama.cpp 서버 문서](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md), [공식 Docker 이미지](https://github.com/ggml-org/llama.cpp/blob/master/docs/docker.md), [Sentence Transformers 장치 설정](https://www.sbert.net/docs/package_reference/sentence_transformer/model.html), [PyTorch Blackwell 지원](https://pytorch.org/blog/pytorch-2-7/)을 참고한다. Windows에서 Docker Desktop의 Linux 컨테이너에 GPU를 전달하는 두 구성 모두 WSL 2 백엔드가 필요하다. [Docker Desktop GPU 지원](https://docs.docker.com/desktop/features/gpu/), [Compose GPU 설정](https://docs.docker.com/compose/how-tos/gpu-support/)

### 모델 후보와 비교 기준

아래 점수는 nDCG@10을 0~100 척도로 표시했다. 한국어 열은 KURE 연구팀이 공개한 MTEB(kor, v2) 한국어 검색 9개 과제 평균이다. 코드 열은 Qwen 기술 보고서 표 9의 MTEB(Code, v1) 평균과 영어 개발 Q&A 과제인 StackOverflowQA 점수다. 서로 다른 과제의 점수를 합산하지 않는다. [한국어 검색 평가](https://github.com/nlpai-lab/KURE#dense-leaderboard), [코드 검색 평가 표 9](https://arxiv.org/html/2506.05176v3), [StackOverflowQA 데이터 카드](https://huggingface.co/datasets/mteb/StackOverflowQA)

| 모델과 배포 후보 | 한국어 검색 평균 | 코드 검색 평균 | StackOverflowQA | 검토 순서 |
| --- | ---: | ---: | ---: | --- |
| [Qwen3-Embedding-4B `Q4_K_M` · 2.50 GB](https://huggingface.co/Qwen/Qwen3-Embedding-4B-GGUF/tree/main) | 77.37 | 80.06 | 94.32 | 한국어와 코드 양쪽에 공개 점수가 있는 1차 검증 후보 |
| [Qwen3-Embedding-0.6B `Q8_0` · 639 MB](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B-GGUF/tree/main) | 71.40 | 75.41 | 89.99 | GPU 여유나 CPU 실행이 제약일 때 비교할 소형 후보 |
| [KURE-v1 `Q8_0` · 635 MB](https://huggingface.co/mykor/KURE-v1-gguf/tree/main) | 76.16 | — | — | 한국어 비교 기준. 같은 코드 평가 표에는 점수가 없고 GGUF는 커뮤니티 변환본이다. |
| [BGE-M3 Dense `Q8_0` · 635 MB](https://huggingface.co/ggml-org/bge-m3-Q8_0-GGUF/tree/main) | 75.09 | 58.22 | 80.71 | 기존 다국어 비교 기준 |

한국어 문서 589건과 질문 85개를 사용한 제3자 실험에서도 순서는 Qwen3-4B `Q4_K_M` 85.4, BGE-M3 `F16` 83.3, Qwen3-0.6B `Q4_K_M` 80.1이었다. Ollama에서 측정한 한국어 문서 검색 결과이며, 위 표와 정밀도·데이터·런타임 조건이 다르다. 위 표에서 점수는 모델별 공개 벤치마크를, 용량은 배포 후보 GGUF 파일의 크기를 나타낸다. [Ollama 한국어 검색 실험](https://core.today/blog/korean-embedding-models-ollama-benchmark-2026)

**실행 검증** — 확정한 `Qwen3-Embedding-4B Q4_K_M`과 EXAONE을 같은 12GB GPU에 올려 검증한다. 한 요청에서 두 모델을 순서대로 호출하더라도 두 서버가 모델을 계속 메모리에 올려 두면 VRAM을 함께 사용한다. 메모리 여유나 응답 시간이 부족하면 같은 4B를 CPU에서 실행하는 구성과 `0.6B Q8_0`을 GPU에서 실행하는 구성을 비교한다. KURE-v1은 한국어 질의 성능을 따로 진단할 때 비교한다.

**검증안** — 한국어로 표현을 바꾼 질문과 Python 함수명·오류 메시지가 섞인 질문에서 관련 게시글과 실제 답변 댓글이 상위 5개에 들어오는지 비교한다. 청크·질문·검색 조건은 동일하게 유지하고 모델마다 권장 입력 형식을 적용해 문서와 질의를 다시 임베딩한다. 시드 임베딩 시간, 질의 임베딩 시간, 생성 LLM과 함께 실행할 때의 VRAM, CPU 모드에서의 응답을 확인한다. 공개 평가 점수와 실제 CS1QA 검색 결과는 각각 기록한다.

### 근거 기반 답변 생성 후보

| 모델 | 공개 근거 | 로컬 배포 후보 |
| --- | --- | --- |
| **Cohere Command R7B** | 한국어를 포함한 23개 언어로 학습됐다. Cohere가 문서 기반 인용과 ChatRAGBench 평가를 공개했고, `llama.cpp`에 근거를 인용하는 모델용 템플릿이 있다. 한국어 Python 문답과 게시글 ID 인용은 별도로 확인한다. [모델 카드](https://huggingface.co/CohereLabs/c4ai-command-r7b-12-2024), [Cohere RAG 문서](https://docs.cohere.com/v1/docs/retrieval-augmented-generation-rag), [llama.cpp 템플릿](https://github.com/ggml-org/llama.cpp/blob/master/models/templates/CohereForAI-c4ai-command-r7b-12-2024-tool_use.jinja) | [커뮤니티 Q4_K_M · 5.06 GB](https://huggingface.co/bartowski/c4ai-command-r7b-12-2024-GGUF/tree/main). 모델 카드에 CC BY-NC 4.0이 명시되어 있다. |
| **EXAONE 3.5 2.4B Instruct** | 한국어 문서를 주고 답변 정확도와 근거 부족 응답을 평가한 Ko-LongRAG에서 평균 74.7이었다. 같은 표의 EXAONE 3.5 7.8B는 71.7, Qwen 2.5 3B는 40.5였다. 이 점수는 게시글 ID 인용이나 Python 코드 수정 평가와는 조건이 다르다. [Ko-LongRAG 평가](https://openreview.net/pdf/d5eab6c4b257f94da3181b7aee872da284a18be9.pdf) | [LG AI Research 공식 Q4_K_M · 1.64 GB](https://huggingface.co/LGAI-EXAONE/EXAONE-3.5-2.4B-Instruct-GGUF/tree/main). EXAONE 라이선스가 적용된다. |
| **IBM Granite 4.1 3B** | 모델 카드에 한국어와 RAG 지원이 명시되어 있다. IBM은 문맥 관련도, 답변 가능 여부, 인용 생성을 다루는 별도 RAG 어댑터도 공개했다. 어댑터를 추가하는 구성은 우선 비교 범위 밖이다. [모델 카드](https://huggingface.co/ibm-granite/granite-4.1-3b), [IBM RAG 라이브러리](https://research.ibm.com/blog/granite-libraries-project-switch) | [IBM 공식 Q4_K_M · 2.10 GB](https://huggingface.co/ibm-granite/granite-4.1-3b-GGUF/tree/main), Apache 2.0. |

**선정 당시 비교안** — 가벼운 한국어 기준 모델인 EXAONE 3.5 2.4B와 근거 인용에 특화된 Command R7B를 우선 비교한다. 같은 CS1QA 질문과 근거를 입력해 원인·해결책의 정확성, 게시글 ID 일치, 근거가 부족할 때의 응답을 확인한다. GGUF 파일 용량과 실제 VRAM 사용량을 구분하고, 선택 후보는 Qwen3-Embedding-4B와 함께 실행해 검증한다.

### 생성 LLM 공유와 분리 비교

두 구성 모두 임베딩과 NumPy로 게시판을 검색한다. 유사 글과 댓글 원문만 요청하면 생성 LLM 호출 없이 반환할 수 있다. 출처가 있는 설명을 요청하면 검색 근거를 생성 LLM에 전달한다. 공유 구성은 Agent 도구 호출과 RAG 답변 생성에 같은 가중치를 사용하고, 분리 구성은 RAG 답변용 모델과 Agent 모델을 따로 사용한다. Agent의 도구 실행, 인자 검증, 반복 제한은 애플리케이션에서 담당한다.

**공개 평가** — Qwen 모델 카드의 같은 표에서 Qwen3.5-9B/4B는 BFCL V4 66.1/50.3, τ²-Bench 79.1/79.9, LiveCodeBench v6 65.6/55.8이다. IBM은 Granite 4.2 8B에 BFCL V4 52.39, Liquid AI는 LFM3-1.7B에 BFCL V4 71.39를 보고했다. 서로 다른 평가 실행의 수치를 합산하지 않는다. Liquid AI의 동일 실행 내에서 LFM3-1.7B는 Qwen3.5-9B보다 BFCL V4에서 높고 MCP-Atlas에서는 낮았다. 한국어 함수 호출 연구는 노출 도구 수와 도구 후보 검색의 재현율도 결과에 영향을 준다고 보고했다. [Qwen 모델 카드](https://huggingface.co/Qwen/Qwen3.5-9B#benchmark-results), [IBM 평가](https://huggingface.co/ibm-granite/granite-4.2-8b#evaluation-results), [Liquid AI 평가](https://huggingface.co/LiquidAI/LFM3-1.7B), [한국어 도구 호출 연구](https://d2j16w31g89z0j.cloudfront.net/site/ictc2026/abs/H2-17.pdf)

**공유 구성 검증 순위**

| 순위 | 임베딩 → 답변·Agent 공용 생성 LLM | GGUF 합계 | 비교 목적 |
| --- | --- | ---: | --- |
| 1 | Qwen3-Embedding-4B `Q4_K_M` → Qwen3.5-9B `Q4_K_M` | 8.18 GB | 기존 검색 품질 후보를 유지하며 Agent 도구 호출과 코드 설명을 함께 검증 |
| 2 | Qwen3-Embedding-0.6B `Q8_0` → Qwen3.5-9B `Q4_K_M` | 6.32 GB | 생성 LLM과 도구 호출 능력을 유지하면서 검색 모델의 메모리 부담을 줄이는 구성 |
| 3 | Qwen3-Embedding-4B `Q4_K_M` → Granite 4.2 8B `Q4_K_M` | 7.85 GB | 한국어와 도구 호출을 지원하는 다른 생성 모델 계열 비교 |

**분리 구성 검증 순위**

| 순위 | 임베딩 → RAG 답변 LLM → Agent LLM | GGUF 합계 | 비교 목적 |
| --- | --- | ---: | --- |
| 1 | Qwen3-Embedding-4B → EXAONE 3.5 2.4B → Qwen3.5-9B | 9.82 GB | 공유 1위와 임베딩·Agent 모델을 맞춘 채 한국어 답변 전용 모델을 추가한 효과 확인 |
| 2 | Qwen3-Embedding-4B → EXAONE 3.5 2.4B → Qwen3.5-4B | 7.17 GB | 세 모델을 함께 띄울 때 메모리 여유를 늘리면서 한국어 답변 모델 유지 |
| 3 | Qwen3-Embedding-4B → EXAONE 3.5 2.4B → LFM3-1.7B | 5.24 GB | 경량 도구 호출 후보. 실제 스키마와 다단계 실패 처리로 검증 |

분리 표는 모두 `Q4_K_M`이다. 합계는 배포 파일 크기이며 런타임 버퍼와 컨텍스트 메모리를 포함한 VRAM 측정값은 아니다. Command R7B는 인용 품질 비교에는 유용하지만, 분리 1위에서 EXAONE을 대체하면 파일 합계가 13.24 GB가 되어 12GB GPU에 모두 올리는 기본 구성에서는 우선순위를 낮춘다. [Qwen 임베딩 4B](https://huggingface.co/Qwen/Qwen3-Embedding-4B-GGUF/tree/main), [Qwen 임베딩 0.6B](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B-GGUF/tree/main), [Qwen3.5 9B](https://huggingface.co/unsloth/Qwen3.5-9B-GGUF/tree/main), [Qwen3.5 4B](https://huggingface.co/ggml-org/Qwen3.5-4B-GGUF/tree/main), [Granite 8B GGUF](https://huggingface.co/ibm-granite/granite-4.2-8b-GGUF/tree/main), [EXAONE 2.4B GGUF](https://huggingface.co/LGAI-EXAONE/EXAONE-3.5-2.4B-Instruct-GGUF/tree/main), [LFM3 GGUF](https://huggingface.co/LiquidAI/LFM3-1.7B-GGUF)

| 비교 항목 | 공유 | 분리 |
| --- | --- | --- |
| 답변 품질 | 같은 모델을 쓰면서 RAG와 Agent의 프롬프트·출력을 따로 맞출 수 있다. | 같은 검색 결과를 주고 한국어 답변·근거 유보·인용을 독립적으로 최적화할 수 있다. |
| 토큰·지연 | 직접 RAG 질의는 검색 후 공용 생성 LLM을 한 번 호출한다. | 직접 RAG 질의는 답변 LLM만 한 번 호출한다. Agent 경로에서 생성기를 별도로 부르면 추가 호출이 생길 수 있으며, Agent의 마지막 답변을 대신 작성하면 호출 수가 같을 수도 있다. |
| 운영·메모리 | 유지할 생성 모델이 하나다. 같은 서버에서 여러 요청이 겹치면 자원을 공유한다. | 생성 모델의 교체와 평가를 독립적으로 할 수 있다. 별도 서버·모델 및 동시 로딩 검증이 추가된다. |

**검증 기준** — 직접 RAG에서는 답변의 근거 일치와 답변 유보, Agent에서는 도구 선택·인자·실패 처리, 운영에서는 피크 VRAM·응답 시간·생성 토큰 수를 확인한다. 대안을 비교할 때는 같은 청크, 도구 목록, 한국어 질문을 사용한다. 모델 카드의 수치는 노트북에서 같은 GGUF·템플릿으로 실행한 측정값이 아니다. 도구 호출 템플릿은 실제 `llama.cpp` 빌드에서 확인한다. [llama.cpp 함수 호출 문서](https://github.com/ggml-org/llama.cpp/blob/master/docs/function-calling.md)

### Qwen 이외의 모델로 구성하는 대안

임베딩은 문서와 질문에 같은 임베딩 모델 및 설정을 사용한다. 생성·Agent 서버에는 검색 결과 텍스트와 출처 ID를 전달하므로 임베딩 모델과 생성 모델의 계열을 맞출 필요가 없다. 임베딩 모델을 바꿀 경우에는 기존 문서 벡터를 새 모델로 다시 생성한다.

| 구성 | 임베딩 | RAG 답변 | Agent | GGUF 파일 합계 |
| --- | --- | --- | --- | ---: |
| 공유 비교 | BGE-M3 `Q8_0` | Granite 4.2 8B `Q4_K_M` | 같은 Granite 모델 | 5.99 GB |
| 분리 비교 | BGE-M3 `Q8_0` | EXAONE 3.5 2.4B `Q4_K_M` | Granite 4.2 8B `Q4_K_M` | 7.63 GB |

BGE-M3는 GGUF가 있고 한국어·코드 검색 양쪽의 비교 수치가 있다. 한국어 표현을 바꾼 질의의 결과가 약하면 한국어에 맞춰 추가 학습한 KURE-v1도 비교한다. 위 조합은 모델 계열을 다양화하는 대안으로 기록한다.

### Qwen 임베딩과 비-Qwen 생성 모델 분리 조합

검색은 Qwen3-Embedding-4B `Q4_K_M`(2.50 GB)을 공통으로 둔다. Gemma는 한국어 답변 후보로 평가하고, Agent의 도구 선택과 인자 생성은 별도 모델에 맡긴다. 순위는 RTX 5070 Ti 12GB에서 검증할 순서다.

| 순위 | 한국어 답변 모델 | Agent 모델 | GGUF 합계 | 검증 목적 |
| --- | --- | --- | ---: | --- |
| 1 | [Gemma 4 E4B IT QAT `Q4_0` · 5.15 GB](https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf/tree/main) | [LFM3-1.7B `Q4_K_M` · 1.10 GB](https://huggingface.co/LiquidAI/LFM3-1.7B-GGUF) | 8.75 GB | Gemma 한국어 답변과 경량 모델의 도구 호출 조합 |
| 2 | [EXAONE 3.5 2.4B `Q4_K_M` · 1.64 GB](https://huggingface.co/LGAI-EXAONE/EXAONE-3.5-2.4B-Instruct-GGUF/tree/main) | [Granite 4.2 8B `Q4_K_M` · 5.35 GB](https://huggingface.co/ibm-granite/granite-4.2-8b-GGUF/tree/main) | 9.49 GB | 한국어 근거 답변의 기준을 두고 Agent의 다단계 판단에 모델 크기를 배분 |
| 3 | Gemma 4 E4B IT QAT `Q4_0` | [Granite 4.2 3B `Q4_K_M` · 2.24 GB](https://huggingface.co/ibm-granite/granite-4.2-3b-GGUF/tree/main) | 9.89 GB | Gemma와 검색 결과를 유지하며 LFM3와 Granite의 실제 호출 비교 |
| 4 | EXAONE 3.5 2.4B `Q4_K_M` | [Ministral 3 8B Instruct `Q4_K_M` · 5.20 GB](https://huggingface.co/mistralai/Ministral-3-8B-Instruct-2512-GGUF/tree/main) | 9.34 GB | 한국어와 네이티브 함수 호출을 명시한 Mistral 계열 비교 |

- **LFM3-1.7B**는 한국어를 지원한다. Liquid AI가 공개한 동일 BF16/vLLM 평가에서 LFM3와 Gemma 4 E4B는 BFCL V4 **71.39 / 48.25**, ToolSandbox **80.36 / 69.27**이었다. 선택할 GGUF의 실제 `tool_calls` 응답과 도구 오류 이후의 흐름을 검증한다. [Liquid AI 평가 및 실행 조건](https://huggingface.co/LiquidAI/LFM3-1.7B#benchmarks)
- **Granite 4.2**는 한국어를 시험 언어로 명시한다. IBM의 같은 표에서 3B와 8B는 BFCL V4 **52.41 / 52.39**, τ³-bench 평균 **45.78 / 58.06**이었다. 3B는 메모리 여유가 필요한 비교에, 8B는 후속 도구 호출과 실패 처리가 중요한 비교에 사용한다. [IBM 평가](https://huggingface.co/ibm-granite/granite-4.2-3b#evaluation-results)
- **Ministral 3 8B**는 한국어, 네이티브 함수 호출과 JSON 출력을 명시한다. 위 후보들과 같은 조건의 공개 도구 호출 점수를 확인하지 못했으므로 제품 지원과 로컬 사용 가능성을 근거로 비교 후보에 둔다. [Mistral 모델 카드](https://huggingface.co/mistralai/Ministral-3-8B-Instruct-2512)
- **Command R7B**는 한국어와 다단계 도구 호출을 지원하며 BFCL v3 평가가 있다. **Llama-xLAM-2-8B**는 도구 호출에 특화됐지만 공개 모델 카드의 언어 표시는 영어다. 두 모델은 현지 한국어 평가와 배포 조건을 확인할 때 추가 비교 후보로 쓴다. [Command R7B](https://huggingface.co/CohereLabs/c4ai-command-r7b-12-2024), [xLAM-2](https://huggingface.co/Salesforce/Llama-xLAM-2-8b-fc-r)

1순위에서 한국어 답변 모델이 병목이면 Gemma를 EXAONE 2.4B로 바꿔 비교할 수 있다. 세 파일 합계가 5.24 GB인 경량 구성이다. 선택 기준은 동일한 검색 결과에서의 한국어 답변과 출처 정확도, 한국어 요청에 대한 도구 선택과 인자, 도구 결과를 읽고 후속 호출을 하거나 종료하는 동작이다. 파일 합계와 노트북의 실제 피크 VRAM을 따로 기록한다.

### EXAONE을 쓰는 경량 분리 조합

**선정한 조합과 대안** — Qwen3-Embedding-4B와 EXAONE 3.5 2.4B에 LFM3-1.7B를 연결한다. EXAONE은 한국어 문서 기반 응답과 근거 부족 처리에 공개 평가가 있다. 아래 표의 Granite와 Ministral은 Agent 비교 후보다. [Ko-LongRAG 평가](https://openreview.net/pdf/d5eab6c4b257f94da3181b7aee872da284a18be9.pdf)

| 검증 순서 | Agent 모델 | GGUF 합계 | 검증 이유 |
| --- | --- | ---: | --- |
| 1 | [LFM3-1.7B `Q4_K_M` · 1.10 GB](https://huggingface.co/LiquidAI/LFM3-1.7B-GGUF/tree/main) | 5.24 GB | 한국어 지원, BFCL V4 71.39, ToolSandbox 80.36의 개발사 공개 결과. 세 모델이 함께 뜨는 구성을 먼저 검증한다. [평가 조건](https://huggingface.co/LiquidAI/LFM3-1.7B#benchmarks) |
| 2 | [Granite 4.2 3B `Q4_K_M` · 2.24 GB](https://huggingface.co/ibm-granite/granite-4.2-3b-GGUF/tree/main) | 6.38 GB | 한국어 지원, BFCL V4 52.41, τ³-bench 평균 45.78. 첫 호출과 후속 호출을 다른 모델 계열에서 비교한다. [IBM 평가](https://huggingface.co/ibm-granite/granite-4.2-3b#evaluation-results) |
| 3 | [Ministral 3 3B Instruct `Q4_K_M` · 2.15 GB](https://huggingface.co/mistralai/Ministral-3-3B-Instruct-2512-GGUF/tree/main) | 6.29 GB | 한국어, 네이티브 함수 호출과 JSON 출력 지원이 명시된 대안. 같은 조건의 도구 벤치마크 점수는 확인하지 못했다. [Mistral 모델 카드](https://huggingface.co/mistralai/Ministral-3-3B-Instruct-2512) |

LFM3 `Q4_K_M`에서 인자 오류가 반복되면 동일 모델의 `Q8_0`(1.85 GB, 전체 5.99 GB)으로 비교할 수 있다. 먼저 도구 호출이 텍스트에 섞여 나오는 템플릿·파싱 문제와 모델이 실제로 잘못된 인자를 선택한 경우를 확인한다. 다단계 호출이나 오류 복구가 경량 모델의 공통 한계로 확인되면 Granite 4.2 8B(전체 9.49 GB)를 비교한다. EXAONE 4.0 1.2B는 [812 MB 공식 `Q4_K_M`](https://huggingface.co/LGAI-EXAONE/EXAONE-4.0-1.2B-GGUF/tree/main)이 있으나, 이번 조사에서는 3.5 2.4B와 같은 Ko-LongRAG 조건의 점수를 확인하지 못해 답변 모델의 추가 경량화 후보로 둔다.
