const form = document.querySelector("#rag-form");
const submit = form.querySelector("button");
const status = document.querySelector("#rag-response");
const references = document.querySelector("#rag-references");
const sources = document.querySelector("#rag-sources");

function renderSource(source) {
    const item = document.createElement("li");
    const detail = document.createElement("a");
    detail.href = `/posts/${source.post_id}`;
    detail.textContent = source.title;
    item.append(detail, ` · 글 #${source.post_id}`);
    if (source.source_url && URL.canParse(source.source_url)) {
        const url = new URL(source.source_url);
        if (["http:", "https:"].includes(url.protocol)) {
            const original = document.createElement("a");
            original.href = url.href;
            original.target = "_blank";
            original.rel = "noopener noreferrer";
            original.textContent = "원문";
            item.append(" · ", original);
        }
    }
    return item;
}

form.addEventListener("submit", async event => {
    event.preventDefault();
    if (submit.disabled) {
        return;
    }
    submit.disabled = true;
    status.textContent = "게시글에서 답변 근거를 찾는 중입니다.";
    references.hidden = true;
    sources.replaceChildren();
    try {
        const response = await fetch(form.action, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(Object.fromEntries(new FormData(form))),
        });
        const result = await response.json();
        status.textContent = response.ok ? result.answer : result.message;
        if (response.ok && result.sources.length) {
            sources.replaceChildren(...result.sources.map(renderSource));
            references.hidden = false;
        }
    } catch {
        status.textContent = "답변을 불러오지 못했어요. 다시 시도해 주세요.";
    } finally {
        submit.disabled = false;
    }
});
