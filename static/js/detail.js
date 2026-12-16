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
  chat.setPostTitle(post.title);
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
  showSummary();
}

// ---------------------------------------------------------------- AI 요약
// 글을 열면 요약이 저절로 보인다. 저장할 때 만들어 둔 요약을 쓰고, 없을 때만 새로 만든다.
// 버튼은 "다시 만들기" 하나만 한다: 실패했을 때의 다시 시도와, 요약이 마음에 안 들 때의 재요약이 사용자에게는 같은 일이다.
let summaryText = "";
const summaryBox = $("summary-box");
const summaryBtn = $("summary-btn");
const SUMMARY_TOOL = { name: "summarize_post", status: "ok" };

/** 요약 박스를 그린다 (로딩·결과). note: 글 아래에 붙이는 안내 */
function renderSummary(text, { tools = [SUMMARY_TOOL], loading = false, note = "" } = {}) {
  summaryBox.classList.remove("fail");
  summaryBox.innerHTML = `<p class="ai-box__title">AI 요약</p>
    <p class="ai-box__text${loading ? " is-sub" : ""}">${esc(text)}</p>`
    + (loading ? `<div class="skeleton" style="height:16px"></div><div class="skeleton" style="height:16px;width:640px"></div>` : "")
    + (note ? `<p class="ai-box__note">${esc(note)}</p>` : "")
    + toolStepsHTML(tools);
}

function renderSummaryFail(err) {
  summaryBox.classList.add("fail");
  // 다시 시도 버튼은 넣지 않는다. 바로 위의 "AI 다시 요약"이 같은 일을 한다.
  summaryBox.innerHTML = failHTML(err, { fallback: "요약을 만들지 못했어요", help: "글은 그대로예요. 위의 ‘AI 다시 요약’ 버튼을 누르면 다시 만들어요." });
}

/** 요약을 만든다. again: 이미 있어도 새로 만든다(버튼을 눌렀을 때) */
async function createSummary({ again = false } = {}) {
  summaryBtn.disabled = true; // 두 번 눌러도 한 번만 만든다(중복 호출 = 비용)
  summaryBtn.classList.add("is-loading");
  summaryBtn.innerHTML = `<img src="${IMG("spinner.svg")}" width="16" height="16" alt="">요약 중…`;
  renderSummary("게시글을 요약하고 있어요…", { loading: true, tools: [{ ...SUMMARY_TOOL, status: "running" }] });
  // 로딩은 0.2초 뒤에 편다. 글을 열자마자 금방 끝나면 박스가 번쩍였다 바뀌는 걸 보지 않아도 된다.
  const timer = setTimeout(() => { summaryBox.hidden = false; }, 200);
  try {
    const data = await api(`/api/posts/${postId}/summary`, { method: "POST", body: { again } });
    summaryText = data.summary;
    renderSummary(summaryText);
  } catch (err) {
    const tools = err.usedTools.length ? err.usedTools : [{ ...SUMMARY_TOOL, status: "failed", reason: err.message }];
    // 다시 요약하다 실패했다면 예전 요약은 멀쩡하다. 지우지 않고 그대로 보여 주면서 이유만 덧붙인다.
    if (summaryText) renderSummary(summaryText, { tools, note: "다시 요약하지 못해서 예전 요약을 보여 드려요." });
    else renderSummaryFail({ message: err.message, used_tools: tools });
  }
  clearTimeout(timer);
  playOnce(summaryBox, "is-revealed");
  summaryBox.hidden = false; // 성공이든 실패든 펼쳐 둔다. 조용히 숨기면 "왜 요약이 안 보이지?"를 알 수 없다
  summaryBtn.disabled = false;
  summaryBtn.classList.remove("is-loading");
  summaryBtn.textContent = "AI 다시 요약";
}

/** 글을 다 불러온 뒤 load()가 한 번 부른다. */
function showSummary() {
  if (!summaryText) { createSummary(); return; }
  renderSummary(summaryText);
  summaryBox.hidden = false;
  summaryBtn.textContent = "AI 다시 요약";
}

// 보이는 요약이 있을 때만 again을 보낸다. 실패한 뒤의 재시도라면, 그사이 뒤에서 만들어진 요약을 그대로 받는 게 빠르고 싸다.
summaryBtn.addEventListener("click", () => createSummary({ again: Boolean(summaryText) }));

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
  $("detail").setAttribute("aria-busy", "false"); // 불러오는 동안 숨긴 내용(CSS)을 다시 보이게 한다
  $("detail").innerHTML = `<p class="state-msg">${esc(err.message)}</p>`;
});
