/* 모든 화면이 같이 쓰는 도구: API 호출, 글자 이스케이프, 카드·페이지 번호 그리기, 좋아요 기록 */

const IMG = (name) => `${window.STATIC}img/${name}`;
const FALLBACK_THUMB = IMG("thumb-fallback.svg");

/** API 호출. 서버의 오류 모양 {ok:false, error:{code, message, fields}}을 예외로 바꿔 화면 코드가 try/catch 하나로 처리하게 한다. */
class ApiError extends Error {
  constructor(error, status) {
    super(error?.message || "요청을 처리하지 못했어요");
    this.code = error?.code || "unknown";
    this.fields = error?.fields || {};
    this.usedTools = error?.used_tools || []; // Agent가 실패했을 때 어떤 tool에서 멈췄는지 (챗봇이 칩으로 보여 준다)
    this.status = status;
  }
}

async function api(path, { method = "GET", body } = {}) {
  let res;
  try {
    res = await fetch(path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError({ code: "network", message: "서버에 연결하지 못했어요. 잠시 뒤 다시 시도해 주세요" }, 0);
  }
  const data = await res.json().catch(() => null);
  if (!res.ok || !data || data.ok === false) throw new ApiError(data?.error, res.status);
  return data;
}

/** 사용자가 쓴 글을 innerHTML에 넣기 전에 반드시 거친다. 제목에 <script>를 써도 글자로만 보이게 (XSS 방지). */
function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]
  ));
}

/** "2026-12-14T16:40:00" → "2026.12.14" */
function fmtDate(iso) {
  if (!iso) return "";
  const [y, m, d] = iso.slice(0, 10).split("-");
  return `${y}.${m}.${d}`;
}

/** 썸네일 이미지. 주소가 없으면 대체 이미지, 주소가 깨지면 아래 error 리스너가 대체 이미지로 바꾼다. */
function thumbImg(url, cls = "thumb-img") {
  const src = url ? esc(url) : FALLBACK_THUMB;
  return `<img class="${cls}" src="${src}" alt="" loading="lazy" data-fallback>`;
}
// img의 error 이벤트는 버블링되지 않아서 capture 단계(true)로 문서 전체에서 한 번에 잡는다.
document.addEventListener("error", (e) => {
  const img = e.target;
  if (img instanceof HTMLImageElement && img.hasAttribute("data-fallback") && img.src !== FALLBACK_THUMB) {
    img.src = FALLBACK_THUMB;
  }
}, true);

function tagChips(tags, max = Infinity) {
  return tags.slice(0, max).map((t) => `<span class="tag">#${esc(t)}</span>`).join("");
}

/** 날짜 | 글쓴이 (카드 12px / 배너 16px 공용) */
function metaRow(parts, { divider = "divider-sm.svg", w = 10, h = 1 } = {}) {
  const line = `<span class="meta__divider" aria-hidden="true"><img src="${IMG(divider)}" width="${w}" height="${h}" alt=""></span>`;
  return parts.map((p) => `<span class="meta__text">${p}</span>`).join(line);
}

/** 목록·검색 카드 (Figma link_div). 설명 자리에는 AI 요약, 아직 없으면 본문 앞부분을 쓴다. */
function cardHTML(post) {
  const summary = post.ai_summary || post.excerpt || "";
  return `
    <a class="card" href="/posts/${post.id}">
      <div class="card__info">
        <div class="card__text">
          <p class="card__title">${esc(post.title)}</p>
          <p class="card__summary">${esc(summary)}</p>
          <div class="meta">${metaRow([fmtDate(post.created_at), esc(post.author)])}</div>
        </div>
        <div class="tag-list">${tagChips(post.tags, 3)}</div>
      </div>
      <div class="card__thumb">${thumbImg(post.thumbnail_url)}</div>
    </a>`;
}

// tool 이름은 개발자용이라 쉬운 이름을 앞에 쓴다 (결정사항 3장 대응표)
const TOOL_LABELS = {
  search_posts: "게시글 검색",
  rag_search: "의미 검색",
  get_post: "상세 조회",
  summarize_post: "게시글 요약",
  summarize_thread: "댓글 요약",
  suggest_tags: "태그 추천",
  detect_duplicate: "유사도 판단",
  create_post_draft: "AI 초안 만들기",
};
// 유사도 숫자(0.83)는 사용자에게 의미가 없어서 3단계 말로만 보여 준다. 숫자는 로그와 README에 남긴다.
const LEVEL_LABELS = { high: "유사도 높음", mid: "유사도 중간", low: "유사도 낮음" };

/** 서버는 답변 끝에 실패 이유(note)를 붙여 보낸다. 화면에서는 같은 이유가 tool 목록에 나오므로 글에서는 뺀다. */
function withoutNote(text, note) {
  return note && text.endsWith(note) ? text.slice(0, -note.length).trimEnd() : text;
}

const STEP_STATES = {
  ok: { icon: "step-ok.svg", text: "완료" },
  failed: { icon: "step-fail.svg", text: "실패" },
  running: { icon: "spinner.svg", text: "진행 중" },
};

