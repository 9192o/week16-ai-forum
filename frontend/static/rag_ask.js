import { askAgent, renderAgentResult } from "./agent_result.js";

const form = document.querySelector("#rag-form");
const submit = form.querySelector("button");
const status = document.querySelector("#rag-response");
const references = document.querySelector("#rag-references");
const tools = document.querySelector("#rag-tools");
const sources = document.querySelector("#rag-sources");

form.addEventListener("submit", async event => {
    event.preventDefault();
    if (submit.disabled) {
        return;
    }
    submit.disabled = true;
    status.textContent = "요청을 확인하는 중입니다.";
    references.hidden = true;
    tools.textContent = "";
    try {
        const result = await askAgent(form.action, Object.fromEntries(new FormData(form)));
        renderAgentResult(result, status, references, sources, tools);
        const suggestions = [
            result.suggested_title && `추천 제목 · ${result.suggested_title}`,
            result.tags.length && `추천 태그 · ${result.tags.join(", ")}`,
        ].filter(Boolean);
        if (suggestions.length) {
            status.textContent += "\n" + suggestions.join("\n");
        }
    } catch (error) {
        status.textContent = error.message || "답변을 불러오지 못했어요.";
    } finally {
        submit.disabled = false;
    }
});
