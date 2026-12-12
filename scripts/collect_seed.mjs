import { createHash } from "node:crypto";
import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { dirname } from "node:path";
import { createInterface } from "node:readline/promises";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

const require = createRequire(import.meta.url);
const seedPath = fileURLToPath(new URL("../backend/seed_posts.json", import.meta.url));
const localSeedPath = fileURLToPath(new URL("../instance/seed_posts.json", import.meta.url));
const forumUrl = "https://jungle-lms.krafton.com/forum";
const targetCount = 30;

function normalizeSource(value) {
    const url = new URL(value);
    const publicBlog = ["velog.io", "blog.naver.com", "m.blog.naver.com", "ozlog.dev", "bennjung.github.io"]
        .includes(url.hostname) || url.hostname.endsWith(".tistory.com");
    if (url.protocol !== "https:" || !publicBlog || url.username || url.password || url.port) {
        throw new Error("지원하는 공개 블로그 주소가 아닙니다.");
    }
    url.hash = "";
    for (const name of [...url.searchParams.keys()]) {
        if (name.startsWith("utm_")) url.searchParams.delete(name);
    }
    return url.href;
}

async function collectForumLinks(context, existing) {
    const page = await context.newPage();
    await page.goto(forumUrl, { waitUntil: "domcontentloaded" });
    const cards = page.locator("div.cursor-pointer").filter({ has: page.locator("svg.lucide-link") });
    try {
        await cards.first().waitFor({ timeout: 5000 });
    } catch {
        if (!process.stdin.isTTY) {
            throw new Error("--forum은 별도 Chrome 창에서 로그인할 수 있는 터미널에서 실행해 주세요.");
        }
        const input = createInterface({ input: process.stdin, output: process.stdout });
        try {
            await input.question("Chrome에서 정글 LMS에 로그인하고 포럼을 연 뒤 Enter를 누르세요. ");
        } finally {
            input.close();
        }
        await cards.first().waitFor({ timeout: 15000 });
    }

    const sources = new Map();
    const count = Math.min(await cards.count(), 45);
    for (let index = 0; index < count; index++) {
        const card = cards.nth(index);
        const title = (await card.locator("span.font-medium").first().textContent())?.trim();
        let popup;
        try {
            [popup] = await Promise.all([
                page.waitForEvent("popup", { timeout: 8000 }),
                card.click({ timeout: 8000 }),
            ]);
            await popup.waitForURL(url => url.protocol === "https:", { timeout: 10000 });
            const sourceUrl = normalizeSource(popup.url());
            if (title && !sources.has(sourceUrl)) {
                sources.set(sourceUrl, existing.get(sourceUrl) ?? {
                    title,
                    source_url: sourceUrl,
                    seed_key: "jungle-" + createHash("sha256").update(sourceUrl).digest("hex").slice(0, 16),
                    tags: ["WIL"],
                    comments: [],
                });
            }
        } catch (error) {
            console.error(`LMS 링크 건너뜀: ${title ?? index + 1} (${error.message.split("\n")[0]})`);
        } finally {
            await popup?.close();
        }
    }
    await page.close();
    return [...sources.values()];
}

