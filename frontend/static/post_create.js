import { showFieldErrors } from "./form_errors.js";

const form = document.querySelector(".post-form");
const fields = form.querySelector("fieldset");
const saveStatus = document.querySelector("#save-status");

form.addEventListener("submit", async event => {
    event.preventDefault();
    if (fields.disabled) {
        return;
    }

    const payload = Object.fromEntries(new FormData(form));
    payload.tags = payload.tags.split(",");
    showFieldErrors(form);
    fields.disabled = true;
    saveStatus.textContent = "게시글을 저장하는 중입니다.";
    let detailUrl;

    try {
        const response = await fetch(form.action, {
            method: form.dataset.method,
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        const result = await response.json();
        if (response.ok) {
            detailUrl = `/posts/${result.id}`;
            window.location.replace(detailUrl);
        } else {
            showFieldErrors(form, result.field_errors);
            saveStatus.textContent = result.message;
        }
    } catch {
        saveStatus.textContent = "게시글 저장 결과를 확인하지 못했습니다.";
    } finally {
        if (!detailUrl) {
            fields.disabled = false;
            form.querySelector('[aria-invalid="true"]')?.focus();
        }
    }
});
