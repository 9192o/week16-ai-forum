/* 모든 화면이 같이 쓰는 도구: API 호출, 글자 이스케이프, 카드·페이지 번호 그리기, 좋아요 기록 */

const IMG = (name) => `${window.STATIC}img/${name}`;
const FALLBACK_THUMB = IMG("thumb-fallback.svg");

/** API 호출. 서버의 오류 모양 {ok:false, error:{code, message, fields}}을 예외로 바꿔 화면 코드가 try/catch 하나로 처리하게 한다. */
class ApiError extends Error {
  constructor(error, status) {
    super(error?.message || "요청을 처리하지 못했어요");
    this.code = error?.code || "unknown";
    this.fields = error?.fields || {};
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

/** 날짜 | 글쓴이 (카드 12px / 배너 24px 공용) */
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

/** 페이지 번호 (Figma pageList). 현재 페이지를 가운데에 두고 최대 5개를 보여 준다. */
function renderPager(container, { page, total_pages }, onGo) {
  if (total_pages <= 1) { container.innerHTML = ""; return; }
  const start = Math.max(1, Math.min(page - 2, total_pages - 4));
  const end = Math.min(total_pages, start + 4);
  let html = `<button class="pager__btn" data-go="${page - 1}" ${page === 1 ? "disabled" : ""} aria-label="이전 페이지">
      <img src="${IMG("page-prev.svg")}" width="8" height="14" alt=""></button>`;
  for (let n = start; n <= end; n++) {
    html += `<button class="pager__btn" data-go="${n}" ${n === page ? 'aria-current="page"' : ""}>${n}</button>`;
  }
  html += `<button class="pager__btn" data-go="${page + 1}" ${page === total_pages ? "disabled" : ""} aria-label="다음 페이지">
      <img class="pager__next-icon" src="${IMG("page-next.svg")}" width="8" height="14" alt=""></button>`;
  container.innerHTML = html;
  container.onclick = (e) => {
    const btn = e.target.closest("[data-go]");
    if (btn && !btn.disabled) onGo(Number(btn.dataset.go));
  };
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
