import { useLayoutEffect, useRef, useState } from "react";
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
const modeLabels = { ask: "질의응답", search: "유사 글 검색" };

interface RagPanelProps {
    onSelectPost: (postId: number) => void;
}

type Mode = keyof typeof modeLabels;
type Reply =
    | { kind: "ask"; data: AskResponse }
    | { kind: "search"; data: SearchResponse }
    | { kind: "error"; message: string };

interface Turn {
    mode: Mode;
    text: string;
    reply: Reply | null;
}

function ChatReply({ turn, onSelectPost }: RagPanelProps & { turn: Turn }) {
    const { reply } = turn;
    if (!reply) {
        return <p className="chat-pending">{turn.mode === "ask" ? "게시글에서 답변 근거를 찾는 중…" : "유사 글을 찾는 중…"}</p>;
    }
    if (reply.kind === "error") return <p className="chat-error">{reply.message}</p>;

    if (reply.kind === "search") {
        const search = reply.data;
        return (
            <>
                <p className="reply-status">
                    {search.mode === "semantic" ? "의미 검색 결과" :
                        search.fallback_reason ? fallbackMessages[search.fallback_reason] : "키워드 검색 결과"}
                </p>
                {search.results.length === 0 ? <p>유사 글 검색 결과가 없습니다.</p> : (
                    <ul className="search-results">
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
        );
    }

    const answer = reply.data;
    return (
        <>
            <p className="reply-status">{answerStatuses[answer.status]}{answer.message ? ` · ${answer.message}` : ""}</p>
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
    );
}

export function RagPanel({ onSelectPost }: RagPanelProps) {
    const [mode, setMode] = useState<Mode>("ask");
    const [input, setInput] = useState("");
    const [turns, setTurns] = useState<Turn[]>([]);
    const transcript = useRef<HTMLDivElement>(null);
    const turnCount = turns.length;
    const pending = turnCount > 0 && turns[turnCount - 1].reply === null;
    const asking = mode === "ask";
    const text = input.trim();
    const limit = asking ? 4000 : 1000;
    const tooLong = Array.from(text).length > limit;

    useLayoutEffect(() => {
        const log = transcript.current;
        if (!log || turnCount === 0) return;
        log.scrollTop = log.scrollHeight;
    }, [turnCount]);

    async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
        event.preventDefault();
        if (pending || !text || tooLong) return;

        const failureMessage = asking ? "답변을 불러오지 못했습니다." : "검색을 완료하지 못했습니다.";
        const turn: Turn = { mode, text, reply: null };
        setTurns((current) => [...current, turn]);
        setInput("");

        let reply: Reply;
        try {
            const response = await fetch(asking ? "/api/rag/ask" : "/api/rag/search", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(asking ? { question: text } : { query: text }),
            });
            if (!response.ok) {
                const failure: { detail?: { message?: string } } = await response.json();
                const message = failure?.detail?.message;
                reply = { kind: "error", message: typeof message === "string" ? message : failureMessage };
            } else if (asking) {
                reply = { kind: "ask", data: await response.json() as AskResponse };
            } else {
                reply = { kind: "search", data: await response.json() as SearchResponse };
            }
        } catch {
            reply = { kind: "error", message: failureMessage };
        }
        setTurns((current) => current.map((entry) => entry === turn ? { ...entry, reply } : entry));
    }

    return (
        <div className="rag-panel">
            <div className="chat-log" ref={transcript} role="log" aria-label="도우미 대화" tabIndex={0}>
                <p className="chat-bubble chat-intro">어떤 개발 질문이 있으세요? 게시글과 댓글에서 근거를 찾아 답해 드려요.</p>
                <ol className="chat-turns">
                    {turns.map((turn, index) => (
                        <li className="chat-turn" key={index}>
                            <div className="chat-bubble chat-user">
                                <span className="chat-meta"><span className="sr-only">나 · </span>{modeLabels[turn.mode]}</span>
                                <p>{turn.text}</p>
                            </div>
                            <div className="chat-bubble chat-reply">
                                <span className="chat-meta">게시판 도우미</span>
                                <ChatReply turn={turn} onSelectPost={onSelectPost} />
                            </div>
                        </li>
                    ))}
                </ol>
            </div>
            <form className="chat-composer" onSubmit={handleSubmit}>
                <fieldset className="rag-modes">
                    <legend className="sr-only">도우미 기능</legend>
                    <label>
                        <input type="radio" name="rag-mode" checked={asking} onChange={() => setMode("ask")} />
                        <span>{modeLabels.ask}</span>
                    </label>
                    <label>
                        <input type="radio" name="rag-mode" checked={!asking} onChange={() => setMode("search")} />
                        <span>{modeLabels.search}</span>
                    </label>
                </fieldset>
                <div className="chat-input">
                    <label className="sr-only" htmlFor="rag-message">{asking ? "질문" : "검색어"}</label>
                    <textarea
                        id="rag-message"
                        rows={2}
                        placeholder={asking ? "예: 리스트의 최댓값은 어떻게 구하나요?" : "예: 리스트에서 중복된 값 제거하기"}
                        aria-invalid={tooLong || undefined}
                        aria-describedby="rag-input-limit"
                        value={input}
                        onChange={(event) => setInput(event.target.value)}
                        onKeyDown={(event) => {
                            if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
                            event.preventDefault();
                            event.currentTarget.form?.requestSubmit();
                        }}
                    />
                    <button className="primary" type="submit" disabled={pending || !text || tooLong}>전송</button>
                </div>
                <small id="rag-input-limit" role={tooLong ? "alert" : undefined}>최대 {limit.toLocaleString("ko-KR")}자</small>
            </form>
        </div>
    );
}
