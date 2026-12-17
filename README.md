# AI 게시판 도우미

<p><picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/cover-dark.png">
  <img src="images/cover.png" alt="정글 포트폴리오, AI 게시판 도우미. RAG, MCP tool, Agent. 6팀 류선우, 크래프톤 정글 16주차. 질문 말풍선에 나침반이 그려진 답 말풍선이 겹쳐 있다" width="100%">
</picture></p>

> 크래프톤 정글 16주차 과제 · 류선우
>
> **목표**: 게시판에 **근거가 있을 때만 답하는** AI 도우미를 만든다.
>
> <sub>코드 기준: branch `RyuSunwoo/ai_forum`, 커밋 [`5439c0d`][repo-sha]</sub>

<kbd>[발표 시작 ▶](#s1)</kbd>

---

<a id="s1"></a>

# 1. 프로젝트 소개

프로젝트를 시작할 때는 **좋은 레퍼런스를 많이 보는 것**이 중요하다. 다른 사람과 의견까지 나누면 더 좋다. 그래서 이 게시판을 만들었다.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/intro-box-dark.png">
  <img src="images/intro-box.png" alt="정글 포트폴리오: 프로젝트를 올리고 댓글로 의견을 나누는 게시판이다. AI 도우미: 찾는 프로젝트를 게시글에서 찾아 주고, 올리기 전에 비슷한 프로젝트가 있는지 확인한다. 원칙: AI는 게시판에 근거가 있을 때만 답한다." width="100%">
</picture>

<sub>게시글 33개와 썸네일은 예시 데이터다.</sub>

<kbd>[구조와 사용 기술로 ▼](#tech)</kbd>

<a id="tech"></a>

<br/>

## <picture><source media="(prefers-color-scheme: dark)" srcset="images/heading-bar-dark.png"><img src="images/heading-bar-light.png" alt="" height="28" align="absmiddle"></picture> 구조와 사용 기술

Python 3.14 · Flask 3.1 · SQLite · JavaScript · OpenAI API (`gpt-6-luna`, `text-embedding-3-large`)

RAG, MCP tool, Agent는 LangChain이나 벡터 DB 없이 직접 구현했다.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/architecture-dark.png">
  <img src="images/architecture.png" alt="사용 기술과 요청의 흐름. 브라우저의 AI 도우미가 Flask 서버에 질문을 보내면 Agent가 할 일을 정해 tool을 고르고, MCP tool이 입력을 검사해 실행하고 기록하며, RAG가 뜻이 비슷한 글을 찾아 답과 출처를 돌려준다. AI 기능은 OpenAI API의 gpt-6-luna와 text-embedding-3-large를 쓰고, 글과 임베딩, 실행 기록은 SQLite에 저장한다" width="100%">
</picture>

<kbd>[다음: 화면과 시연 ▶](#s2)</kbd>

---

<a id="s2"></a>

# 2. 화면과 시연

과제의 **통합 시나리오**다. "회의록 챗봇" 글을 쓰고, AI 검토(과제의 "AI로 점검")를 받고, 저장한다.

<kbd>[직접 시연하기 ▶](http://localhost:5000/write)</kbd> <sub>서버를 켠 컴퓨터에서만 열린다. [실행 방법](#s6)</sub>

## <picture><source media="(prefers-color-scheme: dark)" srcset="images/heading-bar-dark.png"><img src="images/heading-bar-light.png" alt="" height="28" align="absmiddle"></picture> AI 검토: 비슷한 글 2개를 4.6초 만에 찾는다

- 중복 가능성을 3단계로 판단한다. 이 글은 중간이라, 새 글로 올리되 **다른 점을 드러내라**고 제안한다.

- 더 나은 제목과 태그를 추천한다.

<a id="review"></a>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/flow-review-dark.png">
  <img src="images/flow-review.png" alt="AI 검토의 흐름. 글쓰기 화면에서 칸 6개를 모두 채우고 AI 검토를 누르면 4.6초 뒤에 결과가 나온다. 유사도 중간인 글 2개, 기존 글과 다른 점을 드러내라는 제안, 개선된 제목인 날짜와 참석자를 보여 주는 회의록 RAG 챗봇, 추천 태그 4개, 사용한 tool 4개를 차례로 보여 준다" width="100%">
</picture>

<kbd>[저장하고 질문으로 ▼](#found)</kbd>

<a id="found"></a>

<br/>

## <picture><source media="(prefers-color-scheme: dark)" srcset="images/heading-bar-dark.png"><img src="images/heading-bar-light.png" alt="" height="28" align="absmiddle"></picture> 저장하고 질문: 방금 올린 글을 5.5초 만에 찾는다

- **제목**: 회의록 챗봇 → 날짜와 참석자를 보여 주는 회의록 RAG 챗봇

- 저장하면 바로 글의 뜻을 숫자로 바꿔 둔다. 그래서 **방금 올린 글도 찾는다**.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/flow-found-dark.png">
  <img src="images/flow-found.png" alt="저장하고 질문하는 흐름. 추천 제목을 직접 입력해 저장하면 새 글이 목록 맨 앞에 온다. AI 도우미에게 회의록으로 답하는 챗봇이 있는지 물으면 5.5초 뒤에 글 2개를 찾고, 방금 올린 글이 유사도 높음으로 맨 위에 나온다. 사용한 tool은 rag_search 하나다" width="100%">
</picture>

<kbd>[다음: AI 구현 ▶](#s3)</kbd>

<br/>

## <picture><source media="(prefers-color-scheme: dark)" srcset="images/heading-bar-dark.png"><img src="images/heading-bar-light.png" alt="" height="28" align="absmiddle"></picture> 화면 구성

| 화면 | 기능 | AI가 돕는 일 |
| --- | --- | --- |
| 목록 | 인기 글, 최신 글 (제목, 글쓴이, 태그, 날짜) | |
| 검색 | 키워드, 태그 검색 | |
| 상세 | 본문, 댓글, 좋아요 | AI 요약 버튼 |
| 글쓰기 | 프로젝트 올리기 | 링크로 초안 만들기, AI 검토 |

AI 도우미(챗봇)는 모든 화면에서 열 수 있다. 질문하면 답, 참고한 글, 사용한 tool을 보여 준다.

<details>
<summary>글 상세: 댓글을 질문과 고칠 점으로 정리한다</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/flow-detail-dark.png">
  <img src="images/flow-detail.png" alt="글 상세에서 AI 도우미의 추천 질문인 댓글 피드백 정리해줘를 누르면, 11.2초 뒤에 그 글의 댓글 4개를 질문과 고칠 점으로 나누고 누가 한 말인지 붙여 정리한다. 같은 화면에 좋아요와 저장된 AI 요약이 있다" width="100%">
</picture>

</details>

<details>
<summary>글쓰기: 링크만 넣으면 AI가 초안을 채운다</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/flow-draft-dark.png">
  <img src="images/flow-draft.png" alt="글쓰기에서 GitHub 링크를 넣고 AI 초안 만들기를 누르면 4.5초 뒤에 글쓴이, 제목, 태그, 본문, 썸네일 다섯 칸이 채워지고 칸마다 AI 초안 표시가 붙는다. 안내문이 내용을 확인하고 고치라고 알린다" width="100%">
</picture>

</details>

<details>
<summary>통합 시나리오: 과제의 흐름과 짝짓기</summary>

| 과제의 흐름 | 이 서비스 |
| --- | --- |
| 1. 초안을 입력한다 | 글쓰기 화면의 칸 6개를 채운다 |
| 2. "AI로 점검"을 누른다 | "AI 검토"를 누른다 |
| 3. 유사 게시글을 검색한다 | `search_posts`로 같은 태그의 글을, `detect_duplicate`로 뜻이 비슷한 글을 찾는다 |
| 4. 상세 정보를 가져온다 | `get_post`로 가장 비슷한 글을 읽는다 |
| 5. 제안한다 | 중복 가능성, 관련 게시글, 개선된 제목, 추천 태그, 사용한 tool을 보여 준다. 중복 가능성이 높으면 기존 글을 고치거나 댓글을 달라고 권한다 |
| 6. 제안을 참고해 저장한다 | 추천 제목을 입력해 저장한다 |

</details>

---

<a id="s3"></a>

# 3. AI 구현: RAG, MCP tool, Agent

### 사용자 질문 → Agent(무엇을 할지 정한다) → MCP tool(실행한다) → RAG(뜻이 비슷한 글을 찾는다)

**tool**은 AI가 부를 수 있는 기능이다. RAG는 뜻으로 찾는 tool(`rag_search`)에서 쓰인다.

<br/>

<a id="rag"></a>

## <picture><source media="(prefers-color-scheme: dark)" srcset="images/heading-bar-dark.png"><img src="images/heading-bar-light.png" alt="" height="28" align="absmiddle"></picture> RAG · 근거가 없으면 답하지 않는다

> **핵심 질문**: 관련 글이 없을 때, AI가 지어내지 않게 하려면 어떻게 하는가?
>
> **구현한 부분**: 글 조각내기, 뜻으로 찾는 검색 `retrieve()`, 두 번의 근거 확인
>
> **필요한 이유**: 검색은 관련 글이 없어도 가장 가까운 글을 항상 찾아온다. **쓸 만한 근거인지 확인**해야 한다.

<kbd>[🧪 결과로 ▼](#rag-result)</kbd>

<br/>

### 📖 개념 정리

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/concept-rag-dark.png">
  <img src="images/concept-rag.png" alt="RAG는 먼저 찾고, 찾은 글만 보고 답하는 방법이다. 순서: 검색, 증강, 생성. 장점: AI가 배운 적 없는 우리 게시글로 답하고, 출처를 보여 준다. 한계: 관련 글이 없어도 가장 가까운 글을 항상 찾아온다. 해결: 쓸 만한 근거인지 코드가 한 번, AI가 한 번 확인한다" width="100%">
</picture>

**이 프로젝트에서 쓰인 곳**: AI 도우미의 `rag_search`다. "재고가 마이너스가 되는 것"을 물으면, "마이너스"라는 낱말이 없는 **재고 동시성 글**을 찾는다.

<br/>

### 💻 구현한 코드

<kbd>📄 [rag/chunker.py][c-chunker]</kbd> <kbd>📄 [rag/retriever.py L83-108][c-retrieve]</kbd> <kbd>📄 [mcp_tools/rag_search.py L28-36][c-rag-search]</kbd>

- **준비**: 본문은 최대 500자씩 나눠 제목과 태그를 붙이고, 댓글은 하나를 한 조각으로 둔다. 조각마다 뜻을 숫자로 바꿔 둔다(**임베딩**). 글 33개와 댓글 31개가 조각 68개가 됐다.

- **1. 검색**: 질문도 숫자로 바꿔 모든 조각과 비교한다. 비슷한 정도를 **점수**로 매겨 상위 5개를 고른다.

- **2. 증강**: 고른 조각을 **질문에 붙여** AI에게 준다. 점수가 기준보다 낮으면 주지 않는다.

- **3. 생성**: AI는 **받은 내용만 근거로** 답한다. 답에는 참고한 글의 ID와 제목이 붙고, 화면에는 제목 카드로 보인다.

<details>
<summary>핵심 코드 1: 점수가 낮으면 근거 부족으로 본다</summary>

```python
hits = top_k(scored, k)                         # 1. 비슷한 순서로 5개
best = hits[0].score if hits else None          # 2. 가장 높은 점수
insufficient=best is None or best < min_score,  # 3. 기준(0.379)보다 낮으면 근거 부족
```

<sub>`retrieve()`에서 핵심 줄만 옮기고 번호를 달았다.</sub>

- 1번은 관련 글이 없어도 5개를 돌려준다. 그래서 3번이 필요하다.

- 기준 0.379는 감이 아니라 **질문 26개로 실험해** 정했다.

</details>

<details>
<summary>핵심 코드 2: 근거가 없으면 글을 주지 않고, 답도 막는다</summary>

```python
# 첫 번째 확인: rag_search
"passages": [] if found.insufficient else [...]

# 두 번째 확인: Agent의 finish()
insufficient = not decision["sufficient"] or not (answer or sections) or (needs_source and not refs)
```

<sub>`passages`에 담는 내용은 `[...]`로 줄였다.</sub>

- 첫 번째: 점수가 낮으면 글 내용을 AI에게 주지 않는다. **관련 없는 글로 답을 지어내지 않게** 한다.

- 두 번째: AI가 읽고 답이 없다고 하거나 출처가 없으면 **근거 부족**으로 답한다.

</details>

<a id="rag-result"></a>

<br/>

### 🧪 결과: 점수를 통과해도 답이 없으면 답하지 않는다

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/flow-insufficient-dark.png">
  <img src="images/flow-insufficient.png" alt="Svelte로 만든 프로젝트 있어?라고 묻자 게시글 검색과 의미 검색을 한 뒤, 9.1초 만에 근거가 부족하다고 답한다. 가장 가까운 글 하나는 따로 보여 주고 답변의 근거로 쓰지 않았다고 밝힌다" width="100%">
</picture>

<br/>

| 확인 | 누가 | 결과 |
| --- | --- | --- |
| 점수가 0.379 이상인가? | 코드 | Next.js 글 0.481 → 통과 |
| 질문에 맞는 글인가? | AI | Svelte 글이 아님 → **근거 부족** |

<sub>화면의 "유사도 낮음"은 점수가 아니라, 근거로 쓰지 않은 글에 붙이는 표시다.</sub>

<details>
<summary>왜 두 번 확인하는가: 점수만으로는 나눌 수 없었다</summary>

| 질문 | 개수 | 최저 | 가운데 | 최고 |
| --- | ---: | ---: | ---: | ---: |
| 답이 있는 질문 | 14 | 0.308 | 0.481 | 0.622 |
| 답이 없는 질문 | 12 | 0.252 | 0.304 | 0.536 |

점수가 겹쳐서 가장 잘 나눠도 26개 중 **2개가 틀린다**.

<sub>`python -m experiments.similarity_threshold`의 결과다. 값은 실행할 때마다 조금 다르다.</sub>

</details>

<kbd>[다음: MCP tool ▶](#mcp)</kbd>

<br/>

<a id="mcp"></a>

## <picture><source media="(prefers-color-scheme: dark)" srcset="images/heading-bar-dark.png"><img src="images/heading-bar-light.png" alt="" height="28" align="absmiddle"></picture> MCP tool · 무엇을 했는지 기록한다

> **핵심 질문**: AI에게 준 능력을 AI가 잘못 쓰면 어떻게 되는가?
>
> **구현한 부분**: tool 8개, 모든 호출이 지나가는 `Registry.call()`
>
> **필요한 이유**: MCP는 tool을 부르는 방법을 정하지만, **잘못된 호출을 막는 일은 직접 구현**해야 한다.

<kbd>[🧪 결과로 ▼](#mcp-result)</kbd>

<br/>

### 📖 개념 정리

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/concept-mcp-dark.png">
  <img src="images/concept-mcp.png" alt="MCP는 AI에게 새로운 능력을 붙이는 표준 약속이다. 장점: 한 번 만든 tool을 여러 AI 앱에서 쓸 수 있다. 한계: 입력 검사와 기록은 직접 만들어야 한다. 해결: 모든 호출을 한곳에서 검사하고 기록했다" width="100%">
</picture>

**이 프로젝트의 범위**: tool의 이름, 설명, 입력 모양을 MCP와 같게 만들고 **Agent가 직접 부른다**. 다른 AI 앱이 접속하는 MCP 서버는 만들지 않았다.

<br/>

### 💻 구현한 코드

<kbd>📄 [mcp_tools/registry.py L168-197][c-registry]</kbd> <kbd>📄 [mcp_tools/get_post.py L6-19][c-get-post]</kbd>

모든 호출은 같은 순서를 지난다: **등록 확인 → 입력 검증 → 시간 제한 안에 실행 → 기록 → 같은 모양으로 응답**

- 검증과 기록을 **한곳에 모아** tool마다 빠뜨리지 않게 했다.

- 실패해도 멈추지 않고 **이유를 돌려준다**. Agent는 그 이유를 읽고 다시 고른다.

<details>
<summary>핵심 코드 1: tool을 MCP와 같은 모양으로 등록한다</summary>

```python
@tools.register(
    name="get_post",
    description="게시글 ID로 글 하나의 본문, 태그, 링크, 댓글을 모두 가져온다. ID를 모르면 먼저 search_posts로 찾는다.",
    input_schema={
        "type": "object",
        "properties": {"post_id": {"type": "integer", "minimum": 1, "description": "게시글 ID"}},
        "required": ["post_id"],
    },
)
def get_post(conn, args: dict) -> dict:
    post = board.get_post(conn, args["post_id"])
    if post is None:
        raise ToolError("not_found", f"{args['post_id']}번 게시글이 없어요")
```

<sub>`get_post`에서 핵심 줄만 옮겼다.</sub>

- **`description`은 AI가 읽는 설명**이다. 무엇을 하는지, 언제 쓰는지를 적어야 AI가 알맞은 tool을 고른다.

- **`input_schema`는 입력의 규칙**이다. `post_id`는 1 이상의 정수여야 하고 꼭 있어야 한다.

- 글이 없으면 빈 값 대신 **실패라고 알린다**. 빈 값을 주면 AI가 내용을 지어낼 수 있다.

</details>

<details>
<summary>핵심 코드 2: 모든 호출을 검사하고 기록한다</summary>

```python
try:
    tool = self._tools.get(name)                                              # 1. 등록 확인
    if tool is None:
        raise ToolError("unknown_tool", f"'{name}' tool은 없어요")
    clean = validate(args, tool.input_schema)                                 # 2. 입력 검증
    response = {"ok": True, "data": _run_with_timeout(tool, clean, connect)}  # 3. 시간 제한 안에 실행
except ToolError as e:
    response = {"ok": False, "error": {"code": e.code, "message": e.message}}

_write_log(connect, run_id, name, args, response, detail, duration_ms)        # 4. 성공해도 실패해도 기록
return response                                                               # 5. 같은 모양으로 응답
```

<sub>`Registry.call()`에서 핵심 줄만 옮기고 번호를 달았다.</sub>

- 입력이 틀리면 2번에서 멈춘다. **tool은 실행되지 않는다**.

- 기록은 성공과 실패를 모두 남긴다. 그래서 4번은 `try` 밖에 있다.

</details>

<br/>

### 🧰 tool 8개: 찾는 일에는 LLM을 쓰지 않는다

과제가 제시한 tool 6개를 모두 만들고 `rag_search`와 `summarize_post`를 더했다. **LLM을 쓰는 것은 4개뿐**이다.

<table>
  <tr><th>기술</th><th>tool</th><th>하는 일</th><th>쓰이는 곳</th></tr>
  <tr><td rowspan="2"><b>SQL</b><br>0.01초 미만</td><td><code>search_posts</code></td><td>키워드, 태그, 기간으로 글 검색</td><td>AI 도우미, AI 검토</td></tr>
  <tr><td><code>get_post</code></td><td>글 하나의 본문과 댓글 조회</td><td>AI 도우미, AI 검토</td></tr>
  <tr><td rowspan="2"><b>임베딩 + 유사도 계산</b><br>약 0.2~0.3초</td><td><code>rag_search</code></td><td>질문과 뜻이 비슷한 글 검색</td><td>AI 도우미</td></tr>
  <tr><td><code>detect_duplicate</code></td><td>비슷한 기존 글 찾기</td><td>AI 검토, AI 도우미</td></tr>
  <tr><td rowspan="4"><b>LLM</b><br>약 2~4초</td><td><code>suggest_tags</code></td><td>태그 추천</td><td>AI 검토, AI 도우미</td></tr>
  <tr><td><code>summarize_thread</code></td><td>댓글을 칭찬, 질문, 고칠 점으로 정리</td><td>AI 도우미 (글 상세)</td></tr>
  <tr><td><code>summarize_post</code></td><td>글을 한두 문장으로 요약</td><td>글 저장 뒤 자동, AI 요약 버튼</td></tr>
  <tr><td><code>create_post_draft</code></td><td>링크를 읽어 글 초안 만들기</td><td>AI 초안 만들기 버튼</td></tr>
</table>

<sub>시간은 성공한 호출의 중앙값이다(개발 중 기록 217번). <code>summarize_post</code>와 <code>create_post_draft</code>는 할 일이 정해져 있어 Agent를 거치지 않고 바로 부른다.</sub>

<a id="mcp-result"></a>

<br/>

### 🧪 결과: 잘못된 호출 4개에 모두 이유를 돌려주고 기록했다

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/flow-invalid-call-dark.png">
  <img src="images/flow-invalid-call.png" alt="python -m mcp_tools로 get_post에 숫자 대신 글자 1을 보낸 결과. Registry.call()의 등록 확인은 통과하고 입력 검증에서 멈춰 tool을 실행하지 않는다. ok는 false, 코드는 invalid_input이고 정수 형식이어야 한다는 이유를 응답으로 돌려준다. 실패한 호출도 tool_logs에 285번 줄로 남는다" width="100%">
</picture>

<details>
<summary>잘못된 호출 4개와 돌아온 이유</summary>

| 잘못된 호출 | 돌아온 이유 | 오류 코드 |
| --- | --- | --- |
| `get_post`에 숫자 대신 글자 `"1"` | 정수 형식이어야 해요 | `invalid_input` |
| `get_post`에 없는 글 `9999` | 9999번 게시글이 없어요 | `not_found` |
| `search_posts`에 없는 입력과 날짜 `12월 1일` | 알 수 없는 입력이에요, 2026-12-14 같은 날짜 형식이어야 해요 | `invalid_input` |
| 없는 tool `delete_post` | 'delete_post' tool은 없어요 | `unknown_tool` |

`python -m mcp_tools`로 요청, 응답, 기록을 직접 볼 수 있다.

</details>

<kbd>[다음: Agent ▶](#agent)</kbd>

<br/>

<a id="agent"></a>

## <picture><source media="(prefers-color-scheme: dark)" srcset="images/heading-bar-dark.png"><img src="images/heading-bar-light.png" alt="" height="28" align="absmiddle"></picture> Agent · 필요한 tool을 스스로 고른다

> **핵심 질문**: 검색 결과가 없으면 AI는 다음에 무엇을 하는가?
>
> **구현한 부분**: tool을 고르고 결과를 확인하는 반복 `loop()`, 답을 검사하는 `finish()`
>
> **필요한 이유**: AI는 잘못 고르거나, 반복하거나, 출처를 지어낼 수 있다. **멈추고 확인하는 일은 코드가** 해야 한다.

<kbd>[🧪 결과로 ▼](#agent-result)</kbd>

<br/>

### 📖 개념 정리

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/concept-agent-dark.png">
  <img src="images/concept-agent.png" alt="Agent는 결과를 보고 다음 행동을 스스로 정하는 AI다. 장점: 질문에 맞는 tool을 그때그때 고른다. 한계: 잘못 고르거나, 같은 일을 반복하거나, 출처를 지어낼 수 있다. 해결: 고르는 일은 AI가, 실행과 제한은 코드가 맡는다" width="100%">
</picture>

**이 프로젝트에서 쓰인 곳**: **AI 도우미**다. AI 검토는 할 일이 정해져 있어 코드가 순서를 정한다.

**RAG와 다른 점**: RAG는 검색하고 답하는 **정해진 길**을 한 번 간다. Agent는 결과를 보고 **길을 바꾼다**.

<br/>

### 💻 구현한 코드

<kbd>📄 [agent/agent.py L198-214][c-loop]</kbd> <kbd>📄 [agent/agent.py L233-242][c-picked]</kbd> <kbd>📄 [agent/agent.py L264-283][c-finish]</kbd> <kbd>📄 [agent/prompts.py L45-73][c-guides]</kbd>

모든 질문은 같은 순서를 지난다: **요청 유형 분류 → tool 고르기 → 실행 → 결과 확인 (최대 5번) → 답**

- 요청을 4가지로 나누고, 유형마다 **쓸 수 있는 tool만** 보여 준다.

- 같은 호출은 다시 실행하지 않는다. 과정은 모두 `agent_runs`에 남긴다.

- tool이 실패하면 코드가 **실패 이유를 답에 붙인다**. 사용한 tool 목록도 답과 함께 보여 준다.

<details>
<summary>핵심 코드 1: 고르고, 실행하고, 멈춘다</summary>

```python
for _ in range(MAX_STEPS):                                              # 1. 최대 5번
    choices = allowed + [prompts.FINISH] if state.results else allowed  # 2. 처음에는 답을 고를 수 없다
    decision = decide(state, choices)                                   # 3. AI가 다음 행동을 고른다
    if decision["tool"] == prompts.FINISH:
        return decision
    if not act(state, decision):                                        # 4. 코드가 실행한다
        repeats += 1
        if repeats >= MAX_REPEATS:                                      # 5. 같은 호출을 2번 되풀이하면 멈춘다
            break
return decide(state, [prompts.FINISH])                                  # 6. 지금까지 찾은 것으로 답한다
```

<sub>`loop()`에서 핵심 줄만 옮기고 번호를 달았다.</sub>

- 2번 때문에 AI는 게시판을 보지 않고 답할 수 없다. **tool을 꼭 한 번은 쓴다**.

- 한도에 닿아도 오류를 내지 않는다. 찾은 것으로 답하거나 근거가 부족하다고 말한다.

</details>

<details>
<summary>핵심 코드 2: 지어낸 출처를 버린다</summary>

```python
for p in picked:
    if isinstance(p, dict) and p.get("id") in state.seen:
        reasons.setdefault(p["id"], _text(p.get("why")))
```

<sub>`picked_posts()`에서 핵심 줄만 옮겼다.</sub>

- `state.seen`에는 **tool이 실제로 보여 준 글**만 있다. AI가 없는 글 번호를 대면 여기서 사라진다.

- 게시글을 묻는 질문에 남은 출처가 없으면 **근거 부족**으로 답한다.

</details>

<a id="agent-result"></a>

<br/>

### 🧪 결과: 요청을 나누고, 결과를 보며 tool을 고른다

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/flow-request-types-dark.png">
  <img src="images/flow-request-types.png" alt="AI 도우미에 넣은 질문 4개와 Agent가 나눈 요청 유형, 고른 tool. Svelte로 만든 프로젝트를 찾는 질문은 board_qa로 나누고 search_posts와 rag_search를 차례로 쓴다. 댓글 피드백 정리는 comment_summary로 나누고 summarize_thread를, 비슷한 프로젝트가 있는지 묻는 질문은 duplicate_check로 나누고 detect_duplicate를, 태그 추천은 writing_help로 나누고 suggest_tags를 쓴다" width="100%">
</picture>

<details>
<summary>첫 번째 질문: 검색 결과가 없자 다른 방법으로 다시 찾았다</summary>

| 순서 | AI가 고른 행동 | AI가 남긴 이유 | 결과 |
| ---: | --- | --- | --- |
| 1 | `search_posts` | Svelte 기술로 만든 포트폴리오 글을 찾으려고 검색해요. | 0개 |
| 2 | `rag_search` | Svelte 검색 결과가 없어 비슷한 설명의 게시글도 찾아봐야 해요. | Next.js 글 |
| 3 | 답하기 | | **근거 부족** |

실행 기록 99번 중 **67번은 tool 1개로 끝났고, 32번은 2개 이상** 썼다.

<sub>개발 중 AI 도우미를 실행한 기록이다. API 키가 없어 실패한 6번은 뺐다.<br/>0개면 <code>rag_search</code>로 한 번 더 찾으라는 요령은 지시문에 적었고, 그렇게 할지는 AI가 고른다.</sub>

</details>

<kbd>[다음: 검증 결과 ▶](#s4)</kbd>

---

<a id="s4"></a>

# 4. 검증 결과: 질문 5개 중 4개가 기대한 대로 답했다

| 질문 | 기대한 것 | 실제 결과 | 판정 |
| --- | --- | --- | :---: |
| React로 만든 프로젝트 찾아줘 | React 글만 소개한다 | 5개를 소개했지만 **React Native 글 1개가 섞였다** | 🔺 |
| RAG 챗봇에서 환각을 줄인 방법 알려줘 | 방법이 적힌 글을 근거로 답한다 | 16번 글에서 방법 2가지를 찾았다 | ✅ |
| 댓글 피드백 정리해줘 | 댓글을 갈래로 나눈다 | 댓글 4개를 질문과 고칠 점으로 나눴다 | ✅ |
| 본문을 어떻게 구성하면 좋을까? | 비슷한 글을 참고해 제안한다 | 비슷한 글 3개를 보고 순서를 제안했다 | ✅ |
| **Svelte로 만든 프로젝트 있어?** | 없다고 답한다 | **근거가 부족하다고 답했다** | ✅ |

<details>
<summary>사용한 tool, 걸린 시간, 실제 답변</summary>

**1. React로 만든 프로젝트 찾아줘** (`search_posts`, 4.8초)

> React 프로젝트 8개 중 최신 글 5개를 소개해요.
>
> - TodoFlow v2 — React로 다시 만든 할 일 관리 앱: 실패하면 체크 상태를 되돌려요
> - TypingRace: 친구와 겨루는 타자 연습 게임: 한글 조합 중 오답 판정을 해결했어요
> - 실시간 협업 칸반 보드 (React + Socket.IO): 변경 버전으로 동시 수정 충돌을 막아요
> - RunLog: React Native 러닝 기록 앱: GPS 수집을 조절해 배터리 소모를 줄여요
> - React 개발 블로그 겸 포트폴리오 (Gatsby): 글을 푸시하면 자동으로 빌드·배포해요

**2. RAG 챗봇에서 환각을 줄인 방법 알려줘** (`rag_search`, 6.2초)

> 검색 결과의 최고 유사도가 기준보다 낮으면 근거가 부족하다고 답하게 했어요. 답변에 참고 문서와 페이지도 표시해 사용자가 내용을 검증할 수 있게 했어요.

**3. 댓글 피드백 정리해줘** (16번 글에서 물음, `summarize_thread`, 11.2초)

> 댓글은 청크 크기와 문서 변경 시 임베딩 비용에 관한 질문, 근거 부족 기준값 실험을 발표에 추가하라는 제안이 있었어요.
>
> **질문**
>
> - minji_os님은 청크를 줄였을 때 답이 짧아지거나 맥락이 끊기는지 물었고, ai_seoyeon님은 overlap을 두고 같은 문서의 청크를 이어 context에 넣었다고 답했어요.
> - jun_backend님은 문서를 바꿀 때마다 임베딩을 다시 만드는지와 비용을 물었어요.
>
> **고칠 점**
>
> - jungle_coach님은 근거 부족 기준값을 정한 실험 결과를 발표에 포함하면 좋겠다고 제안했어요.

**4. 본문을 어떻게 구성하면 좋을까?** ("회의록 챗봇" 글을 쓰며 물음, `rag_search`, 7.8초)

> 문서 수집부터 답변 생성까지의 흐름을 순서대로 설명하고, 검색 품질을 높이기 위해 고민하거나 개선한 점을 덧붙이면 좋아요.
>
> - 날짜와 참석자를 보여 주는 회의록 RAG 챗봇: 회의별 날짜와 참석자 표시를 설명해요
> - 강의 자료로 답하는 RAG Q&A 챗봇: 수집부터 답변까지 단계를 나눠요
> - 팀 문서로 답하는 사내 위키 봇: 검색 문제와 개선 방법을 보여 줘요
>
> **구성 순서**
>
> - 회의록 수집과 날짜·참석자 등 메타데이터 저장
> - 문서 분할과 임베딩 생성
> - 질문과 관련 회의를 검색하는 방식
> - 검색 결과를 바탕으로 답변을 생성하는 방식
>
> **고민과 개선**
>
> - 비슷한 회의가 많을 때 관련 회의를 찾는 문제
> - 최신 회의를 먼저 보여 주기 위해 적용한 방법

**5. Svelte로 만든 프로젝트 있어?** (`search_posts` → `rag_search`, 9.1초)

> 관련 게시글이 부족해서 확실하게 답하기 어려워요. 찾은 글이 질문과 충분히 비슷하지 않았어요. 다른 키워드로 물어보거나 검색해 보세요.

</details>

<sub>2026-12-16, DB 사본에서 실제 AI로 실행했다. AI 문장과 시간은 실행할 때마다 조금 다르다.<br/>1번은 "React"라는 낱말로 찾아 "React Native"도 함께 나왔다.</sub>

<kbd>[다음: 배운 점과 한계 ▶](#s5)</kbd>

---

<a id="s5"></a>

# 5. 배운 점과 한계

## <picture><source media="(prefers-color-scheme: dark)" srcset="images/heading-bar-dark.png"><img src="images/heading-bar-light.png" alt="" height="28" align="absmiddle"></picture> 배운 점: MCP는 처음 생각과 달랐다

| 처음 생각 | 만들어 보고 알게 된 것 |
| --- | --- |
| MCP를 구현하려면 **서버를 만들어야** 한다 | tool을 **같은 모양으로 만들면** Agent가 직접 부를 수 있다 |
| tool 안에서는 **LLM이 일한다** | 꼭 그렇지 않다. 8개 중 **4개는 LLM 없이** 글을 찾는다 |

<br/>

## <picture><source media="(prefers-color-scheme: dark)" srcset="images/heading-bar-dark.png"><img src="images/heading-bar-light.png" alt="" height="28" align="absmiddle"></picture> 한계와 개선할 점

| 한계 | 개선한다면 |
| --- | --- |
| "그중에 첫 번째 글은?"처럼 **이어지는 질문**을 이해하지 못한다 | 앞의 대화를 함께 보낸다 |
| 유사도 기준을 **질문 26개로만** 정했다 | 실제 사용자의 질문을 모아 다시 실험한다 |
| **다른 AI 앱**은 이 tool을 쓸 수 없다 | MCP 서버로 연다 |

**다시 보기**: <kbd>[RAG](#rag-result)</kbd> <kbd>[MCP tool](#mcp-result)</kbd> <kbd>[Agent](#agent-result)</kbd> <kbd>[데이터 구조](#data)</kbd>

---

<a id="s6"></a>

# 6. 실행 방법, API, 데이터 구조

## <picture><source media="(prefers-color-scheme: dark)" srcset="images/heading-bar-dark.png"><img src="images/heading-bar-light.png" alt="" height="28" align="absmiddle"></picture> 실행 방법과 환경 변수

Windows PowerShell에서 위에서 아래로 실행한다.

```powershell
# 1. 내려받기
git clone -b RyuSunwoo/ai_forum https://github.com/9192o/week16-ai-forum.git
cd week16-ai-forum

# 2. 설치하기
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 3. 설정 파일 만들기: 만든 .env를 열어 API 키를 넣는다
copy .env.example .env

# 4. 예시 글 33개 넣기: 키가 있으면 AI 요약까지 만들어 1분쯤 걸린다
python seed/load_seed.py

# 5. 실행하고 http://localhost:5000 열기
flask run
```

**API 키가 없어도 게시판은 쓸 수 있다.** 키를 나중에 넣었다면 4번과 5번을 다시 실행한다.

**환경 변수**: `.env`에 적는다. **API 키만 넣고** 나머지는 그대로 두면 된다.

| 이름 | 무엇인가 | 기본값 |
| --- | --- | --- |
| `OPENAI_API_KEY` | OpenAI API 키 | 없음 (**AI 기능만 꺼진다**) |
| `OPENAI_CHAT_MODEL` | 답변을 만드는 모델 | `gpt-6-luna` |
| `OPENAI_EMBEDDING_MODEL` | 글의 뜻을 숫자로 바꾸는 모델 | `text-embedding-3-large` |
| `DATABASE_PATH` | 글을 저장하는 파일 | `instance/board.db` |

**테스트 실행**: `python -m unittest discover -s tests -t .`

<br/>

## <picture><source media="(prefers-color-scheme: dark)" srcset="images/heading-bar-dark.png"><img src="images/heading-bar-light.png" alt="" height="28" align="absmiddle"></picture> API 목록

<table>
  <tr><th>기능</th><th>메서드</th><th>주소</th><th>하는 일</th></tr>
  <tr><td rowspan="5"><b>게시글</b></td><td>GET</td><td><code>/api/posts</code> ⭐</td><td>목록, 검색(<code>q</code>, <code>tags</code>, <code>page</code>)</td></tr>
  <tr><td>GET</td><td><code>/api/posts/&lt;id&gt;</code> ⭐</td><td>글 상세</td></tr>
  <tr><td>POST</td><td><code>/api/posts</code> ⭐</td><td>글 저장</td></tr>
  <tr><td>GET</td><td><code>/api/posts/popular</code></td><td>인기 글</td></tr>
  <tr><td>GET</td><td><code>/api/tags</code></td><td>자주 쓰는 태그</td></tr>
  <tr><td rowspan="2"><b>댓글과 좋아요</b></td><td>POST</td><td><code>/api/posts/&lt;id&gt;/comments</code> ⭐</td><td>댓글 저장</td></tr>
  <tr><td>POST · DELETE</td><td><code>/api/posts/&lt;id&gt;/like</code></td><td>좋아요, 취소</td></tr>
  <tr><td rowspan="4"><b>AI</b></td><td>POST</td><td><code>/api/agent/run</code> ⭐</td><td>AI 도우미, AI 검토</td></tr>
  <tr><td>POST</td><td><code>/api/rag/ask</code> ⭐</td><td>Agent 없이 RAG로만 답하기</td></tr>
  <tr><td>POST</td><td><code>/api/posts/&lt;id&gt;/summary</code></td><td>AI 요약</td></tr>
  <tr><td>POST</td><td><code>/api/draft</code></td><td>링크로 AI 초안 만들기</td></tr>
  <tr><td><b>서버</b></td><td>GET</td><td><code>/api/health</code></td><td>서버 상태 확인</td></tr>
</table>

<sub>⭐ 과제의 필수 API 6개</sub>

<br/>

<a id="data"></a>

## <picture><source media="(prefers-color-scheme: dark)" srcset="images/heading-bar-dark.png"><img src="images/heading-bar-light.png" alt="" height="28" align="absmiddle"></picture> 데이터 구조

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/data-model-dark.png">
  <img src="images/data-model.png" alt="SQLite 테이블 7개의 관계. 글(posts) 하나에 댓글(comments), 글과 태그 연결(post_tags), RAG용 조각(chunks)이 여러 개 이어진다. 태그(tags)는 글과 태그 연결을 거쳐 글과 이어지고, 댓글 하나에서도 조각이 나온다. Agent 기록은 따로 남긴다. 질문 한 번(agent_runs)에 tool 호출(tool_logs)이 여러 개 이어진다" width="100%">
</picture>

- **글이 중심이다.** 글 하나에 댓글과 태그가 여러 개 이어진다. 태그는 여러 글이 함께 쓰므로 연결 테이블을 따로 둔다.

- **RAG는 조각에서 찾는다.** 글과 댓글을 나눠, 뜻을 담은 숫자와 함께 저장한다.

- **Agent는 과정을 남긴다.** 질문마다 판단한 과정과 답, 부른 tool을 기록한다. 답이 이상하면 어디서 틀렸는지 찾을 수 있다.

<sub>번호 칸(`id`)을 포함한 전체 칸은 [schema.sql][c-schema]에 있다.</sub>

[repo-sha]: https://github.com/9192o/week16-ai-forum/tree/5439c0de6009d8e8f8c5bad2c23327e45ddca42b
[c-registry]: https://github.com/9192o/week16-ai-forum/blob/5439c0de6009d8e8f8c5bad2c23327e45ddca42b/mcp_tools/registry.py#L168-L197
[c-get-post]: https://github.com/9192o/week16-ai-forum/blob/5439c0de6009d8e8f8c5bad2c23327e45ddca42b/mcp_tools/get_post.py#L6-L19
[c-loop]: https://github.com/9192o/week16-ai-forum/blob/5439c0de6009d8e8f8c5bad2c23327e45ddca42b/agent/agent.py#L198-L214
[c-picked]: https://github.com/9192o/week16-ai-forum/blob/5439c0de6009d8e8f8c5bad2c23327e45ddca42b/agent/agent.py#L233-L242
[c-finish]: https://github.com/9192o/week16-ai-forum/blob/5439c0de6009d8e8f8c5bad2c23327e45ddca42b/agent/agent.py#L264-L283
[c-guides]: https://github.com/9192o/week16-ai-forum/blob/5439c0de6009d8e8f8c5bad2c23327e45ddca42b/agent/prompts.py#L45-L73
[c-chunker]: https://github.com/9192o/week16-ai-forum/blob/5439c0de6009d8e8f8c5bad2c23327e45ddca42b/rag/chunker.py
[c-retrieve]: https://github.com/9192o/week16-ai-forum/blob/5439c0de6009d8e8f8c5bad2c23327e45ddca42b/rag/retriever.py#L83-L108
[c-rag-search]: https://github.com/9192o/week16-ai-forum/blob/5439c0de6009d8e8f8c5bad2c23327e45ddca42b/mcp_tools/rag_search.py#L28-L36
[c-schema]: https://github.com/9192o/week16-ai-forum/blob/5439c0de6009d8e8f8c5bad2c23327e45ddca42b/schema.sql