/** 사용한 tool을 부른 순서대로 한 줄씩 (디자인 7-1안). AI 요약·AI 검토·챗봇이 같이 쓰고, 성공과 실패가 같은 모양이다.
 *  왜 칩 대신 목록인가: Agent가 어디까지 했고 어디서 멈췄는지가 순서대로 보인다.
 *  색만으로 구분하지 않게 아이콘 모양과 "완료/실패" 글자를 같이 쓴다. */
function toolStepsHTML(tools) {
  if (!tools?.length) return "";
  const items = tools.map((t) => {
    const state = STEP_STATES[t.status] || STEP_STATES.ok;
    return `<li class="step is-${esc(t.status)}">
      <img class="step__icon" src="${IMG(state.icon)}" width="18" height="18" alt="">
      <div class="step__main">
        <p class="step__line"><span class="step__label">${esc(TOOL_LABELS[t.name] || t.name)}</span><span class="step__name">${esc(t.name)}</span><span class="step__state">${state.text}</span></p>
        ${t.status === "failed" && t.reason ? `<p class="step__why">${esc(t.reason)}</p>` : ""}
      </div></li>`;
  }).join("");
  return `<ul class="steps" aria-label="사용한 tool">${items}</ul>`;
}

// 실패한 tool에 따라 "무엇이 안 됐는지"를 사용자의 말로. tool 이름은 아래 목록에 나온다.
const FAIL_TITLES = {
  summarize_post: "요약을 만들지 못했어요",
  detect_duplicate: "비슷한 글을 확인하지 못했어요",
  summarize_thread: "댓글을 정리하지 못했어요",
  search_posts: "글을 검색하지 못했어요",
  rag_search: "글을 검색하지 못했어요",
  get_post: "글을 불러오지 못했어요",
  suggest_tags: "태그를 추천하지 못했어요",
};

/** 실패 안내. 사용자가 궁금한 순서대로: 무슨 일인지(제목) → 이제 뭘 하면 되는지(설명) → 어디서 왜 멈췄는지(목록) → 할 일 하나(버튼).
 *  err: {message, used_tools}, fallback: 실패한 tool이 없을 때의 제목(예: AI 서버가 답하지 않음) */
function failHTML({ message, used_tools = [] }, { fallback, help, alwaysHelp = false, retry = false }) {
  const failed = used_tools.find((t) => t.status === "failed");
  // 실패한 tool이 없으면(예: 키 없음, AI 서버 응답 없음) 서버 문구가 이미 무엇을 하면 되는지 말해 준다. 안내를 겹쳐 쓰지 않는다.
  const text = failed ? help : alwaysHelp ? `${message} ${help}` : message;
  return `<p class="fail__title">${esc((failed && FAIL_TITLES[failed.name]) || fallback)}</p>
    <p class="fail__help">${esc(text)}</p>
    ${toolStepsHTML(used_tools)}
    ${retry ? `<button class="btn btn--primary fail__retry" type="button" data-retry>다시 시도하기</button>` : ""}`;
}

const LEVEL_BARS = { high: 3, mid: 2, low: 1 };
/** 유사도 배지. 세 단계를 글자, 막대 개수, 바탕색으로 함께 구분한다 → 색을 구별하기 어려워도 알 수 있다. */
function levelHTML(level) {
  if (!LEVEL_LABELS[level]) return "";
  const bars = [1, 2, 3].map((n) => `<i${n > LEVEL_BARS[level] ? ' class="is-off"' : ""}></i>`).join("");
  return `<span class="level level--${level}"><span class="level__bars" aria-hidden="true">${bars}</span>${LEVEL_LABELS[level]}</span>`;
}

/** 참고 게시글 묶음 (Figma refPostItem, 3안 썸네일 띠). 챗봇과 AI 검토 패널이 같이 쓴다.
 *  왜 옆으로 늘어놓나: 글이 5개여도 높이가 그대로라, 답변 글이 화면 밖으로 밀려나지 않는다.
 *  - 글이 하나면 그림을 왼쪽에 둔 가로 한 줄로 그린다(카드 하나만 덩그러니 남지 않게).
 *  - fill: 카드를 패널 너비에 꽉 채운다(글이 2개뿐인 AI 검토)
 *  - weak: 근거로 쓰지 않은 "가장 가까운 글". 점선과 흑백 그림으로 근거와 다르게 보인다. */
function refPostsHTML(refs, { newTab = false, fill = false, weak = false } = {}) {
  const cards = refs.map((r) => `
    <a class="ref-post" href="/posts/${Number(r.id)}" title="${esc(r.title)}"${newTab ? ' target="_blank" rel="noopener"' : ""}>
      <span class="ref-post__thumb">${thumbImg(r.thumbnail_url)}</span>
      <span class="ref-post__body"><span class="ref-post__title">${esc(r.title)}</span>${levelHTML(r.level)}</span>
    </a>`).join("");
  const cls = [refs.length === 1 && "is-single", fill && "is-fill", weak && "is-weak"].filter(Boolean).join(" ");
  return `<div class="ref-posts ${cls}">${cards}</div>${weak ? `<p class="ref-posts__note">답변의 근거로 쓰지 않은 글이에요.</p>` : ""}`;
}

