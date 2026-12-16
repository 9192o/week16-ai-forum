import { askAgent, renderAgentResult } from "./agent_result.js";

const button = document.querySelector("#draft-check");
const panel = document.querySelector(".draft-check-result");
const status = document.querySelector("#draft-check-status");
const suggestions = document.querySelector("#draft-check-suggestions");
const references = document.querySelector("#draft-check-references");
const sources = document.querySelector("#draft-check-sources");
const tools = document.querySelector("#draft-check-tools");
const labels = {
    likely_duplicate: "중복 가능성 높음",
    related_only: "관련 글은 있지만 중복 근거 부족",
    no_related: "관련 글을 찾지 못함",
    incomplete: "점검을 완료하지 못함",
};

button.addEventListener("click", async () => {
    const title = document.querySelector("#title").value.trim();
    const body = document.querySelector("#body").value.trim();
    panel.hidden = false;
    suggestions.textContent = "";
    references.hidden = true;
    tools.textContent = "";
    if (!title && !body) {
        status.textContent = "점검할 제목이나 본문을 입력해 주세요.";
        return;
    }
    button.disabled = true;
    status.textContent = "비슷한 게시글을 확인하는 중입니다.";
    try {
        const result = await askAgent(button.dataset.url, { mode: "draft", title, body });
        renderAgentResult(result, status, references, sources, tools);
        if (labels[result.duplicate_status]) {
            status.textContent = labels[result.duplicate_status] + "\n" + status.textContent;
        }
        suggestions.textContent = [
            result.action === "comment" && "제안 · 관련 글의 댓글로 이어서 질문해 보세요.",
            result.action === "new_post" && "제안 · 초안을 다듬어 새 글로 올려 보세요.",
            result.suggested_title && `추천 제목 · ${result.suggested_title}`,
            result.tags.length && `추천 태그 · ${result.tags.join(", ")}`,
        ].filter(Boolean).join("\n");
    } catch (error) {
        status.textContent = error.message || "점검 결과를 불러오지 못했어요.";
    } finally {
        button.disabled = false;
    }
});
