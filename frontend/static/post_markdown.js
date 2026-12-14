const mdnSectionAliases = new Map([
    ["varying-responses", "상황에-따른-응답"],
    ["requests-with-credentials", "자격-증명을-포함한-요청"],
    ["보호", "가드"],
]);

function expandMdnMacro(match, name, args = "") {
    const macro = name.toLowerCase();
    const argumentsList = args.match(/"[^"]*"|'[^']*'|\d+/g)?.map(value => value.replace(/^['"]|['"]$/g, "")) ?? [];
    const [reference = "", label = reference] = argumentsList;
    switch (macro) {
    case "jsref":
    case "jssidebar":
    case "defaultapisidebar":
        return "";
    case "specifications":
        return "기술 명세는 아래 원문 링크에서 확인할 수 있습니다.";
    case "compat":
        return "브라우저 호환성 표는 아래 원문 링크에서 확인할 수 있습니다.";
    case "embedlivesample":
        return "실행 예제는 아래 원문 링크에서 확인할 수 있습니다.";
    case "optional_inline":
        return "(선택 사항)";
    case "rfc":
        return `RFC ${reference}${label !== reference ? ` (${label})` : ""}`;
    case "htmlelement":
        return `<${label}>`;
    case "domxref":
    case "jsxref":
    case "cssxref":
    case "glossary":
    case "httpmethod":
    case "httpstatus":
    case "httpheader":
        return label;
    default:
        return match;
    }
}

export function expandMdnMacros(markdown) {
    const renderText = markdown.renderer.rules.text;
    markdown.renderer.rules.text = (tokens, index, options, env, renderer) => {
        if (env.source?.hostname !== "developer.mozilla.org") {
            return renderText(tokens, index, options, env, renderer);
        }
        return markdown.utils.escapeHtml(tokens[index].content.replace(
            /\{\{\s*(\w+)\s*(?:\((.*?)\))?\s*\}\}/g, expandMdnMacro,
        ));
    };
}

function sectionSlug(text) {
    return text.normalize("NFKC").toLowerCase().trim()
        .replace(/[^\p{L}\p{N}\s_-]/gu, "")
        .replace(/[\s_-]+/g, "-");
}

function fragmentName(hash) {
    try {
        return decodeURIComponent(hash.slice(1));
    } catch {
        return hash.slice(1);
    }
}

export function connectPostSections(body, source) {
    const sections = new Map();
    for (const heading of body.querySelectorAll("h1, h2, h3, h4, h5, h6")) {
        const last = heading.lastChild;
        const explicit = last?.nodeType === Node.TEXT_NODE && /\s*\{#([^{}\s]+)\}\s*$/.exec(last.data);
        if (explicit) {
            last.deleteData(explicit.index, explicit[0].length);
        }
        const text = heading.textContent;
        const slug = sectionSlug(explicit?.[1] || text) || "section";
        const baseId = `post-section-${slug}`;
        let id = baseId;
        for (let suffix = 2; document.getElementById(id); suffix++) {
            id = `${baseId}-${suffix}`;
        }
        heading.id = id;
        const aliases = [slug, sectionSlug(text), ...Array.from(text.matchAll(/\(([^()]+)\)/g), match => sectionSlug(match[1]))];
        for (const alias of aliases) {
            if (alias && !sections.has(alias)) {
                sections.set(alias, id);
            }
        }
    }

    for (const link of body.querySelectorAll('a[href^="#"]')) {
        const hash = link.getAttribute("href");
        if (hash === "#") {
            continue;
        }
        const slug = sectionSlug(fragmentName(hash));
        const alias = source?.hostname === "developer.mozilla.org" ? mdnSectionAliases.get(slug) : null;
        const id = sections.get(slug) ?? sections.get(alias);
        if (id) {
            link.hash = id;
        } else if (source) {
            link.href = new URL(hash, source).href;
        }
    }
}
