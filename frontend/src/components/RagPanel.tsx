import { useState } from "react";
import type { SubmitEvent } from "react";
import type { SearchResponse } from "../types/rag";

const fallbackMessages = {
    index_preparing: "의미 검색을 준비 중입니다. 키워드 검색 결과를 표시합니다.",
    model_unavailable: "임베딩 서버에 연결할 수 없어 키워드 검색 결과를 표시합니다.",
    model_timeout: "의미 검색 시간이 초과되어 키워드 검색 결과를 표시합니다.",
};

export function RagPanel() {
    const [asking, setAsking] = useState(false);
    const [input, setInput] = useState("");
    const [search, setSearch] = useState<SearchResponse | null>(null);
    const [error, setError] = useState("");

    async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
        event.preventDefault();
        const query = input.trim();
        if (asking || !query) return;

        setSearch(null);
        setError("");
        try {
            const response = await fetch("/api/rag/search", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ query }),
            });
            if (!response.ok) throw new Error("검색을 완료하지 못했습니다.");
            const data: SearchResponse = await response.json();
            setSearch(data);
        } catch {
            setError("검색을 완료하지 못했습니다.");
        }
    }

    return (
        <section aria-labelledby="rag-heading">
            <h2 id="rag-heading">게시판 AI</h2>
            <label>
                기능{" "}
                <select value={asking ? "ask" : "search"} onChange={(event) => setAsking(event.target.value === "ask")}>
                    <option value="search">유사 글 검색</option>
                    <option value="ask">질의응답</option>
                </select>
            </label>
            <form onSubmit={handleSubmit}>
                <label>
                    {asking ? "질문" : "검색어"}
                    <textarea value={input} onChange={(event) => setInput(event.target.value)} />
                </label>
                <button type="submit" disabled={asking || !input.trim()}>
                    {asking ? "질문하기" : "유사 글 검색"}
                </button>
            </form>
            {!asking && error && <p role="alert">{error}</p>}
            {!asking && search && (
                <>
                    <p role="status">
                        {search.mode === "semantic" ? "의미 검색 결과" :
                            search.fallback_reason ? fallbackMessages[search.fallback_reason] : "키워드 검색 결과"}
                    </p>
                    {search.results.length === 0 ? <p role="status">유사 글 검색 결과가 없습니다.</p> : (
                        <ul>
                            {search.results.map((post) => (
                                <li key={post.post_id}>
                                    <h3>{post.post_title}</h3>
                                    {post.excerpts.map((source) => (
                                        <blockquote key={source.comment_id ?? "post"} style={{ whiteSpace: "pre-wrap" }}>
                                            <strong>{source.comment_id === null ? "본문" : "댓글"}</strong>{"\n"}
                                            {source.excerpt}
                                        </blockquote>
                                    ))}
                                </li>
                            ))}
                        </ul>
                    )}
                </>
            )}
        </section>
    );
}
