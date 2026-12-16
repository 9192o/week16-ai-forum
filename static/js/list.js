/* 01 게시글 목록: 인기 배너 + 카드 그리드 + 페이지 번호 */

// ---------------------------------------------------------------- 카드 목록
const grid = document.getElementById("grid");
const gridMsg = document.getElementById("grid-msg");
const pager = document.getElementById("pager");

async function loadPage(page, { paging = false } = {}) {
  try {
    const data = await api(`/api/posts?page=${page}`);
    grid.innerHTML = data.posts.map(cardHTML).join("");
    if (paging) playOnce(grid, "is-paging"); // 번호를 눌렀을 때만. 처음 열거나 뒤로 왔을 때는 움직이지 않는다
    gridMsg.hidden = data.posts.length > 0;
    gridMsg.textContent = "아직 올라온 포트폴리오가 없어요. 첫 글을 써 보세요!";
    const hrefFor = (n) => (n === 1 ? "/" : `/?page=${n}`);
    renderPager(pager, data, {
      hrefFor,
      onGo: (n) => {
        // 페이지 번호를 주소(?page=2)에 남겨서 상세에 갔다가 "뒤로"를 눌러도 같은 페이지로 돌아오게 한다.
        history.pushState(null, "", hrefFor(n));
        loadPage(n, { paging: true });
        // "동작 줄이기"를 켠 사용자에게는 부드러운 스크롤 대신 바로 이동
        document.querySelector(".portfolio").scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth" });
      },
    });
  } catch (err) {
    grid.innerHTML = "";
    gridMsg.hidden = false;
    gridMsg.textContent = err.message;
  }
}
const currentPage = () => Number(new URLSearchParams(location.search).get("page")) || 1;
window.addEventListener("popstate", () => loadPage(currentPage()));
loadPage(currentPage());

// ---------------------------------------------------------------- 인기 배너 (전환 D안: 진행 바 점 + 페이드)
//
// 핵심 아이디어: "타이머"를 따로 두지 않고, 활성 점의 진행 바 애니메이션(CSS)이 끝나는 순간을 신호로 넘긴다.
// - setInterval을 따로 쓰면 화면의 진행 바와 실제 넘어가는 시점이 어긋날 수 있다.
// - 진행 바 하나가 곧 타이머라서, 멈추면(animation-play-state: paused) 바도 넘김도 같이 멈추고
//   다시 시작하면 멈춘 자리부터 이어서 찬다.
const INTERVAL_MS = 5000; // 5초마다 넘김 (결정사항 1장)

const banner = {
  el: document.getElementById("banner"),
  slides: document.getElementById("banner-slides"),
  dots: document.getElementById("banner-dots"),
  count: document.getElementById("banner-count"),
  posts: [],
  index: 0,
  pauseReasons: new Set(), // 멈춘 이유가 하나라도 있으면 멈춤: hover / focus / offscreen / hidden-tab
};
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

// 배너 메타 줄은 목록 카드와 똑같이 "날짜 | 글쓴이"만 보여 준다.
// (하트·좋아요 수는 뺐다: 배너는 이미 "좋아요 많은 순"으로 골라 둔 곳이라 숫자를 또 보여 줄 필요가 적고,
//  카드와 모양을 맞추면 사용자가 "같은 종류의 정보"로 읽기 쉽다. 좋아요는 상세 화면에서 누르고 본다.)
function slideHTML(post) {
  return `
    <a class="banner__slide" href="/posts/${post.id}" aria-roledescription="slide">
      <div class="banner__info">
        <p class="banner__title">${esc(post.title)}</p>
        <p class="banner__summary">${esc(post.ai_summary || post.excerpt || "")}</p>
        <div class="banner__meta">
          ${metaRow([fmtDate(post.created_at), esc(post.author)], { divider: "divider-lg.svg", w: 20, h: 1 })}
        </div>
      </div>
      <div class="banner__thumb">${thumbImg(post.thumbnail_url)}</div>
    </a>`;
}

/** 자동 넘김을 할지: 글이 2개 이상이고, 사용자가 OS에서 "동작 줄이기"를 켜지 않았을 때만.
 *  동작 줄이기를 켠 사람에게 저절로 바뀌는 화면은 불편할 수 있어서, 그때는 화살표·점으로만 넘긴다. */
const isAutoplay = () => banner.posts.length > 1 && !reduceMotion.matches;

/**
 * dir: 넘기는 방향. 1 = 다음(새 슬라이드가 오른쪽에서 들어옴), -1 = 이전(왼쪽에서 들어옴), 0 = 처음 띄울 때(움직임 없이 페이드만).
 * 왜 방향을 따로 받나? 4번째에서 "다음"을 누르면 1번째로 돌아가는데, 번호만 보면 4→1이라 "뒤로" 같지만
 * 사용자가 누른 건 → 버튼이다. 움직임은 번호가 아니라 사용자가 누른 방향을 따라야 헷갈리지 않는다.
 */
