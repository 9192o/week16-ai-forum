/* AI 도우미 챗봇 패널 (Figma chatPanel: empty / loading / answer / insufficient / error)

   하는 일은 세 가지뿐이다.
   1) 지금 어느 화면인지(페이지 맥락)와 질문을 /api/agent/run에 보낸다.
   2) 돌아온 JSON(answer, references, used_tools, insufficient)을 그대로 그린다.
   3) 대화를 sessionStorage에 남겨, 참고 게시글을 눌러 화면이 바뀌어도 이어서 본다.
   판단(어떤 tool을 쓸지, 근거가 충분한지)은 모두 서버의 Agent가 한다. 화면은 결과만 보여 준다. */

const chat = (() => {
  const el = (id) => document.getElementById(id);
  const panel = el("chat-panel");
  const fab = el("ai-fab");
  const log = el("chat-log");
  const form = el("chat-form");
  const input = el("chat-input");
  const sendBtn = el("chat-send");

  // ---------------------------------------------------------------- 페이지 맥락
  // "이 프로젝트", "댓글"이 어느 글을 가리키는지 Agent가 알아야 해서 질문과 함께 보낸다.
  const postId = Number(document.body.dataset.postId) || null;
  const pageType = postId ? "detail" : document.body.dataset.page === "write" ? "write" : "list";

  // 페이지별 추천 질문 (결정사항 5장). 과제가 요구한 Agent 요청 유형 4가지를 버튼 하나로 시연할 수 있다.
  const PAGES = {
    list: {
      context: "현재 페이지 · 포트폴리오 목록",
      guide: "어떤 프로젝트를 찾고 있나요?",
      suggestions: ["React로 만든 프로젝트 찾아줘", "백엔드 포트폴리오 추천해줘", "RAG를 써 본 프로젝트 있어?"],
    },
    detail: {
      context: `현재 글 · #${postId}`,
      guide: "이 프로젝트에 대해 물어보세요",
      suggestions: ["이 프로젝트에 쓰인 기술 스택 정리해줘", "댓글 피드백 정리해줘", "비슷한 프로젝트 찾아줘"],
    },
    write: {
      context: "현재 페이지 · 글쓰기",
      guide: "글쓰기를 도와드릴까요?",
      suggestions: ["본문을 어떻게 구성하면 좋을까?", "비슷한 프로젝트가 이미 있을까?"],
    },
  };
  const page = PAGES[pageType];

  // ---------------------------------------------------------------- 대화 저장
  // localStorage가 아니라 sessionStorage: 탭을 닫으면 지워진다. 어제 물어본 대화가 오늘 남아 있을 이유가 없다.
  const KEY = "chat";
  let messages = [];
  let loading = false;
  let turn = 0; // 질문 번호. "새 대화"를 누른 뒤 늦게 도착한 예전 답을 버리는 데 쓴다.

  const isOpen = () => fab.getAttribute("aria-expanded") === "true";
  function save() {
    sessionStorage.setItem(KEY, JSON.stringify({ open: isOpen(), messages }));
  }
  function restore() {
    try {
      const saved = JSON.parse(sessionStorage.getItem(KEY) || "{}");
      return { open: Boolean(saved.open), messages: Array.isArray(saved.messages) ? saved.messages : [] };
    } catch {
      return { open: false, messages: [] };
    }
  }

  // ---------------------------------------------------------------- 그리기
  // 답변은 LLM이 쓴 글이고 제목은 사용자가 쓴 글이다. 둘 다 믿을 수 없는 값이라 반드시 esc()를 거친다.
  function refsHTML(refs, insufficient) {
    if (!refs?.length) return "";
    // 카드가 3개부터는 패널 폭을 넘는다. 더 있다는 것을 글로도 알려 준다.
    const title = insufficient ? "가장 가까운 게시글 (유사도 낮음)" : `참고 게시글 ${refs.length}개${refs.length > 2 ? " · 옆으로 넘겨 보세요" : ""}`;
    // 글쓰기 화면에서는 새 탭으로 연다. 같은 탭에서 열면 쓰던 글이 사라진다.
    const items = refPostsHTML(refs, { newTab: pageType === "write", weak: insufficient });
    return `<div class="chat-part"><p class="chat-part__title">${title}</p>${items}</div>`;
  }

  function messageHTML(m) {
    if (m.role === "user") return `<p class="chat-user">${esc(m.text)}</p>`;
    if (m.role === "loading") {
      // 어떤 tool을 쓰는 중인지는 아직 표시하지 않는다. 서버가 답을 한 번에 돌려줘서 화면은 알 수 없고, 짐작해서 쓰면 거짓이 된다.
      return `<div class="chat-ai"><div class="chat-dots" aria-hidden="true"><span></span><span></span><span></span></div>
        <p class="chat-ai__text is-sub">관련 게시글을 찾고 있어요…</p></div>`;
    }
    if (m.role === "error") {
      return `<div class="chat-ai fail">${failHTML(m, { fallback: "답변을 만들지 못했어요", help: "잠시 뒤에 다시 시도해 주세요.", retry: true })}</div>`;
    }
    return `<div class="chat-ai"><p class="chat-ai__text">${esc(m.answer)}</p>${refsHTML(m.references, m.insufficient)}${toolStepsHTML(m.used_tools)}</div>`;
  }

  /** arriving: 방금 주고받은 말이면 살짝 올라오며 나타난다. 저장해 둔 대화를 다시 그릴 때는 쓰지 않는다. */
  function append(m, { arriving = false } = {}) {
    log.insertAdjacentHTML("beforeend", messageHTML(m));
    if (arriving) playOnce(log.lastElementChild, "is-arriving");
    return log.lastElementChild;
  }

  /** 마지막 질문을 대화창 맨 위에 맞춘다. 맨 아래로 내리면 긴 답변의 첫 줄을 다시 찾아 올라가야 한다. */
  function scrollToLastQuestion({ smooth = false } = {}) {
    const last = [...log.querySelectorAll(".chat-user")].pop();
    if (last) log.scrollTo({ top: last.offsetTop - 16, behavior: smooth && !reducedMotion() ? "smooth" : "auto" });
  }

  const suggestHTML = (text) => `<button class="suggest-chip" type="button" data-ask="${esc(text)}">${esc(text)}</button>`;

  /** 대화가 있는지, 답을 기다리는 중인지에 맞춰 나머지 부분을 켜고 끈다. */
  function syncState() {
    const empty = messages.length === 0;
    el("chat-empty").hidden = !empty;
    log.hidden = empty;
    el("chat-new").hidden = empty;
    sendBtn.disabled = loading;

    // 이미 물어본 추천 질문은 다시 권하지 않는다. 답을 기다리는 동안은 숨긴다(Figma 05-1).
    const asked = new Set(messages.filter((m) => m.role === "user").map((m) => m.text));
    const rest = empty || loading ? [] : page.suggestions.filter((s) => !asked.has(s));
    el("chat-more").innerHTML = rest.map(suggestHTML).join("");
    el("chat-more").hidden = rest.length === 0;
  }

  // ---------------------------------------------------------------- 질문하기
  let getDraft = null; // 글쓰기 화면이 등록한다. "비슷한 프로젝트가 이미 있을까?"에는 지금 쓰고 있는 글이 필요하다.

  async function request(text) {
    const myTurn = ++turn;
    loading = true;
    syncState();
    const bubble = append({ role: "loading" }, { arriving: true });
    scrollToLastQuestion({ smooth: true });

    let reply;
    try {
      const body = { request: text, page: { type: pageType, post_id: postId }, mode: "chat" };
      if (getDraft) body.draft = getDraft();
      const data = await api("/api/agent/run", { method: "POST", body });
      reply = { role: "ai", answer: withoutNote(data.answer, data.note), insufficient: data.insufficient, references: data.references, used_tools: data.used_tools };
    } catch (err) {
      reply = { role: "error", message: err.message, used_tools: err.usedTools };
    }
    if (myTurn !== turn) return; // 기다리는 사이 "새 대화"를 눌렀다면 이 답은 버린다

    bubble.remove();
    loading = false;
    messages.push(reply);
    append(reply, { arriving: true });
    syncState();
    scrollToLastQuestion({ smooth: true });
    save();
  }

  function ask(raw) {
    const text = raw.trim();
    if (!text || loading) return; // 답을 기다리는 동안 또 보내지 않는다(중복 호출 = 비용)
    const m = { role: "user", text };
    messages.push(m);
    append(m, { arriving: true });
    save();
    request(text);
  }

  function retry() {
    if (loading || messages.at(-1)?.role !== "error") return;
    messages.pop();
    log.lastElementChild.remove();
    request(messages.at(-1).text);
  }

  function reset() {
    turn += 1;
    loading = false;
    messages = [];
    log.innerHTML = "";
    syncState();
    save();
    input.focus();
  }

  // ---------------------------------------------------------------- 열고 닫기
  function open({ ask: question, restored = false } = {}) {
    panel.classList.remove("is-closing");
    panel.classList.toggle("is-restored", restored); // 화면만 바뀌었을 뿐 사용자가 연 게 아니니, 여는 움직임 없이 그대로 보여 준다
    panel.hidden = false;
    fab.classList.toggle("is-restored", restored);
    fab.setAttribute("aria-expanded", "true");
    fab.setAttribute("aria-label", "AI 도우미 닫기");
    scrollToLastQuestion();
    if (!restored) input.focus(); // 화면이 바뀔 때마다 포커스를 뺏지 않는다
    if (question) ask(question);
    save();
  }

  function close({ refocus = true } = {}) {
    fab.classList.remove("is-restored");
    fab.setAttribute("aria-expanded", "false");
    fab.setAttribute("aria-label", "AI 도우미 열기");
    const hide = () => {
      if (isOpen()) return; // 닫히는 도중에 다시 열었다면 숨기지 않는다
      panel.hidden = true;
      panel.classList.remove("is-closing");
    };
    if (reducedMotion()) hide();
    else {
      panel.classList.remove("is-restored");
      panel.classList.add("is-closing");
      // animationend를 기다리지 않는다: 뒤에 있는 탭에서는 애니메이션이 멈춰 신호가 오지 않고, 패널이 닫히지 않는다.
      setTimeout(hide, 120); // CSS chat-out과 같은 시간
    }
    save();
    if (refocus) fab.focus(); // 키보드 사용자가 길을 잃지 않게, 열었던 버튼으로 돌려보낸다
  }

  // ---------------------------------------------------------------- 시작
  el("chat-context").textContent = page.context;
  el("chat-guide").textContent = page.guide;
  el("chat-suggest").innerHTML = page.suggestions.map(suggestHTML).join("");

  fab.addEventListener("click", () => (isOpen() ? close() : open()));
  el("chat-close").addEventListener("click", () => close());
  el("chat-new").addEventListener("click", reset);
  panel.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  panel.addEventListener("click", (e) => {
    const chip = e.target.closest("[data-ask]");
    if (chip) ask(chip.dataset.ask);
    if (e.target.closest("[data-retry]")) retry();
  });
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    if (loading) return; // 쓰던 질문은 지우지 않고 그대로 둔다
    const text = input.value;
    input.value = "";
    ask(text);
  });

  const saved = restore();
  messages = saved.messages;
  // 답을 기다리는 중에 화면을 옮겼다면 질문만 남아 있다. 답은 받을 수 없으니 다시 시도할 수 있게 알려 준다.
  if (messages.at(-1)?.role === "user") messages.push({ role: "error", message: "화면을 옮기면서 답변을 받지 못했어요." });
  messages.forEach(append);
  syncState();
  if (saved.open) open({ restored: true });

  return {
    open,
    close,
    /** 상세 화면이 글을 불러온 뒤 제목을 알려 준다 → "현재 글 · #8 제목" */
    setPostTitle(title) { el("chat-context").textContent = `${page.context} ${title}`; },
    /** 글쓰기 화면이 "지금 쓰고 있는 글"을 꺼내는 함수를 등록한다 */
    setDraftSource(fn) { getDraft = fn; },
  };
})();
