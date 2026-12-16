/* 03 게시글 작성: 입력 검증, 태그 입력, 버튼 활성화 규칙, 작성 중 이탈 확인 */

const form = document.getElementById("write-form");
const inputs = {
  link_url: document.getElementById("f-link_url"),
  author: document.getElementById("f-author"),
  title: document.getElementById("f-title"),
  body: document.getElementById("f-body"),
  thumbnail_url: document.getElementById("f-thumbnail_url"),
};
const tagBox = document.getElementById("tag-box");
const tagText = document.getElementById("f-tags");
const draftBtn = document.getElementById("draft-btn");
const reviewBtn = document.getElementById("review-btn");
const saveBtn = document.getElementById("save-btn");
let tags = [];
let saving = false;
let reviewing = false; // AI 검토를 기다리는 중
let drafting = false;  // AI 초안을 기다리는 중

// ---------------------------------------------------------------- 칸 상태 (input error)
function setError(name, message) {
  setFieldState(form.querySelector(`[data-field="${name}"]`), message); // common.js: 화면 표시 + aria-invalid 연결
}

const isHttpUrl = (v) => /^https?:\/\/[^\s/$.?#].[^\s]*$/i.test(v);

/** 서버(board.validate_post)와 같은 규칙. 서버도 다시 검사하지만, 저장을 누르기 전에 바로 알려 주려고 브라우저에서도 한다. */
function validate() {
  const v = (k) => inputs[k].value.trim();
  const errors = {};
  if (!v("link_url")) errors.link_url = "외부 링크를 입력해 주세요";
  else if (!isHttpUrl(v("link_url"))) errors.link_url = "http:// 또는 https://로 시작하는 주소를 입력해 주세요";
  if (!v("author")) errors.author = "글쓴이를 입력해 주세요";
  if (!v("title")) errors.title = "제목을 입력해 주세요";
  if (!tags.length) errors.tags = "태그를 1개 이상 입력해 주세요";
  if (!v("body")) errors.body = "본문을 입력해 주세요";
  if (v("thumbnail_url") && !isHttpUrl(v("thumbnail_url"))) errors.thumbnail_url = "http:// 또는 https://로 시작하는 이미지 주소를 입력해 주세요";
  return errors;
}

// ---------------------------------------------------------------- 버튼 활성화 규칙
// "AI 초안 만들기": 링크가 있어야 켜짐 / "AI 검토": 모든 칸(썸네일 포함)이 채워져야 켜짐.
// 꺼져 있을 때는 옆·아래 안내 문구가 이유를 보여 주고, 켜지면 문구를 숨긴다 (결정사항 1장).
function updateButtons() {
  const hasLink = Boolean(inputs.link_url.value.trim());
  const draftHint = document.getElementById("draft-hint");
  setDisabledWithHint(draftBtn, draftHint, !hasLink || drafting);
  if (drafting) draftHint.hidden = true;

  const allFilled = Object.values(inputs).every((el) => el.value.trim()) && tags.length > 0;
  const hint = document.getElementById("review-hint");
  setDisabledWithHint(reviewBtn, hint, !allFilled || reviewing);
  if (reviewing) hint.hidden = true; // 기다리는 동안 꺼진 건 빈칸 때문이 아니니 안내 문구는 숨긴다
}

const draftNotice = document.getElementById("draft-notice");
const badgeOf = (name) => form.querySelector(`[data-field="${name}"] .badge-ai`); // 외부 링크 칸은 배지가 없다

// 사용자가 칸을 고치면 그 칸의 오류 표시와 "AI 초안" 배지를 지운다. 고친 순간부터는 사용자의 글이다.
function onEdit(name) {
  setError(name, "");
  const badge = badgeOf(name);
  if (badge) badge.hidden = true;
  if (!form.querySelector(".badge-ai:not([hidden])")) draftNotice.hidden = true; // 배지가 다 사라지면 배지 설명도 필요 없다
  updateButtons();
}
Object.entries(inputs).forEach(([name, el]) => el.addEventListener("input", () => onEdit(name)));

// ---------------------------------------------------------------- 썸네일 미리보기
const thumbPreview = document.getElementById("thumb-preview");
const thumbBox = document.getElementById("thumb-preview-box");
const thumbText = document.getElementById("thumb-preview-text");
let thumbTimer = 0;
let thumbTurn = 0; // 주소가 바뀔 때마다 1씩 는다. 먼저 넣은 주소의 이미지가 늦게 도착해 새 이미지를 덮는 걸 막는다

/** 주소의 이미지를 목록 카드와 같은 모양으로 보여 준다. wait: 글자를 치는 동안 글자마다 요청하지 않게 기다리는 시간(ms) */
function updateThumbPreview(wait = 500) {
  clearTimeout(thumbTimer);
  const myTurn = ++thumbTurn;
  const url = inputs.thumbnail_url.value.trim();
  if (!isHttpUrl(url)) { thumbPreview.hidden = true; return; }

  thumbBox.innerHTML = `<div class="skeleton"></div>`;
  thumbText.textContent = "이미지를 불러오고 있어요…";
  thumbText.hidden = false;
  thumbPreview.hidden = false;
  thumbTimer = setTimeout(() => {
    const img = new Image();
    img.className = "thumb-img";
    img.alt = "썸네일 미리보기";
    img.onload = () => {
      if (myTurn !== thumbTurn) return;
      thumbBox.replaceChildren(img);
      thumbText.hidden = true; // 이미지가 보이면 설명이 필요 없다
    };
    img.onerror = () => {
      if (myTurn !== thumbTurn) return;
      thumbPreview.hidden = true;
      // 저장은 막지 않는다. 썸네일은 선택이고, 깨진 주소는 목록에서 기본 이미지로 바뀐다.
      setError("thumbnail_url", "이미지를 불러오지 못했어요. 주소를 확인해 주세요. 그대로 저장하면 기본 이미지가 보여요.");
    };
    img.src = url;
  }, wait);
}
inputs.thumbnail_url.addEventListener("input", () => updateThumbPreview());

// ---------------------------------------------------------------- 태그 입력
function renderTags(added) {
  tagBox.querySelectorAll(".tag-input__chip").forEach((chip) => chip.remove());
  tags.forEach((t, i) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "tag tag-input__chip";
    chip.textContent = `#${t}`;
    chip.setAttribute("aria-label", `${t} 태그 삭제`);
    chip.onclick = () => { tags.splice(i, 1); renderTags(); onEdit("tags"); tagText.focus(); };
    tagBox.insertBefore(chip, tagText);
    // 방금 넣은 칩만 살짝 튀어나오게 해서 "들어갔다"를 눈으로 확인시킨다 (나머지 칩은 그대로)
    if (t === added) playOnce(chip, "is-entering");
  });
}

