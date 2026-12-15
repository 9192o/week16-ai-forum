/* 06 검색 결과: 키워드 + 태그 필터. 검색 조건은 모두 주소창(?q=&tags=&page=)에 둔다.
   왜: 조건을 JS 변수에만 두면 상세에 갔다가 "뒤로"를 눌렀을 때 검색 결과가 사라진다. */

const params = new URLSearchParams(location.search);
const q = (params.get("q") || "").trim();
const selected = (params.get("tags") || "").split(",").map((t) => t.trim()).filter(Boolean);
const page = Number(params.get("page")) || 1;

document.getElementById("q").value = q;
if (!q) document.getElementById("q").focus();

/** 조건을 바꿔 새 주소로 이동 (태그를 고르거나 페이지를 넘길 때). 조건이 바뀌면 1페이지부터. */
function searchURL({ query = q, tags = selected, p = 1 } = {}) {
  const next = new URLSearchParams();
  if (query) next.set("q", query);
  if (tags.length) next.set("tags", tags.join(","));
  if (p > 1) next.set("page", p);
  return `/search${next.toString() ? "?" + next : ""}`;
}
function go(opts) { location.href = searchURL(opts); }

// 검색 버튼: 고른 태그는 유지한 채 키워드만 바꾼다.
document.getElementById("search-form").addEventListener("submit", (e) => {
  e.preventDefault();
  go({ query: document.getElementById("q").value.trim() });
});

// ---------------------------------------------------------------- 태그 필터 칩
const sameTag = (a, b) => a.toLowerCase() === b.toLowerCase(); // 태그 비교는 대소문자 무시

async function renderFilters() {
  const box = document.getElementById("filters");
  let popular = [];
  try { popular = (await api("/api/tags?limit=12")).tags; } catch { /* 추천 태그는 없어도 검색은 된다 */ }
  // 적용된 태그(초록 + ×)를 앞에, 그다음 많이 쓰인 추천 태그(테두리)를 채워 Figma처럼 4개 안팎으로 보여 준다.
  const suggestions = popular.filter((t) => !selected.some((s) => sameTag(s, t)))
    .slice(0, Math.max(4 - selected.length, 3));

  const chip = (t, isSelected) => `
    <button class="filter-chip${isSelected ? " is-selected" : ""}" type="button" data-tag="${esc(t)}"
            aria-pressed="${isSelected}" aria-label="${esc(t)} 태그 ${isSelected ? "해제" : "적용"}">
      #${esc(t)}${isSelected ? `<img src="${IMG("icon-remove.svg")}" width="12" height="12" alt="">` : ""}
    </button>`;
  box.insertAdjacentHTML("beforeend",
    selected.map((t) => chip(t, true)).join("") + suggestions.map((t) => chip(t, false)).join(""));

  box.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-tag]");
    if (!btn) return;
    const tag = btn.dataset.tag;
    const isOn = selected.some((s) => sameTag(s, tag));
    go({ tags: isOn ? selected.filter((s) => !sameTag(s, tag)) : [...selected, tag] });
  });
}

// ---------------------------------------------------------------- 결과
function titleHTML(total) {
  // "'React' 검색 결과 8개" — 검색어(없으면 태그)를 초록으로 강조
  const label = q || selected.map((t) => `#${t}`).join(" ");
  if (!label) return `전체 포트폴리오 ${total}개`;
  return `'<em>${esc(label)}</em>' 검색 결과 ${total}개`;
}

async function loadResults() {
  const grid = document.getElementById("grid");
  try {
    const qs = new URLSearchParams({ q, tags: selected.join(","), page });
    const data = await api(`/api/posts?${qs}`);
    document.getElementById("result-title").innerHTML = titleHTML(data.total);
    grid.innerHTML = data.posts.map(cardHTML).join("");
    grid.hidden = data.total === 0;
    document.getElementById("empty").hidden = data.total > 0;
    // 검색은 페이지마다 새로 불러오므로 onGo 없이 링크 그대로 이동한다
    renderPager(document.getElementById("pager"), data, { hrefFor: (n) => searchURL({ p: n }) });
  } catch (err) {
    document.getElementById("result-title").textContent = err.message;
  }
}

// 06-1 "AI 도우미에게 물어보기": 키워드가 정확히 일치하지 않아도 뜻으로 찾아 줄 수 있어서, 검색어를 질문으로 넘긴다.
document.getElementById("ask-ai").addEventListener("click", () => {
  const label = q || selected.join(", ");
  chat.open({ ask: label ? `'${label}' 관련 프로젝트 있어?` : "" });
});

renderFilters();
loadResults();
