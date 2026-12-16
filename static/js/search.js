/* 06 검색: 키워드 + 태그 필터. 입력하는 대로 결과가 바뀌고, 조건이 없으면 인기 글 4개를 보여 준다.
   검색 조건은 모두 주소창(?q=&tags=&page=)에 둔다.
   왜: 조건을 JS 변수에만 두면 상세에 갔다가 "뒤로"를 눌렀을 때 검색 결과가 사라진다. */

const input = document.getElementById("q");
const grid = document.getElementById("grid");
const title = document.getElementById("result-title");
const empty = document.getElementById("empty");
const pager = document.getElementById("pager");
const filters = document.getElementById("filters");

// ---------------------------------------------------------------- 돌아가기
// 왜 history.back()만 쓰지 않나: 태그나 페이지를 바꿀 때마다 방문 기록이 쌓여서, 뒤로 한 번으로는 검색 화면을 못 나간다.
// 그래서 검색 화면 안에서 기록이 몇 칸 쌓였는지(depth)와 어디서 왔는지(from)를 기록 자체(history.state)에 적어 두고,
// 그만큼 한 번에 되돌아간다. 새로 고침하거나 상세에 다녀와도 history.state는 남아 있다.
if (!history.state) history.replaceState({ from: cameFrom(), depth: 0 }, "");

/** 검색을 열기 직전 화면의 주소. 주소를 직접 입력해서 들어왔거나 다른 사이트에서 왔으면 null. */
function cameFrom() {
  if (!document.referrer) return null;
  const url = new URL(document.referrer);
  return url.origin === location.origin && url.pathname !== "/search" ? url.pathname + url.search : null;
}

const backBtn = document.getElementById("back-btn");
if (history.state.from) backBtn.href = history.state.from;
backBtn.addEventListener("click", (e) => {
  if (e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return; // 새 탭으로 열기는 브라우저에 맡긴다
  const { from, depth } = history.state;
  // 검색을 새 탭으로 열었으면 되돌아갈 기록이 없다. 이때와 from이 없을 때는 링크 주소로 그냥 이동한다.
  if (!from || history.length <= depth + 1) return;
  e.preventDefault();
  history.go(-(depth + 1)); // 새로 여는 게 아니라 "뒤로 가기"라서, 방문 기록에 같은 화면이 두 번 쌓이지 않는다
});

// ---------------------------------------------------------------- 검색 조건 (주소창 ↔ 화면)
let state = readURL();

function readURL() {
  const params = new URLSearchParams(location.search);
  return {
    q: (params.get("q") || "").trim(),
    tags: (params.get("tags") || "").split(",").map((t) => t.trim()).filter(Boolean),
    page: Number(params.get("page")) || 1,
  };
}

function searchURL({ q, tags, page }) {
  const next = new URLSearchParams();
  if (q) next.set("q", q);
  if (tags.length) next.set("tags", tags.join(","));
  if (page > 1) next.set("page", page);
  return `/search${next.toString() ? "?" + next : ""}`;
}

/** 한글을 쓰는 중에 끝에 남는 낱자를 뺀다: "게시ㅍ" → "게시".
 *  왜: "게시판"을 치는 도중의 "게시ㅍ"은 어느 글에도 없어서, 그대로 찾으면 "검색 결과가 없어요"가 잠깐씩 번쩍인다. */
const cleanQuery = (text) => text.replace(/[ㄱ-ㅎㅏ-ㅣ]+$/, "").trim();

/** 조건을 바꾸고 새로 고침 없이 다시 찾는다. 조건이 바뀌면 1페이지부터.
 *  typing: 글자를 칠 때는 주소를 "덮어쓴다". 글자마다 방문 기록이 쌓이면 뒤로 가기를 여러 번 눌러야 하기 때문이다. */
function update(changes, { typing = false } = {}) {
  clearTimeout(typingTimer); // 기다리던 입력 검색이 있으면 지금 검색이 대신한다
  state = { ...state, page: 1, ...changes };
  const { from, depth } = history.state;
  if (typing) history.replaceState({ from, depth }, "", searchURL(state));
  else history.pushState({ from, depth: depth + 1 }, "", searchURL(state));
  renderFilters();
  loadResults({ paging: "page" in changes });
}

// ---------------------------------------------------------------- 입력하면 바로 검색
// 왜 0.25초 기다리나: 글자마다 서버를 부르면 "React" 한 단어에 요청이 5번 간다. 손이 잠깐 멈췄을 때 한 번만 찾는다.
const TYPING_DELAY_MS = 250;
let typingTimer;

input.addEventListener("input", () => {
  clearTimeout(typingTimer);
  typingTimer = setTimeout(() => {
    const q = cleanQuery(input.value);
    if (q !== state.q) update({ q }, { typing: true });
  }, TYPING_DELAY_MS);
});

// 엔터: 기다리지 않고 바로 찾는다.
document.getElementById("search-form").addEventListener("submit", (e) => {
  e.preventDefault();
  update({ q: input.value.trim() }, { typing: true });
});

// 뒤로·앞으로 가기: 주소에 적힌 조건으로 화면을 되돌린다.
window.addEventListener("popstate", () => {
  clearTimeout(typingTimer);
  state = readURL();
  input.value = state.q;
  renderFilters();
  loadResults();
});

// ---------------------------------------------------------------- 태그 필터 칩
const sameTag = (a, b) => a.toLowerCase() === b.toLowerCase(); // 태그 비교는 대소문자 무시
let popularTags = [];

function renderFilters() {
  const { tags } = state;
  // 적용된 태그(초록 + ×)를 앞에, 그다음 많이 쓰인 추천 태그(테두리)를 채워 Figma처럼 4개 안팎으로 보여 준다.
  const suggestions = popularTags.filter((t) => !tags.some((s) => sameTag(s, t)))
    .slice(0, Math.max(4 - tags.length, 3));

  const chip = (t, isSelected) => `
    <button class="filter-chip${isSelected ? " is-selected" : ""}" type="button" data-tag="${esc(t)}"
            aria-pressed="${isSelected}" aria-label="${esc(t)} 태그 ${isSelected ? "해제" : "적용"}">
      #${esc(t)}${isSelected ? `<img src="${IMG("icon-remove.svg")}" width="12" height="12" alt="">` : ""}
    </button>`;
  filters.querySelectorAll("[data-tag]").forEach((el) => el.remove());
  filters.insertAdjacentHTML("beforeend",
    tags.map((t) => chip(t, true)).join("") + suggestions.map((t) => chip(t, false)).join(""));
}

filters.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-tag]");
  if (!btn) return;
  const { tag } = btn.dataset;
  const isOn = state.tags.some((s) => sameTag(s, tag));
  // 방금 친 글자가 아직 검색되기 전일 수 있어서, 입력 칸의 값도 같이 반영한다
  update({ q: cleanQuery(input.value), tags: isOn ? state.tags.filter((s) => !sameTag(s, tag)) : [...state.tags, tag] });
  // 칩을 새로 그리면 키보드 포커스가 사라지므로 같은 태그에 돌려준다 (추천에서 빠졌으면 첫 칩)
  const chips = [...filters.querySelectorAll("[data-tag]")];
  (chips.find((el) => sameTag(el.dataset.tag, tag)) || chips[0])?.focus();
});

