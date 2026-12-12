import { createTime, renderTags } from "./post_elements.js";

const posts = document.querySelector("#posts");
const status = document.querySelector("#status");
const pageNumber = document.querySelector("#page-number");
const previous = document.querySelector("#previous");
const next = document.querySelector("#next");
const retry = document.querySelector("#retry");
const pageLinks = document.querySelector("#page-links");

let currentPage = 1;
let hasNext = false;
let requestedPage = 1;
let loading = false;

function renderPageLinks(totalPages) {
    const first = Math.max(1, Math.min(currentPage - 3, totalPages - 6));
    const last = Math.min(first + 6, totalPages);
    const numbers = Array.from({ length: Math.max(0, last - first + 1) }, (_, index) => first + index);
    if (pageLinks.dataset.range !== `${first}-${last}`) {
        pageLinks.replaceChildren(...numbers.map(number => {
            const button = document.createElement("button");
            button.type = "button";
            button.textContent = number;
            button.dataset.page = number;
            button.setAttribute("aria-label", `${number} 페이지`);
            return button;
        }));
        pageLinks.dataset.range = `${first}-${last}`;
    }
    for (const button of pageLinks.children) {
        if (Number(button.dataset.page) === currentPage) {
            button.setAttribute("aria-current", "page");
        } else {
            button.removeAttribute("aria-current");
        }
    }
}

function renderPost(post) {
    const row = document.createElement("tr");
    const link = document.createElement("a");
    link.href = `/posts/${post.id}`;
    link.textContent = post.title;
    row.insertCell().append(link);
    row.insertCell().textContent = post.author;
    const tags = row.insertCell();
    renderTags(tags, post.tags);
    if (post.tags.length === 0) {
        tags.textContent = "—";
    }
    row.insertCell().append(createTime(post.created_at));
    return row;
}

async function loadPage(page) {
    if (loading) return;
    loading = true;
    requestedPage = page;
    previous.disabled = true;
    next.disabled = true;
    retry.hidden = true;
    status.hidden = false;
    status.textContent = "게시글을 불러오는 중입니다.";

    try {
        const response = await fetch(`/api/posts?page=${page}`, { cache: "no-store" });
        if (!response.ok) {
            throw new Error("Could not load posts");
        }
        const data = await response.json();
        posts.replaceChildren(...data.posts.map(renderPost));
        currentPage = page;
        hasNext = data.has_next;
        renderPageLinks(data.total_pages);
        pageNumber.textContent = `${currentPage} 페이지`;
        status.hidden = data.posts.length > 0;
        status.textContent = status.hidden ? "" : "이 페이지에는 게시글이 없습니다.";
    } catch {
        status.textContent = "게시글을 불러오지 못했습니다.";
        retry.hidden = false;
    } finally {
        loading = false;
        previous.disabled = currentPage === 1;
        next.disabled = !hasNext;
    }
}

pageLinks.addEventListener("click", event => {
    const page = Number(event.target.closest("button")?.dataset.page);
    if (page && page !== currentPage) loadPage(page);
});
previous.addEventListener("click", () => loadPage(currentPage - 1));
next.addEventListener("click", () => loadPage(currentPage + 1));
retry.addEventListener("click", () => loadPage(requestedPage));
window.addEventListener("pageshow", event => {
    if (event.persisted) loadPage(currentPage);
});
loadPage(currentPage);
