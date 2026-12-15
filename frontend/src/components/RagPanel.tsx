import { useState } from "react";
import type { SubmitEvent } from "react";
import type { AskResponse, SearchResponse } from "../types/rag";
import "./RagPanel.css";

const fallbackMessages = {
    index_preparing: "의미 검색을 준비 중입니다. 키워드 검색 결과를 표시합니다.",
    model_unavailable: "임베딩 서버에 연결할 수 없어 키워드 검색 결과를 표시합니다.",
    model_timeout: "의미 검색 시간이 초과되어 키워드 검색 결과를 표시합니다.",
};

const answerKinds = { explanation: "설명", cause: "원인", solution: "해결", code_example: "코드 예시" };
const answerStatuses = { answered: "답변", partial: "부분 답변", insufficient_evidence: "근거 부족" };

interface RagPanelProps {
    onSelectPost: (postId: number) => void;
}

export function RagPanel({ onSelectPost }: RagPanelProps) {
    const [asking, setAsking] = useState(false);
    const [input, setInput] = useState("");
    const [search, setSearch] = useState<SearchResponse | null>(null);
    const [answer, setAnswer] = useState<AskResponse | null>(null);
    const [error, setError] = useState("");
    const [pending, setPending] = useState(false);
    const text = input.trim();
    const limit = asking ? 4000 : 1000;
    const tooLong = Array.from(text).length > limit;

    async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
        event.preventDefault();
        if (pending || !text || tooLong) return;

        const failureMessage = asking ? "답변을 불러오지 못했습니다." : "검색을 완료하지 못했습니다.";
        setPending(true);
        setSearch(null);
        setAnswer(null);
        setError("");
        try {
            const response = await fetch(asking ? "/api/rag/ask" : "/api/rag/search", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(asking ? { question: text } : { query: text }),
            });
            if (!response.ok) {
                const failure: { detail?: { message?: string } } = await response.json();
                const message = failure?.detail?.message;
                setError(typeof message === "string" ? message : failureMessage);
                return;
            }
            if (asking) {
                const data: AskResponse = await response.json();
                setAnswer(data);
            } else {
                const data: SearchResponse = await response.json();
                setSearch(data);
            }
        } catch {
            setError(failureMessage);
        } finally {
            setPending(false);
        }
    }

    return (
        <section className="rag-panel" aria-labelledby="rag-heading">
            <h2 id="rag-heading">게시판 AI</h2>
            <label>
                기능{" "}
                <select disabled={pending} value={asking ? "ask" : "search"} onChange={(event) => {
                    setAsking(event.target.value === "ask");
                    setError("");
                }}>
                    <option value="search">유사 글 검색</option>
                    <option value="ask">질의응답</option>
                </select>
            </label>
            <form onSubmit={handleSubmit}>
                <label>
                    {asking ? "질문" : "검색어"}
                    <textarea
                        rows={3}
                        disabled={pending}
                        aria-invalid={tooLong || undefined}
                        aria-describedby="rag-input-limit"
                        value={input}
                        onChange={(event) => setInput(event.target.value)}
                    />
                </label>
                <small id="rag-input-limit" role={tooLong ? "alert" : undefined}>최대 {limit.toLocaleString("ko-KR")}자</small>{" "}
                <button type="submit" disabled={pending || !text || tooLong}>
                    {asking ? "질문하기" : "유사 글 검색"}
                </button>
            </form>
            {pending && <p role="status">{asking ? "근거를 찾아 답변을 작성하는 중입니다." : "유사 글을 찾는 중입니다."}</p>}
            {error && <p role="alert">{error}</p>}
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
                                    <h3>
                                        <button type="button" onClick={() => onSelectPost(post.post_id)}>
                                            {post.post_title}
                                        </button>
                                    </h3>
                                    {post.excerpts.map((source) => (
                                        <blockquote key={source.comment_id ?? "post"}>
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
            {asking && answer && (
                <>
                    <p role="status">{answerStatuses[answer.status]}{answer.message ? ` · ${answer.message}` : ""}</p>
                    {answer.items.map((item, index) => (
                        <article key={index}>
                            <h3>{answerKinds[item.kind]}</h3>
                            <p>{item.text}</p>
                            {item.excerpts.map((source, sourceIndex) => (
                                <blockquote key={sourceIndex}>
                                    <button type="button" onClick={() => onSelectPost(source.post_id)}>
                                        {source.post_title}
                                    </button>
                                    {" · "}{source.comment_id === null ? "본문" : "댓글"}{"\n"}
                                    {source.excerpt}
                                </blockquote>
                            ))}
                        </article>
                    ))}
                </>
            )}
        </section>
    );
}
