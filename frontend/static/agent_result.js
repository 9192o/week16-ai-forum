export function renderSource(source) {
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

export async function askAgent(url, payload) {
    const response = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
    });
    const result = await response.json();
    if (!response.ok) {
        throw new Error(result.message);
    }
    return result;
}

export function renderAgentResult(result, status, references, sources, tools) {
    status.textContent = result.answer;
    sources.replaceChildren(...result.sources.map(renderSource));
    references.hidden = !result.sources.length;
    tools.textContent = result.tools.length ? "사용한 도구 · " + result.tools.map(tool => {
        const id = tool.post_id ? ` #${tool.post_id}` : "";
        return `${tool.name}${id}${tool.status === "failed" ? " (실패)" : ""}`;
    }).join(", ") : "";
}