function addTag(raw) {
  const name = raw.trim().replace(/^#+/, "").trim();
  if (!name) return;
  // 대소문자만 다른 태그는 같은 태그로 본다(서버·DB와 같은 규칙). 표기는 처음 쓴 그대로.
  if (tags.some((t) => t.toLowerCase() === name.toLowerCase())) return;
  if (tags.length >= 10) { setError("tags", "태그는 10개까지 달 수 있어요"); return; }
  tags.push(name);
  renderTags(name);
  onEdit("tags");
}

tagText.addEventListener("keydown", (e) => {
  // 한글은 조합 중에 Enter를 누르면 keydown이 한 번 더 온다(isComposing=true).
  // 이걸 걸러내지 않으면 "리액트"가 "리액트"·"트" 두 개로 들어간다.
  if (e.isComposing) return;
  if (e.key === "Enter" || e.key === ",") {
    e.preventDefault(); // Enter가 폼 제출로 이어지지 않게
    addTag(tagText.value);
    tagText.value = "";
  } else if (e.key === "Backspace" && !tagText.value && tags.length) {
    tags.pop();
    renderTags();
    onEdit("tags");
  }
});
// 칸을 벗어날 때 쓰다 만 태그도 넣어 준다(Enter를 깜빡해도 사라지지 않게).
tagText.addEventListener("blur", () => { addTag(tagText.value); tagText.value = ""; });
tagBox.addEventListener("click", (e) => { if (e.target === tagBox) tagText.focus(); });

// ---------------------------------------------------------------- 작성 중 이탈 확인 (평가 #11)
const isDirty = () => !saving && (Object.values(inputs).some((el) => el.value.trim()) || tags.length > 0 || tagText.value.trim());
window.addEventListener("beforeunload", (e) => {
  if (isDirty()) { e.preventDefault(); e.returnValue = ""; } // 브라우저 기본 "나가시겠어요?" 창
});
document.getElementById("cancel-btn").addEventListener("click", (e) => {
  if (isDirty() && !confirm("작성 중인 내용이 사라져요. 나갈까요?")) e.preventDefault();
  else saving = true; // 이미 확인했으니 beforeunload 창이 또 뜨지 않게
});

// 챗봇이 "비슷한 프로젝트가 이미 있을까?"에 답하려면 지금 쓰고 있는 글이 필요하다. 질문하는 순간의 값을 꺼내 간다.
const currentDraft = () => ({ ...Object.fromEntries(Object.entries(inputs).map(([k, el]) => [k, el.value.trim()])), tags: [...tags] });
chat.setDraftSource(currentDraft);

// ---------------------------------------------------------------- AI 초안 만들기 (링크 → 제목·태그·본문)
/** 초안을 칸에 채운다. 사용자가 직접 쓴 칸은 건드리지 않는다: 빈칸이거나, 전에 AI가 채우고 아직 고치지 않은 칸(배지가 있는 칸)만. */
function applyDraft(draft) {
  addTag(tagText.value); tagText.value = "";
  const mine = (name, written) => written && badgeOf(name).hidden;
  const filled = [];
  const done = (name) => { setError(name, ""); badgeOf(name).hidden = false; filled.push(name); };
  for (const name of ["author", "title", "body", "thumbnail_url"]) {
    if (!draft[name] || mine(name, Boolean(inputs[name].value.trim()))) continue;
    inputs[name].value = draft[name]; // 코드로 넣으면 input 이벤트가 생기지 않아 배지가 바로 지워지지 않는다
    done(name);
  }
  if (draft.tags.length && !mine("tags", tags.length > 0)) {
    tags = [...draft.tags];
    renderTags();
    done("tags");
  }
  if (!badgeOf("thumbnail_url").hidden) updateThumbPreview(0);
  // 채운 칸만 화면에 놓인 순서대로 잠깐 초록으로 강조한다
  [...form.querySelectorAll("[data-field]")].filter((f) => filled.includes(f.dataset.field)).forEach((field, i) => {
    field.style.setProperty("--i", i);
    playOnce(field, "is-filled", { until: "field-glow", colorOnly: true });
  });
  draftNotice.textContent = filled.length
    ? "‘AI 초안’ 표시가 있는 칸은 AI가 채웠어요. 내용을 확인하고 고쳐 주세요. 고친 칸은 표시가 사라져요."
    : "모든 칸에 직접 쓴 내용이 있어서 그대로 뒀어요. 칸을 비우고 다시 누르면 AI가 채워요.";
  draftNotice.hidden = false;
}

async function runDraft() {
  if (drafting) return; // 두 번 눌러도 한 번만 보낸다(중복 호출 = 비용)
  const link = inputs.link_url.value.trim();
  if (!isHttpUrl(link)) {
    setError("link_url", "http:// 또는 https://로 시작하는 주소를 입력해 주세요");
    inputs.link_url.focus();
    return;
  }
  setError("link_url", "");
  drafting = true;
  updateButtons();
  inputs.link_url.readOnly = true; // 기다리는 동안 링크를 바꾸면, 다른 링크의 초안이 채워진다
  draftBtn.classList.add("is-loading");
  draftBtn.innerHTML = `<img src="${IMG("spinner.svg")}" width="16" height="16" alt="">초안 만드는 중…`;
  try {
    applyDraft((await api("/api/draft", { method: "POST", body: { link_url: link } })).draft);
  } catch (err) {
    setError("link_url", err.fields.link_url || err.message);
  }
  drafting = false;
  inputs.link_url.readOnly = false;
  draftBtn.classList.remove("is-loading");
  draftBtn.textContent = "AI 초안 만들기";
  updateButtons();
}
draftBtn.addEventListener("click", runDraft);

// ---------------------------------------------------------------- AI 검토 (과제 10장 "AI로 점검")
const reviewPanel = document.getElementById("review-panel");
const reviewHeader = (title) => `<p class="review-panel__title">${title}</p>`;
const reviewPart = (label, html) => `<section class="review-part"><h2 class="review-part__label">${label}</h2>${html}</section>`;
const reviewTools = (tools) => (tools?.length ? reviewPart("사용한 tool", toolStepsHTML(tools)) : "");

function showReviewLoading() {
  reviewPanel.innerHTML = reviewHeader("AI 검토")
    + `<p class="review-panel__loading">비슷한 프로젝트를 찾고 있어요…</p>`
    + [[160, 22], [0, 64], [0, 64], [120, 22], [0, 40]] // [너비, 높이]. 결과가 들어올 자리 모양을 미리 보여 준다 (0 = 꽉 채움)
      .map(([w, h]) => `<div class="skeleton" style="height:${h}px${w ? `;width:${w}px` : ""}"></div>`).join("");
}

function showReviewResult({ review, references, used_tools, note }) {
  const tags = review.suggested_tags.length
    ? `<div class="tag-list">${tagChips(review.suggested_tags)}</div>`
    : `<p class="review-part__text">지금 단 태그로 충분해요</p>`;
  reviewPanel.innerHTML = reviewHeader("AI 검토 결과")
    + reviewPart("유사도 판단", `<p class="review-part__verdict">${esc(review.verdict)}</p>`)
    + (references.length ? reviewPart("관련 게시글", refPostsHTML(references, { newTab: true, fill: true })) : "")
    + reviewPart("제안", `<p class="review-part__text">${esc(withoutNote(review.suggestion, note))}</p>`)
    + reviewPart("개선된 제목", `<p class="review-part__box">${esc(review.improved_title)}</p>`)
    + reviewPart("추천 태그", tags)
    + reviewTools(used_tools);
}

function showReviewError(err) {
  reviewPanel.innerHTML = reviewHeader("AI 검토")
    + `<div class="review-fail fail">${failHTML({ message: err.message, used_tools: err.usedTools },
      { fallback: "검토하지 못했어요", help: "쓴 글은 그대로 있어요. 바로 저장해도 돼요.", alwaysHelp: true, retry: true })}</div>`;
}

async function runReview() {
  if (reviewing) return; // 두 번 눌러도 한 번만 보낸다(중복 호출 = 비용)
  addTag(tagText.value); tagText.value = "";
  chat.close({ refocus: false }); // 챗봇이 열려 있으면 검토 패널을 가린다
  reviewing = true;
  updateButtons();
  reviewBtn.classList.add("is-loading");
  reviewBtn.innerHTML = `<img src="${IMG("spinner.svg")}" width="16" height="16" alt="">검토 중…`;
  reviewPanel.setAttribute("aria-busy", "true");
  showReviewLoading();
  try {
    showReviewResult(await api("/api/agent/run", {
      method: "POST",
      body: { request: "이 글을 올려도 될까요?", page: { type: "write" }, mode: "review", draft: currentDraft() },
    }));
  } catch (err) {
    showReviewError(err);
  }
  playOnce(reviewPanel, "is-revealed");
  reviewPanel.setAttribute("aria-busy", "false");
  reviewing = false;
  reviewBtn.classList.remove("is-loading");
  reviewBtn.textContent = "AI 검토";
  updateButtons();
}
reviewBtn.addEventListener("click", runReview);
reviewPanel.addEventListener("click", (e) => { if (e.target.closest("[data-retry]")) runReview(); });

// 다른 화면에 갔다가 뒤로 오면 브라우저가 칸의 값을 되살려 준다. 그때는 input 이벤트가 없으므로 한 번 확인한다.
window.addEventListener("pageshow", () => { updateButtons(); updateThumbPreview(0); });

// ---------------------------------------------------------------- 저장
form.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (saving) return;
  addTag(tagText.value); tagText.value = "";

  const errors = validate();
  Object.keys(inputs).concat("tags").forEach((k) => setError(k, errors[k]));
  if (Object.keys(errors).length) {
    // 첫 번째로 틀린 칸으로 이동해서 바로 고칠 수 있게
    const first = form.querySelector(".field.is-error .field__box, .field.is-error input");
    first?.focus();
    return;
  }

  saving = true;
  saveBtn.disabled = true;
  saveBtn.textContent = "저장 중…";
  try {
    const payload = Object.fromEntries(Object.entries(inputs).map(([k, el]) => [k, el.value]));
    const { id } = await api("/api/posts", { method: "POST", body: { ...payload, tags } });
    location.href = `/posts/${id}`;
  } catch (err) {
    saving = false;
    saveBtn.disabled = false;
    saveBtn.textContent = "저장";
    Object.entries(err.fields || {}).forEach(([k, v]) => setError(k, v));
    if (!Object.keys(err.fields || {}).length) alert(err.message);
  }
});

updateButtons();