/** 페이지 번호 (Figma pageList). 현재 페이지를 가운데에 두고 최대 5개를 보여 준다.
 *  왜 <button>이 아니라 <a href>인가: 페이지 이동은 "링크"라서, Ctrl/⌘+클릭·가운데 클릭으로 새 탭에서 열 수 있어야 한다.
 *  - hrefFor(n): 그 페이지의 주소
 *  - onGo(n): 있으면 보통 클릭은 새로 고침 없이 처리(목록), 없으면 링크 그대로 이동(검색) */
function renderPager(container, { page, total_pages }, { hrefFor, onGo } = {}) {
  if (total_pages <= 1) { container.innerHTML = ""; return; }
  const start = Math.max(1, Math.min(page - 2, total_pages - 4));
  const end = Math.min(total_pages, start + 4);
  // 갈 수 없는 이전/다음(첫·마지막 페이지)은 링크가 아니라 비활성 표시만
  const step = (n, label, icon) => (n < 1 || n > total_pages)
    ? `<span class="pager__btn" aria-disabled="true" aria-label="${label}">${icon}</span>`
    : `<a class="pager__btn" href="${hrefFor(n)}" data-go="${n}" aria-label="${label}">${icon}</a>`;
  let html = step(page - 1, "이전 페이지", `<img src="${IMG("page-prev.svg")}" width="8" height="14" alt="">`);
  for (let n = start; n <= end; n++) {
    html += `<a class="pager__btn" href="${hrefFor(n)}" data-go="${n}"${n === page ? ' aria-current="page"' : ""}>${n}</a>`;
  }
  html += step(page + 1, "다음 페이지", `<img class="pager__next-icon" src="${IMG("page-next.svg")}" width="8" height="14" alt="">`);
  container.innerHTML = html;
  container.onclick = (e) => {
    const link = e.target.closest("a[data-go]");
    // 새 탭으로 열려는 클릭(Ctrl/⌘/Shift, 가운데 버튼)은 브라우저에 맡긴다
    if (!link || !onGo || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    onGo(Number(link.dataset.go));
  };
}

/** 칸 하나의 오류 상태를 화면과 스크린 리더에 같이 반영한다 (작성·댓글 폼 공용).
 *  aria-invalid는 "이 칸이 틀렸다"를, aria-describedby는 포커스가 갔을 때 오류 문구를 같이 읽어 주게 한다. */
function setFieldState(field, message) {
  const msg = field.querySelector(".field__error");
  const input = field.querySelector("input, textarea");
  field.classList.toggle("is-error", Boolean(message));
  msg.hidden = !message;
  msg.textContent = message || "";
  if (!input) return;
  if (message) {
    input.setAttribute("aria-invalid", "true");
    input.setAttribute("aria-describedby", msg.id);
  } else {
    input.removeAttribute("aria-invalid");
    input.removeAttribute("aria-describedby");
  }
}

/** 비활성 버튼 옆 안내 문구: 버튼이 꺼져 있을 때만 보이고, 그때만 버튼과 연결해 "왜 꺼졌는지" 읽어 준다. */
function setDisabledWithHint(button, hint, disabled) {
  button.disabled = disabled;
  hint.hidden = !disabled;
  if (disabled) button.setAttribute("aria-describedby", hint.id);
  else button.removeAttribute("aria-describedby");
}

/** OS의 "동작 줄이기" 설정. 켜져 있으면 위치가 움직이는 효과(튀어나옴·미끄러짐)를 생략한다. */
const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** 한 번만 재생되는 강조 애니메이션: 클래스를 붙였다가 끝나면 뗀다 (다음에 또 붙일 수 있게).
 *  - until: 애니메이션이 여러 개일 때, 이 이름이 끝나야 뗀다
 *  - colorOnly: 색만 바뀌는 효과는 움직임이 아니라서 "동작 줄이기"에서도 보여 준다 */
function playOnce(el, className, { until, colorOnly = false } = {}) {
  if (reducedMotion() && !colorOnly) return;
  el.classList.remove(className);
  void el.offsetWidth; // 같은 클래스를 다시 붙여도 처음부터 재생되도록 스타일을 한 번 계산시킨다
  el.classList.add(className);
  const done = (e) => {
    if (until && e.animationName !== until) return;
    el.classList.remove(className);
    el.removeEventListener("animationend", done);
  };
  el.addEventListener("animationend", done);
}

/** 좋아요 기록. 회원가입이 없어서 "이 브라우저가 이미 눌렀는지"를 localStorage에 남겨 중복을 막는다. */
const likedStore = {
  KEY: "liked_posts",
  all() {
    try { return new Set(JSON.parse(localStorage.getItem(this.KEY) || "[]")); }
    catch { return new Set(); }
  },
  has(id) { return this.all().has(id); },
  set(id, liked) {
    const ids = this.all();
    liked ? ids.add(id) : ids.delete(id);
    localStorage.setItem(this.KEY, JSON.stringify([...ids]));
  },
};
