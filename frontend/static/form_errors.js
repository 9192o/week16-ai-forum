export function showFieldErrors(form, errors = {}) {
    for (const message of form.querySelectorAll(".field-error")) {
        const field = message.id.replace(/-error$/, "");
        const input = form.elements.namedItem(field);
        message.textContent = errors[field] ?? "";
        message.hidden = !errors[field];
        if (errors[field]) {
            input.setAttribute("aria-invalid", "true");
        } else {
            input.removeAttribute("aria-invalid");
        }
    }
}
