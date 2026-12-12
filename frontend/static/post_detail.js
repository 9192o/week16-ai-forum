import { createTime, renderTags } from "./post_elements.js";
import { showFieldErrors } from "./form_errors.js";

const page = document.querySelector(".detail-page");
const detail = document.querySelector("#post-detail");
const postStatus = document.querySelector("#post-status");
const reloadPost = document.querySelector("#reload-post");
const form = document.querySelector("#comment-form");
const fields = form.querySelector("fieldset");
const commentStatus = document.querySelector("#comment-status");
const comments = document.querySelector("#comments");
const noComments = document.querySelector("#no-comments");

function createMeta(record) {
    const author = document.createElement("span");
    author.textContent = record.author;
    return [author, createTime(record.created_at)];
}

function renderComment(comment) {
    const item = document.createElement("li");
    item.dataset.commentId = comment.id;
    const meta = document.createElement("div");
    meta.className = "post-meta";
    meta.append(...createMeta(comment));
    const body = document.createElement("p");
    body.className = "comment-body";
    body.textContent = comment.body;
    item.append(meta, body);
    return item;
}

async function loadPost() {
    reloadPost.hidden = true;
    try {
        const response = await fetch(page.dataset.postApi);
        if (response.status === 404) {
            detail.hidden = true;
            postStatus.textContent = "게시글을 찾을 수 없어요.";
            return;
        }
        if (!response.ok) {
            throw new Error("Could not load post");
        }
        const post = await response.json();
        document.querySelector("#post-title").textContent = post.title;
        document.querySelector("#post-meta").replaceChildren(...createMeta(post));
        renderTags(document.querySelector("#post-tags"), post.tags);
        document.querySelector("#post-body").textContent = post.body;
        comments.replaceChildren(...post.comments.map(renderComment));
        noComments.hidden = post.comments.length > 0;
        postStatus.textContent = "";
        detail.hidden = false;
    } catch {
        postStatus.textContent = "게시글을 불러오지 못했습니다.";
        reloadPost.hidden = false;
        if (!detail.hidden) {
            commentStatus.textContent = "댓글은 저장됐지만 목록을 불러오지 못했습니다.";
        }
    }
}

form.addEventListener("submit", async event => {
    event.preventDefault();
    if (fields.disabled) {
        return;
    }
    const payload = Object.fromEntries(new FormData(form));
    showFieldErrors(form);
    fields.disabled = true;
    commentStatus.textContent = "댓글을 저장하는 중입니다.";

    try {
        const response = await fetch(page.dataset.commentApi, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        if (!response.ok) {
            const error = await response.json();
            showFieldErrors(form, error.field_errors);
            commentStatus.textContent = error.message;
            return;
        }
        form.reset();
        commentStatus.textContent = "댓글을 등록했습니다.";
        await loadPost();
    } catch {
        commentStatus.textContent = "댓글 저장 결과를 확인하지 못했습니다.";
    } finally {
        fields.disabled = false;
    }
});

reloadPost.addEventListener("click", async () => {
    postStatus.textContent = "게시글을 불러오는 중입니다.";
    await loadPost();
    if (postStatus.textContent === "") {
        commentStatus.textContent = "";
    }
});
loadPost();
