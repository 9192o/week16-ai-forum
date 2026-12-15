import { useState } from "react";

export function RagPanel() {
    const [asking, setAsking] = useState(false);
    const [input, setInput] = useState("");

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
            <form onSubmit={(event) => event.preventDefault()}>
                <label>
                    {asking ? "질문" : "검색어"}
                    <textarea value={input} onChange={(event) => setInput(event.target.value)} />
                </label>
                <button type="submit" disabled>{asking ? "질문하기" : "유사 글 검색"}</button>
            </form>
        </section>
    );
}
