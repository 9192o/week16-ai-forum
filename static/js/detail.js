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
  $("summary-text").textContent = post.ai_summary || "";
  $("comments").innerHTML = post.comments.map(commentHTML).join("");
  renderLike(post.likes, likedStore.has(postId));
  $("detail").setAttribute("aria-busy", "false");
}

// ---------------------------------------------------------------- AI 요약
// 저장할 때 만들어 둔 요약을 펼치기만 한다(결정사항 1장). 요약이 없을 때 새로 만드는 건 8단계.
$("summary-btn").addEventListener("click", () => {
  const box = $("summary-box");
  if (!$("summary-text").textContent) return; // 8단계: 여기서 /api/posts/<id>/summary 호출
  box.hidden = !box.hidden;
  $("summary-btn").setAttribute("aria-expanded", String(!box.hidden));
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
  const field = form.querySelector(`[data-field="${name}"]`);
  const msg = field.querySelector(".field__error");
  field.classList.toggle("is-error", Boolean(message));
  msg.hidden = !message;
  msg.textContent = message || "";
}

// 등록 버튼은 이름과 내용이 모두 있어야 켜진다. 꺼져 있을 땐 옆 문구가 이유를 알려 준다(평가 #4).
function updateSubmit() {
  const ready = authorInput.value.trim() && bodyInput.value.trim();
  submitBtn.disabled = !ready;
  $("comment-hint").hidden = Boolean(ready);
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
