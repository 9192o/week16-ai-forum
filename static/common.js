// 모든 화면이 같이 쓰는 도우미 함수

// API 호출: 실패하면 서버가 준 error 메시지로 예외를 던진다
async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `요청 실패 (${res.status})`);
  return data;
}

// 태그를 만들고 글자는 textContent 로만 넣는다 (사용자 입력이 HTML로 해석되지 않게)
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function formatDate(iso) {
  const d = new Date(iso);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function tagChips(tags) {
  return el("span", { class: "tags" },
    tags.map((t) => el("a", { class: "tag", href: `/?tag=${encodeURIComponent(t)}` }, `#${t}`)));
}

function sourceBadge(source) {
  if (source === "velog") return el("span", { class: "badge velog", title: "실제 블로그 글" }, "블로그");
  if (source === "ai-seed") return el("span", { class: "badge ai", title: "AI가 만든 seed 데이터" }, "AI seed");
  return null;
}

// 상단 메뉴. active 는 현재 화면 이름
function renderNav(active) {
  const links = [
    ["list", "/", "게시글 목록"],
    ["write", "/write.html", "글쓰기"],
    ["assistant", "/assistant.html", "AI 도우미"],
  ];
  const nav = el("nav", { class: "nav" },
    el("a", { class: "brand", href: "/" }, "AI 게시판 도우미"),
    links.map(([key, href, label]) => el("a", { href, class: key === active ? "active" : "" }, label)));
  document.body.prepend(nav);
}

function showError(target, message) {
  target.replaceChildren(el("p", { class: "error" }, message));
}

// 마크다운 본문을 안전한 HTML로 바꾼다. 라이브러리를 못 불러오면 글자 그대로 보여 준다
function renderMarkdown(target, text) {
  if (window.marked && window.DOMPurify) {
    target.innerHTML = DOMPurify.sanitize(marked.parse(text));
  } else {
    target.replaceChildren(el("pre", { class: "plain" }, text));
  }
}

// 처리 중 화면 막기: 반투명 흰 배경 + 화면 가운데 로딩 애니메이션
function showLoading(message = "저장 중…") {
  let overlay = document.getElementById("loading-overlay");
  if (!overlay) {
    overlay = el("div", { id: "loading-overlay", class: "loading-overlay", role: "status", "aria-live": "polite" },
      el("div", { class: "loader", "aria-hidden": "true" }, el("span"), el("span"), el("span")),
      el("p", { class: "loading-text" }));
    document.body.append(overlay);
  }
  overlay.querySelector(".loading-text").textContent = message;
  overlay.classList.add("show");
}

function hideLoading() {
  document.getElementById("loading-overlay")?.classList.remove("show");
}

// 폼을 한 번만 제출: 처리 중에는 제출 버튼을 막고 로딩 화면을 띄운다.
// keepOnSuccess: 성공 뒤 다른 페이지로 이동할 때 로딩 화면을 그대로 둔다 (깜빡임 방지)
async function submitOnce(form, message, task, { keepOnSuccess = false } = {}) {
  if (form.dataset.busy) return;
  form.dataset.busy = "1";
  const buttons = form.querySelectorAll("button[type=submit]");
  buttons.forEach((b) => (b.disabled = true));
  showLoading(message);
  let ok = false;
  try {
    await task();
    ok = true;
  } finally {
    if (!(ok && keepOnSuccess)) {
      delete form.dataset.busy;
      buttons.forEach((b) => (b.disabled = false));
      hideLoading();
    }
  }
}
