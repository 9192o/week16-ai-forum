import { useState } from "react";
import type { SubmitEvent } from "react";
import type { CommentDetail } from "../types/post";

interface CommentSectionProps {
    postId: number;
    comments: CommentDetail[];
    submitting: boolean;
    onSubmittingChange: (submitting: boolean) => void;
    onChange: (update: (comments: CommentDetail[]) => CommentDetail[]) => void;
}

export function CommentSection({ postId, comments, submitting, onSubmittingChange, onChange }: CommentSectionProps) {
    const [action, setAction] = useState<{ method: "PATCH" | "DELETE"; comment: CommentDetail } | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [notice, setNotice] = useState("");
    const method = action?.method ?? "POST";
    const label = method === "POST" ? "댓글 작성" : method === "PATCH" ? "댓글 수정" : "댓글 삭제";

    function selectAction(nextAction: typeof action) {
        setAction(nextAction);
        setError(null);
        setNotice("");
    }

    async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
        event.preventDefault();
        if (submitting) return;

        const form = event.currentTarget;
        const fields = new FormData(form);
        const author = String(fields.get("author") ?? "").trim();
        const content = String(fields.get("content") ?? "");
        const password = String(fields.get("password") ?? "");
        setNotice("");

        if ((method === "POST" && !author) || (method !== "DELETE" && !content.trim()) || !password.trim()) {
            setError("필수 입력란을 채워 주세요.");
            return;
        }

        onSubmittingChange(true);
        setError(null);
        try {
            const url = `/api/posts/${postId}/comments` + (action ? `/${action.comment.id}` : "");
            const headers = new Headers();
            if (action) headers.set("Resource-Password", encodeURIComponent(password));
            if (method !== "DELETE") headers.set("Content-Type", "application/json");
            const body = method === "POST" ? { author, content, password } : { content };
            const response = await fetch(url, {
                method,
                headers,
                body: method === "DELETE" ? undefined : JSON.stringify(body),
            });

            if (response.status === 204 && action?.method === "DELETE") {
                onChange((current) => current.filter((comment) => comment.id !== action.comment.id));
            } else if (response.ok) {
                const saved: CommentDetail = await response.json();
                onChange((current) => action
                    ? current.map((comment) => comment.id === saved.id ? saved : comment)
                    : [...current, saved].sort((a, b) => a.created_at.localeCompare(b.created_at) || a.id - b.id));
            } else {
                const messages: Record<number, string> = {
                    403: "댓글 비밀번호가 일치하지 않습니다.",
                    404: action ? "댓글을 찾을 수 없습니다." : "게시글을 찾을 수 없습니다.",
                    422: "댓글 입력값을 확인해 주세요.",
                };
                setError(messages[response.status] ?? `${label}에 실패했습니다.`);
                return;
            }

            form.reset();
            setAction(null);
            setNotice(`${label}을 완료했습니다.`);
        } catch {
            setError(`${label}에 실패했습니다.`);
        } finally {
            onSubmittingChange(false);
        }
    }

    const form = (
        <form key={action ? `${method}-${action.comment.id}` : method} onSubmit={handleSubmit}>
            <fieldset disabled={submitting}>
                <legend>{method === "DELETE" ? "댓글을 삭제할까요?" : label}</legend>
                {method === "POST" && <label>작성자 <input name="author" required /></label>}
                {method !== "DELETE" && (
                    <label>본문 <textarea name="content" defaultValue={action?.comment.content} required /></label>
                )}
                <label>댓글 비밀번호 <input name="password" type="password" required /></label>
                <button className={method === "DELETE" ? "danger" : "primary"} type="submit">{submitting ? "처리 중…" : label}</button>
                {action && <button type="button" onClick={() => selectAction(null)}>취소</button>}
            </fieldset>
            {error && <p role="alert">{error}</p>}
        </form>
    );

    return (
        <section className="comments" aria-label="댓글">
            <h2>댓글 <span>{comments.length}</span></h2>
            {notice && <p role="status">{notice}</p>}
            {comments.length === 0 ? (
                <p>아직 댓글이 없습니다.</p>
            ) : (
                <ul>
                    {comments.map((comment) => (
                        <li key={comment.id}>
                            <div className="post-meta">
                                <strong>{comment.author}</strong>
                                {" · "}
                                <time dateTime={comment.created_at}>
                                    {new Date(comment.created_at).toLocaleString("ko-KR")}
                                </time>
                            </div>
                            <p className="comment-body">{comment.content}</p>
                            {action?.comment.id === comment.id ? form : (
                                <>
                                    <button type="button" disabled={submitting} onClick={() => selectAction({ method: "PATCH", comment })}>
                                        댓글 수정
                                    </button>
                                    <button type="button" disabled={submitting} onClick={() => selectAction({ method: "DELETE", comment })}>
                                        댓글 삭제
                                    </button>
                                </>
                            )}
                        </li>
                    ))}
                </ul>
            )}
            {!action && form}
        </section>
    );
}
