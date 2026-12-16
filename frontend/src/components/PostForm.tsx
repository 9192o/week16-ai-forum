import { useState } from "react";
import type { SubmitEvent } from "react";
import type { PostDetail } from "../types/post";

interface PostFormProps {
    post?: PostDetail;
    onSaved: (post: PostDetail) => void;
    onCancel: () => void;
}

export function PostForm({ post, onSaved, onCancel }: PostFormProps) {
    const [submitting, setSubmitting] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const initialTitle = post?.title.replace(/[\r\n]/g, "") ?? "";
    const initialContent = post?.content.replace(/\r\n?/g, "\n") ?? "";
    const initialTags = post?.tags.join("\n").replace(/\r\n?/g, "\n") ?? "";

    async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
        event.preventDefault();
        if (submitting) return;

        const fields = new FormData(event.currentTarget);
        const title = String(fields.get("title"));
        const content = String(fields.get("content"));
        const password = String(fields.get("password"));
        const author = String(fields.get("author") ?? "");
        const tagInput = String(fields.get("tags"));
        const tags = tagInput.split("\n").map((tag) => tag.trim()).filter(Boolean);

        if (!title.trim() || !content.trim() || !password.trim() || (!post && !author.trim())) {
            setError("필수 항목에 공백 외의 글자를 입력해 주세요.");
            return;
        }

        let body: string;
        if (post) {
            const changes: Partial<Pick<PostDetail, "title" | "content" | "tags">> = {};
            if (title !== initialTitle) changes.title = title;
            if (content !== initialContent) changes.content = content;
            if (tagInput !== initialTags) changes.tags = tags;
            if (Object.keys(changes).length === 0) {
                setError("수정할 내용을 입력해 주세요.");
                return;
            }
            body = JSON.stringify(changes);
        } else {
            body = JSON.stringify({ title, content, author, password, tags });
        }

        setSubmitting(true);
        setError(null);
        try {
            const headers: Record<string, string> = { "Content-Type": "application/json" };
            if (post) headers["Resource-Password"] = encodeURIComponent(password);

            const response = await fetch(post ? `/api/posts/${post.id}` : "/api/posts", {
                method: post ? "PATCH" : "POST",
                headers,
                body,
            });

            if (response.status === 403) {
                setError("게시글 비밀번호가 일치하지 않습니다.");
            } else if (response.status === 404) {
                setError("게시글을 찾을 수 없습니다.");
            } else if (response.status === 422) {
                setError("입력값을 확인해 주세요.");
            } else if (!response.ok) {
                setError("게시글을 저장하지 못했습니다.");
            } else {
                const savedPost: PostDetail = await response.json();
                onSaved(savedPost);
            }
        } catch {
            setError("게시글을 저장하지 못했습니다.");
        } finally {
            setSubmitting(false);
        }
    }

    return (
        <form className="article compose-form" onSubmit={handleSubmit}>
            <h1>{post ? "게시글 수정" : "게시글 작성"}</h1>
            {error && <p role="alert">{error}</p>}
            <fieldset disabled={submitting}>
                {!post && (
                    <p><label>작성자 <input name="author" required /></label></p>
                )}
                <p><label>제목 <input name="title" defaultValue={initialTitle} required /></label></p>
                <p><label>본문 <textarea name="content" rows={9} defaultValue={initialContent} required /></label></p>
                <p><label>태그 (한 줄에 하나) <textarea name="tags" defaultValue={initialTags} /></label></p>
                <p><label>비밀번호 <input name="password" type="password" required /></label></p>
                <button className="primary" type="submit">{submitting ? "저장 중…" : "저장"}</button>
                <button type="button" onClick={onCancel}>취소</button>
            </fieldset>
        </form>
    );
}
