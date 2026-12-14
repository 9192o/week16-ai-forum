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

/** 한 번만 재생되는 강조 애니메이션: 클래스를 붙였다가 끝나면 뗀다 (다음에 또 붙일 수 있게). */
function playOnce(el, className) {
  if (reducedMotion()) return;
  el.classList.remove(className);
  void el.offsetWidth; // 같은 클래스를 다시 붙여도 처음부터 재생되도록 스타일을 한 번 계산시킨다
  el.classList.add(className);
  el.addEventListener("animationend", () => el.classList.remove(className), { once: true });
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
