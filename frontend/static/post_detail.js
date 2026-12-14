import { createTime, renderTags } from "./post_elements.js";
import { showFieldErrors } from "./form_errors.js";
import { connectPostSections, expandMdnMacros } from "./post_markdown.js";

const page = document.querySelector(".detail-page");
const detail = document.querySelector("#post-detail");
const postStatus = document.querySelector("#post-status");
const reloadPost = document.querySelector("#reload-post");
const form = document.querySelector("#comment-form");
const fields = form.querySelector("fieldset");
const commentStatus = document.querySelector("#comment-status");
const comments = document.querySelector("#comments");
const noComments = document.querySelector("#no-comments");
const postControls = document.querySelector("#post-controls");
const deletePost = document.querySelector("#delete-post");
const postActionStatus = document.querySelector("#post-action-status");
const commentsClosed = document.querySelector("#comments-closed");
const commentEditTemplate = document.querySelector("#comment-edit-template");
const markdown = window.markdownit({ html: false, breaks: true });
expandMdnMacros(markdown);

for (const [rule, attribute] of [["link_open", "href"], ["image", "src"]]) {
    const render = markdown.renderer.rules[rule];
    markdown.renderer.rules[rule] = (tokens, index, options, env, renderer) => {
        const token = tokens[index];
        const value = token.attrGet(attribute);
        if (env.source && value && !value.startsWith("#") && !URL.canParse(value)) {
            const base = new URL(env.source);
            if (rule === "image" && base.hostname === "github.com") {
                base.hostname = "raw.githubusercontent.com";
                base.pathname = base.pathname.replace(/^\/([^/]+\/[^/]+)\/blob\//, "/$1/");
            }
            if (URL.canParse(value, base)) {
                const resolved = new URL(value, base);
                if (["http:", "https:"].includes(resolved.protocol)) {
                    token.attrSet(attribute, resolved.href);
                }
            }
        }
        return render
            ? render(tokens, index, options, env, renderer)
            : renderer.renderToken(tokens, index, options);
    };
}

function renderPostBody(text) {
    const body = document.querySelector("#post-body");
    const source = /(^|\n)원문: (https?:\/\/[^\s]+)(?=\s*$)/.exec(text);
    const url = source && URL.canParse(source[2]) ? new URL(source[2]) : null;
    const hasSource = url && !url.username && !url.password;
    body.innerHTML = markdown.render(hasSource ? text.slice(0, source.index) : text, {
        source: hasSource ? url : null,
    });
    connectPostSections(body, hasSource ? url : null);
    if (!hasSource) {
        return;
    }

    const footer = document.createElement("p");
    const link = document.createElement("a");
    link.href = url.href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = source[2];
    footer.append("원문: ", link);
    body.append(footer);
}

function createMeta(record) {
    const author = document.createElement("span");
    author.textContent = record.author;
    const meta = [author, createTime(record.created_at)];
    if (record.updated_at) {
        const edited = document.createElement("span");
        edited.textContent = "수정됨";
        meta.push(edited);
    }
    return meta;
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
    if (comment.can_edit) {
        addCommentControls(item, body, comment);
    }
    return item;
}

function addCommentControls(item, body, comment) {
    const endpoint = `${page.dataset.commentApi}/${comment.id}`;
    const actions = document.createElement("div");
    actions.className = "form-actions record-actions";
    const edit = document.createElement("button");
    edit.type = "button";
    edit.textContent = "댓글 수정";
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "댓글 삭제";
    const status = document.createElement("p");
    status.setAttribute("role", "status");
    actions.append(edit, remove, status);
    item.append(actions);

    edit.addEventListener("click", () => {
        const editor = commentEditTemplate.content.firstElementChild.cloneNode(true);
        const input = editor.elements.namedItem("body");
        const editorFields = editor.querySelector("fieldset");
        const error = editor.querySelector(".field-error");
        input.value = comment.body;
        body.hidden = true;
        actions.hidden = true;
        item.append(editor);
        input.focus();

        editor.querySelector("[data-cancel]").addEventListener("click", () => {
            editor.remove();
            body.hidden = false;
            actions.hidden = false;
            edit.focus();
        });
        editor.addEventListener("submit", async event => {
            event.preventDefault();
            if (editorFields.disabled) return;
            const value = input.value;
            editorFields.disabled = true;
            try {
                const response = await fetch(endpoint, {
                    method: "PUT",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ body: value }),
                });
                if (response.ok) {
                    const updated = renderComment({ ...comment, body: value, updated_at: true });
                    item.replaceWith(updated);
                    updated.querySelector("button").focus();
                } else {
                    const result = await response.json();
                    error.textContent = result.field_errors?.body ?? result.message;
                }
            } catch {
                error.textContent = "댓글을 수정하지 못했어요.";
            } finally {
                editorFields.disabled = false;
            }
        });
    });

    remove.addEventListener("click", async () => {
        if (!window.confirm("이 댓글을 삭제할까요?")) return;
        remove.disabled = true;
        edit.disabled = true;
        try {
            const response = await fetch(endpoint, { method: "DELETE" });
            if (response.ok) {
                item.remove();
                noComments.hidden = comments.childElementCount > 0;
            } else {
                status.textContent = (await response.json()).message;
            }
        } catch {
            status.textContent = "댓글을 삭제하지 못했어요.";
        } finally {
            remove.disabled = false;
            edit.disabled = false;
        }
    });
}

deletePost.addEventListener("click", async () => {
    if (!window.confirm("이 글을 삭제할까요? 기존 댓글은 남습니다.")) return;
    deletePost.disabled = true;
    postActionStatus.textContent = "";
    try {
        const response = await fetch(page.dataset.postApi, { method: "DELETE" });
        if (response.ok) {
            await loadPost();
        } else {
            postActionStatus.textContent = (await response.json()).message;
        }
    } catch {
        postActionStatus.textContent = "게시글을 삭제하지 못했어요.";
    } finally {
        deletePost.disabled = false;
    }
});

async function loadPost() {
    reloadPost.hidden = true;
    try {
        const response = await fetch(page.dataset.postApi, { cache: "no-store" });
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
        document.querySelector("#post-meta").replaceChildren(...(post.deleted ? [] : createMeta(post)));
        renderTags(document.querySelector("#post-tags"), post.tags);
        renderPostBody(post.body);
        comments.replaceChildren(...post.comments.map(renderComment));
        noComments.hidden = post.comments.length > 0;
        postControls.hidden = !post.can_edit;
        form.hidden = Boolean(post.deleted);
        commentsClosed.hidden = !post.deleted;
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
window.addEventListener("pageshow", event => {
    if (event.persisted) loadPost();
});
loadPost();