async function readSource(context, source) {
    const page = await context.newPage();
    try {
        const response = await page.goto(source.source_url, {
            waitUntil: "domcontentloaded",
            timeout: 15000,
        });
        if (!response?.ok()) throw new Error(`HTTP ${response?.status() ?? "응답 없음"}`);
        const host = new URL(normalizeSource(page.url())).hostname;
        const root = host === "blog.naver.com" && await page.locator("#mainFrame").count()
            ? page.frameLocator("#mainFrame").locator("body")
            : page.locator("body");
        const isNaver = host === "blog.naver.com" || host === "m.blog.naver.com";
        const article = host === "velog.io" ? ".atom-one"
            : isNaver ? ".se-main-container, #postViewArea"
            : host.endsWith(".tistory.com") ? ".tt_article_useless_p_margin, .contents_style"
            : "article";
        await root.locator(article).first().waitFor({ timeout: 7500 });
        if (host === "velog.io") {
            await root.getByRole("heading", { name: /\d+개의 댓글/ }).first()
                .waitFor({ timeout: 4000 }).catch(() => {});
            for (const replies of await root.getByText(/답글\s*\d+개\s*보기|\d+개의 답글 보기/).all()) {
                await replies.click({ timeout: 3000 }).catch(() => {});
            }
        } else if (isNaver) {
            const openComments = root.getByRole("button", { name: /댓글\s*[1-9]/ })
                .or(root.locator("a.btn_comment").filter({ hasText: /댓글\s*[1-9]/ }))
                .filter({ visible: true }).first();
            if (await openComments.count()) {
                await openComments.click({ timeout: 3000 }).catch(() => {});
                await root.locator(".u_cbox_comment, .commentbox .comment").first()
                    .waitFor({ timeout: 4000 }).catch(() => {});
            }
        }
        const details = await root.evaluate((documentBody, articleSelector) => {
            const content = documentBody.querySelector(articleSelector);
            const comments = [...documentBody.querySelectorAll(
                "div.comment:has(.comment-info), .u_cbox_comment, .tt-item-reply"
            )].map(comment => ({
                author: comment.querySelector(".comment-info a:not(:has(img)), .u_cbox_nick, .tt-link-user")
                    ?.textContent?.trim(),
                body: comment.querySelector(".atom-one, .u_cbox_contents, .tt-desc")?.innerText?.trim(),
            })).filter(comment => comment.author && comment.body);
            return {
                text: content?.innerText?.trim(),
                author: documentBody.ownerDocument.querySelector('meta[name="author"]')?.content,
                comments,
            };
        }, article);
        if (!details.text) throw new Error("본문을 읽지 못했습니다.");
        return {
            seed_key: source.seed_key,
            title: source.title.slice(0, 100),
            author: (source.author || details.author || host).slice(0, 30),
            source_url: source.source_url,
            tags: source.tags,
            body: details.text + "\n\n원문: " + source.source_url,
            comments: details.comments,
        };
    } finally {
        await page.close();
    }
}

async function main() {
    const { values } = parseArgs({
        options: { forum: { type: "boolean" }, output: { type: "string", default: localSeedPath } },
    });
    const previous = JSON.parse(await readFile(seedPath, "utf8"));
    const existing = new Map(previous.map(post => [normalizeSource(post.source_url), post]));
    const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
    const browser = await chromium.launch({ channel: "chrome", headless: !values.forum });
    try {
        let candidates = [...existing.values()];
        if (values.forum) {
            const forumContext = await browser.newContext();
            try {
                candidates = await collectForumLinks(forumContext, existing);
            } finally {
                await forumContext.close();
            }
        }
        const context = await browser.newContext();
        const posts = [];
        for (let index = 0; index < candidates.length && posts.length < targetCount;) {
            const batch = candidates.slice(index, index + Math.min(3, targetCount - posts.length));
            index += batch.length;
            const results = await Promise.allSettled(batch.map(source => readSource(context, source)));
            results.forEach((result, offset) => {
                if (result.status === "fulfilled") posts.push(result.value);
                else console.error(`원문 확인 실패: ${batch[offset].source_url} (${result.reason.message.split("\n")[0]})`);
            });
        }
        if (posts.length !== targetCount) {
            throw new Error(`공개 원문 ${posts.length}개만 읽었습니다. 출력 파일은 그대로 유지합니다.`);
        }
        const temporaryOutput = values.output + ".tmp";
        await mkdir(dirname(values.output), { recursive: true });
        await writeFile(temporaryOutput, JSON.stringify(posts, null, 2) + "\n", "utf8");
        await rename(temporaryOutput, values.output);
        console.log(`게시글 ${posts.length}개, 댓글 ${posts.reduce((sum, post) => sum + post.comments.length, 0)}개 저장: ${values.output}`);
    } finally {
        await browser.close();
    }
}

main().catch(error => {
    console.error(error.message);
    process.exitCode = 1;
});
