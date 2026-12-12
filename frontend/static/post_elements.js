const dateFormatter = new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Seoul",
    dateStyle: "short",
    timeStyle: "short",
});

export function createTime(createdAt) {
    const time = document.createElement("time");
    time.dateTime = createdAt;
    time.textContent = dateFormatter.format(new Date(createdAt));
    return time;
}

export function renderTags(container, tags) {
    container.replaceChildren(...tags.map(tag => {
        const label = document.createElement("span");
        label.className = "tag";
        label.textContent = tag;
        return label;
    }));
}