async function loadTags() {
  try { popularTags = (await api("/api/tags?limit=12")).tags; } catch { /* 추천 태그는 없어도 검색은 된다 */ }
  renderFilters();
}

// ---------------------------------------------------------------- 결과
let lastRequest = 0;

function titleHTML({ q, tags }, total) {
  // "'React' 검색 결과 8개" — 검색어(없으면 태그)를 초록으로 강조
  return `'<em>${esc(q || tags.map((t) => `#${t}`).join(" "))}</em>' 검색 결과 ${total}개`;
}

async function loadResults({ paging = false } = {}) {
  // 왜 번호를 매기나: 요청을 보낸 순서대로 답이 온다는 보장이 없다. "Re"의 답이 "React"의 답보다 늦게 오면
  // 화면이 옛 결과로 덮인다. 그래서 가장 마지막에 보낸 요청의 답만 화면에 그린다.
  const request = ++lastRequest;
  const current = state;
  const searching = Boolean(current.q || current.tags.length);
  try {
    // 조건이 없을 때: 글 전체를 쏟아 내는 대신 메인 배너와 같은 인기 글 4개만 보여 준다.
    const data = searching
      ? await api(`/api/posts?${new URLSearchParams({ q: current.q, tags: current.tags.join(","), page: current.page })}`)
      : await api("/api/posts/popular?limit=4");
    if (request !== lastRequest) return;

    if (searching) title.innerHTML = titleHTML(current, data.total);
    else title.textContent = data.posts.length ? "인기 포트폴리오" : "검색어를 입력하거나 태그를 골라 보세요";
    grid.innerHTML = data.posts.map(cardHTML).join("");
    if (paging) playOnce(grid, "is-paging"); // 입력 중에는 결과가 계속 바뀌어서, 움직이면 오히려 느리고 어지럽다
    grid.hidden = data.posts.length === 0;
    empty.hidden = !searching || data.total > 0;
    renderPager(pager, searching ? data : { page: 1, total_pages: 1 }, {
      hrefFor: (n) => searchURL({ ...current, page: n }),
      onGo: (n) => {
        update({ page: n });
        window.scrollTo({ top: 0, behavior: reducedMotion() ? "auto" : "smooth" });
      },
    });
  } catch (err) {
    if (request !== lastRequest) return;
    // 검색어는 바뀌었는데 옛 결과가 남아 있으면 새 결과로 오해하므로 비운다
    title.textContent = err.message;
    grid.innerHTML = "";
    empty.hidden = true;
    pager.innerHTML = "";
  }
}

// 06-1 "AI 도우미에게 물어보기": 키워드가 정확히 일치하지 않아도 뜻으로 찾아 줄 수 있어서, 검색어를 질문으로 넘긴다.
document.getElementById("ask-ai").addEventListener("click", () => {
  const label = state.q || state.tags.join(", ");
  chat.open({ ask: label ? `'${label}' 관련 프로젝트 있어?` : "" });
});

input.value = state.q;
if (!state.q) input.focus();
loadTags();
loadResults();
