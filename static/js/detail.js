/* 02 게시글 상세: 본문, AI 요약 펼치기, 좋아요, 댓글 */

const postId = Number(document.body.dataset.postId);
const $ = (id) => document.getElementById(id);

function commentHTML(c) {
  return `
    <div class="comment">
      <div class="comment__head">
        <p class="comment__author">${esc(c.author)}</p>
        <p class="comment__date">${fmtDate(c.created_at)}</p>
      </div>
      <p class="comment__body">${esc(c.body)}</p>
    </div>`;
}

// 댓글 수는 서버 숫자를 따로 받지 않고, 화면에 그려진 댓글 개수를 센다.
// 왜? 댓글을 등록하면 목록에 바로 하나 붙이는데, 그때 숫자도 같은 곳에서 세면 목록과 숫자가 절대 어긋나지 않는다.
function updateCommentCount() {
  $("comment-count").textContent = $("comments").children.length;
}

async function load() {
  const { post } = await api(`/api/posts/${postId}`);
  document.title = `${post.title} · 정글 포트폴리오`;
  $("thumb").innerHTML = thumbImg(post.thumbnail_url);
  $("link").href = post.link_url;
  $("title").textContent = post.title;
  $("tags").innerHTML = tagChips(post.tags);
  $("author").textContent = post.author;
  $("date").textContent = fmtDate(post.created_at);
  $("body").textContent = post.body; // textContent라서 본문에 HTML을 써도 글자로만 보인다
  summaryText = post.ai_summary || "";
  $("comments").innerHTML = post.comments.map(commentHTML).join("");
  updateCommentCount();
  renderLike(post.likes, likedStore.has(postId));
  $("detail").setAttribute("aria-busy", "false");
}

// ---------------------------------------------------------------- AI 요약
// 저장할 때 만들어 둔 요약을 펼치기만 한다(결정사항 1장). 요약이 없을 때 새로 만드는 건 8단계.
// 열 때: 버튼 바로 아래에서 살짝 내려오며 나타난다(CSS .ai-box 애니메이션) → "버튼이 이걸 열었다"는 연결.
// 닫을 때: 짧게 흐려진 뒤 숨긴다. 여는 것만 움직이고 닫는 건 툭 사라지면 어색해서 짝을 맞췄다.
let summaryText = "";
$("summary-btn").addEventListener("click", () => {
  const box = $("summary-box");
  const opening = box.hidden;
  if (opening) {
    // 요약이 아직 없으면(지금 seed 글 전부) 눌러도 아무 반응이 없던 문제 → 없다는 사실을 박스 안에 알려 준다.
    // 8단계: 여기서 /api/posts/<id>/summary를 호출해 만들고, 그동안 로딩 상태(02-1)를 보여 준다.
    $("summary-text").textContent = summaryText || "아직 이 글의 AI 요약이 없어요.";
    $("summary-text").classList.toggle("is-empty", !summaryText);
    $("summary-tools").hidden = !summaryText; // 요약을 만들지 않았으니 "사용한 tool" 표시도 숨긴다
    box.classList.remove("is-closing");
    box.hidden = false;
  } else if (reducedMotion()) {
    box.hidden = true;
  } else {
    box.classList.add("is-closing");
    box.addEventListener("animationend", () => { box.hidden = true; box.classList.remove("is-closing"); }, { once: true });
  }
  $("summary-btn").setAttribute("aria-expanded", String(opening));
});

// ---------------------------------------------------------------- 좋아요
let likePending = false;

function renderLike(count, liked) {
  $("like-count").textContent = count;
  $("like").classList.toggle("is-liked", liked);
  $("like").setAttribute("aria-pressed", String(liked));
  $("like-icon").src = IMG(liked ? "icon-heart-liked.svg" : "icon-heart.svg");
}

$("like").addEventListener("click", async () => {
  if (likePending) return; // 요청 중 연타 방지: 한 번 누를 때 한 번만 반영
  likePending = true;
  const liked = likedStore.has(postId);
  try {
    // 이미 눌렀으면 취소(DELETE), 아니면 좋아요(POST)
    const { likes } = await api(`/api/posts/${postId}/like`, { method: liked ? "DELETE" : "POST" });
    likedStore.set(postId, !liked);
    renderLike(likes, !liked);
    // 좋아요를 "누를 때만" 하트가 톡 커졌다 돌아온다. 결과를 누른 그 자리에서 확인시키려는 것.
    // 취소는 조용히(되돌리는 동작에 축하 효과는 어색하다).
    if (!liked) playOnce($("like-icon"), "is-popping");
  } catch (err) {
    alert(err.message);
  } finally {
    likePending = false;
  }
});

// ---------------------------------------------------------------- 댓글
const form = $("comment-form");
const authorInput = $("c-author");
const bodyInput = $("c-body");
const submitBtn = $("comment-submit");

function setFieldError(name, message) {
  setFieldState(form.querySelector(`[data-field="${name}"]`), message); // common.js: 화면 표시 + aria-invalid 연결
}

// 등록 버튼은 이름과 내용이 모두 있어야 켜진다. 꺼져 있을 땐 옆 문구가 이유를 알려 준다(평가 #4).
function updateSubmit() {
  const ready = Boolean(authorInput.value.trim() && bodyInput.value.trim());
  setDisabledWithHint(submitBtn, $("comment-hint"), !ready);
}
[authorInput, bodyInput].forEach((input) => input.addEventListener("input", () => {
  setFieldError(input.name, "");
  updateSubmit();
}));

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (submitBtn.disabled) return;
  submitBtn.disabled = true; // 요청 중 중복 등록 방지
  try {
    const { comment } = await api(`/api/posts/${postId}/comments`, {
      method: "POST",
      body: { author: authorInput.value, body: bodyInput.value },
    });
    $("comments").insertAdjacentHTML("beforeend", commentHTML(comment));
    updateCommentCount();
    // 방금 단 댓글이 나타나며 잠깐 연한 초록으로 강조됐다 사라진다 → "등록됐다"를 그 자리에서 확인
    const added = $("comments").lastElementChild;
    added.classList.add("is-new");
    added.addEventListener("animationend", (ev) => { if (ev.animationName === "comment-highlight") added.classList.remove("is-new"); });
    $("comment-status").textContent = "댓글을 등록했어요"; // 스크린 리더에게도 알린다
    bodyInput.value = ""; // 이름은 남겨 둔다(이어서 또 쓰기 편하게)
  } catch (err) {
    if (err.fields) Object.entries(err.fields).forEach(([k, v]) => setFieldError(k, v));
    if (!Object.keys(err.fields).length) alert(err.message);
  } finally {
    updateSubmit();
  }
});

load().catch((err) => {
  $("detail").innerHTML = `<p class="state-msg">${esc(err.message)}</p>`;
});
