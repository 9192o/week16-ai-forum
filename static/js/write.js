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

// ---------------------------------------------------------------- 칸 상태 (input error)
function setError(name, message) {
  const field = form.querySelector(`[data-field="${name}"]`);
  const msg = field.querySelector(".field__error");
  field.classList.toggle("is-error", Boolean(message));
  msg.hidden = !message;
  msg.textContent = message || "";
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
  draftBtn.disabled = !hasLink;
  document.getElementById("draft-hint").hidden = hasLink;

  const allFilled = Object.values(inputs).every((el) => el.value.trim()) && tags.length > 0;
  reviewBtn.disabled = !allFilled;
  document.getElementById("review-hint").hidden = allFilled;
}

// 사용자가 칸을 고치면 그 칸의 오류 표시와 "AI 초안" 배지를 지운다 (9단계 배지 규칙도 여기서 처리).
function onEdit(name) {
  setError(name, "");
  const badge = form.querySelector(`[data-field="${name}"] .badge-ai`); // 외부 링크 칸은 배지가 없다
  if (badge) badge.hidden = true;
  updateButtons();
}
Object.entries(inputs).forEach(([name, el]) => el.addEventListener("input", () => onEdit(name)));

// ---------------------------------------------------------------- 태그 입력
function renderTags() {
  tagBox.querySelectorAll(".tag-input__chip").forEach((chip) => chip.remove());
  tags.forEach((t, i) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "tag tag-input__chip";
    chip.textContent = `#${t}`;
    chip.setAttribute("aria-label", `${t} 태그 삭제`);
    chip.onclick = () => { tags.splice(i, 1); renderTags(); onEdit("tags"); tagText.focus(); };
    tagBox.insertBefore(chip, tagText);
  });
}

function addTag(raw) {
  const name = raw.trim().replace(/^#+/, "").trim();
  if (!name) return;
  // 대소문자만 다른 태그는 같은 태그로 본다(서버·DB와 같은 규칙). 표기는 처음 쓴 그대로.
  if (tags.some((t) => t.toLowerCase() === name.toLowerCase())) return;
  if (tags.length >= 10) { setError("tags", "태그는 10개까지 달 수 있어요"); return; }
  tags.push(name);
  renderTags();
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