function showSlide(i, { byUser = false, dir = 1 } = {}) {
  const n = banner.posts.length;
  const prev = banner.index;
  banner.index = (i + n) % n; // 마지막 다음은 처음으로, 처음 이전은 마지막으로
  banner.el.style.setProperty("--dir", dir);

  [...banner.slides.children].forEach((slide, k) => {
    const active = k === banner.index;
    // 새로 들어올 슬라이드만: 출발점(넘기는 방향 쪽 40px)으로 순간이동시킨 뒤 제자리로 미끄러지게 한다.
    // 왜 offsetWidth를 읽나? 클래스를 붙이자마자 떼면 브라우저가 둘을 한 번에 처리해서 "출발점"을 건너뛴다.
    // 크기를 한 번 읽으면 브라우저가 그 순간의 위치를 확정하므로, 거기서부터 transition이 시작된다.
    if (active && dir !== 0 && k !== prev) {
      slide.classList.add("is-entering");
      void slide.offsetWidth;
      slide.classList.remove("is-entering");
    }
    slide.classList.toggle("is-active", active);
    // 안 보이는 슬라이드는 inert: Tab 키 포커스와 스크린 리더에서 빠진다 (겹쳐 있어도 엉뚱한 링크로 안 감)
    slide.inert = !active;
  });
  // aria-current가 다른 점으로 옮겨 가면, CSS 규칙상 새 점의 진행 바 애니메이션이 0부터 새로 시작한다.
  [...banner.dots.children].forEach((dot, k) => dot.setAttribute("aria-current", String(k === banner.index)));

  banner.count.textContent = `${banner.index + 1} / ${n}`;
  // 스크린 리더: 자동으로 넘어갈 땐 5초마다 읽어 주면 시끄럽다. 사용자가 직접 넘겼을 때만 읽어 준다.
  banner.count.setAttribute("aria-live", byUser ? "polite" : "off");
}

function setPaused(reason, on) {
  on ? banner.pauseReasons.add(reason) : banner.pauseReasons.delete(reason);
  banner.el.classList.toggle("is-paused", banner.pauseReasons.size > 0);
}

function updateMode() {
  banner.el.classList.toggle("is-manual", !isAutoplay());
}

// 진행 바가 끝까지 차면 다음 슬라이드로. (animationend는 버블링되므로 점 묶음에서 한 번에 받는다)
banner.dots.addEventListener("animationend", (e) => {
  if (e.animationName === "banner-progress" && isAutoplay()) showSlide(banner.index + 1);
});

// 휴리스틱 평가 #9: 읽는 도중에 넘어가면 안 된다 → 슬라이드(글 영역)에 마우스를 올리거나 포커스가 들어오면 멈춤.
// 왜 배너 전체가 아니라 슬라이드만?
//   처음엔 배너 전체에 걸었더니, 화살표·점을 누르는 순간에도 마우스가 배너 위에 있고 버튼에 포커스가 들어가서
//   "넘겼는데 새 진행 바가 0에서 안 움직이는" 문제가 생겼다. 조작 버튼을 누른 건 "다음 걸 보겠다"는 뜻이지
//   "멈춰 달라"는 뜻이 아니므로, 버튼 위에서는 멈추지 않고 바로 다시 차게 한다.
banner.slides.addEventListener("mouseenter", () => setPaused("hover", true));
banner.slides.addEventListener("mouseleave", () => setPaused("hover", false));
banner.slides.addEventListener("focusin", () => setPaused("focus", true));
banner.slides.addEventListener("focusout", (e) => {
  if (!banner.slides.contains(e.relatedTarget)) setPaused("focus", false);
});
// 배너가 화면 밖(아래로 스크롤)이거나 다른 탭을 보고 있으면, 아무도 안 보는 사이에 넘어가지 않게 멈춘다.
new IntersectionObserver(([entry]) => setPaused("offscreen", !entry.isIntersecting)).observe(banner.el);
document.addEventListener("visibilitychange", () => setPaused("hidden-tab", document.hidden));
reduceMotion.addEventListener("change", updateMode);

// 직접 넘기기: 화살표와 점. 진행 바는 새 점에서 처음부터 다시 찬다.
document.getElementById("banner-prev").onclick = () => showSlide(banner.index - 1, { byUser: true, dir: -1 });
document.getElementById("banner-next").onclick = () => showSlide(banner.index + 1, { byUser: true, dir: 1 });
banner.dots.addEventListener("click", (e) => {
  const dot = e.target.closest("[data-k]");
  if (!dot) return;
  const k = Number(dot.dataset.k);
  // 점은 놓인 순서대로 방향을 정한다: 지금보다 오른쪽 점이면 다음(→), 왼쪽 점이면 이전(←)
  if (k !== banner.index) showSlide(k, { byUser: true, dir: k > banner.index ? 1 : -1 });
});

async function loadBanner() {
  try {
    const { posts } = await api("/api/posts/popular?limit=4");
    if (posts.length === 0) return; // 좋아요가 하나도 없으면 배너를 숨긴 채로 둔다
    banner.posts = posts;
    banner.el.style.setProperty("--banner-interval", `${INTERVAL_MS}ms`);
    banner.slides.innerHTML = posts.map(slideHTML).join("");
    banner.dots.innerHTML = posts.map((p, k) =>
      `<button class="banner__dot" type="button" data-k="${k}" aria-label="${k + 1}번째 포트폴리오: ${esc(p.title)}">` +
      `<span class="banner__progress"></span></button>`
    ).join("");
    // 글이 1개뿐이면 넘길 게 없으니 점·화살표를 숨긴다.
    document.querySelector(".banner__controls").hidden = posts.length < 2;
    updateMode();
    banner.el.hidden = false;
    showSlide(0, { dir: 0 }); // 처음 띄울 때는 옆에서 밀려 오지 않고 제자리에서 나타난다 (사용자가 넘긴 게 아니므로)
  } catch {
    // 배너는 부가 기능이라 실패해도 목록은 그대로 보여 준다.
  }
}
loadBanner();
