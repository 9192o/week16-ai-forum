import { useState, useEffect } from "react";
import type { SubmitEvent } from "react";
import type { PostDetail as PostDetailData } from "../types/post";
import { CommentSection } from "./CommentSection";
import { PostForm } from "./PostForm";

interface PostDetailProps {
    postId: number;
    onBack: () => void;
    onUpdated: () => void;
    onDeleted: () => void;
}

export function PostDetail({ postId, onBack, onUpdated, onDeleted }: PostDetailProps) {
    const [post, setPost] = useState<PostDetailData | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [editing, setEditing] = useState(false);
    const [confirmingDelete, setConfirmingDelete] = useState(false);
    const [deleting, setDeleting] = useState(false);
    const [deleteError, setDeleteError] = useState<string | null>(null);
    const [savingComment, setSavingComment] = useState(false);

    useEffect(() => {
        const controller = new AbortController();

        async function fetchDetail() {
            try {
                setLoading(true);
                setError(null);

                const response = await fetch(`/api/posts/${postId}`, {
                    signal: controller.signal,
                });

                if (response.status === 404) {
                    throw new Error("게시글을 찾을 수 없습니다.");
                }
                if (!response.ok) {
                    throw new Error(`게시글을 불러오지 못했습니다. (${response.status})`);
                }

                const data: PostDetailData = await response.json();
                setPost(data);
            }
            catch (error) {
                if (error instanceof DOMException && error.name === "AbortError")
                    return;
                setError(error instanceof Error ? error.message : "알 수 없는 오류");
            }
            finally {
                setLoading(false);
            }
        }
        fetchDetail();
        return () => controller.abort();
    }, [postId]);

    async function handleDelete(event: SubmitEvent<HTMLFormElement>) {
        event.preventDefault();
        if (deleting) return;

        const fields = new FormData(event.currentTarget);
        const password = String(fields.get("password"));
        if (!password.trim()) {
            setDeleteError("게시글 비밀번호를 입력해 주세요.");
            return;
        }

        setDeleting(true);
        setDeleteError(null);
        try {
            const response = await fetch(`/api/posts/${postId}`, {
                method: "DELETE",
                headers: { "Resource-Password": encodeURIComponent(password) },
            });

            if (response.status === 204) {
                onDeleted();
            } else if (response.status === 403) {
                setDeleteError("게시글 비밀번호가 일치하지 않습니다.");
            } else if (response.status === 404) {
                setDeleteError("게시글을 찾을 수 없습니다.");
            } else {
                setDeleteError("게시글을 삭제하지 못했습니다.");
            }
        } catch {
            setDeleteError("게시글을 삭제하지 못했습니다.");
        } finally {
            setDeleting(false);
        }
    }

    if (editing && post) {
        return (
            <PostForm
                post={post}
                onCancel={() => setEditing(false)}
                onSaved={(updatedPost) => {
                    setPost(updatedPost);
                    setEditing(false);
                    onUpdated();
                }}
            />
        );
    }

    return (
        <section>
            <button className="text-button back-button" type="button" onClick={onBack} disabled={deleting || savingComment}>
                <span aria-hidden="true">← </span>
                목록으로
            </button>

            {loading && <p role="status">게시글을 불러오는 중...</p>}
            {error && <p role="alert">{error}</p>}

            {!loading && !error && post && (
                <article className="article">
                    <h1>{post.title}</h1>
                    <div className="post-meta">
                        <span>{post.author}</span>
                        {" · "}
                        <time dateTime={post.created_at}>
                            {new Date(post.created_at).toLocaleString("ko-KR")}
                        </time>
                    </div>

                    {post.tags.length > 0 && (
                        <div className="tags">
                            {post.tags.map((tag) => (
                                <span key={tag}>#{tag}</span>
                            ))}
                        </div>
                    )}

                    <p className="post-body">{post.content}</p>

                    {confirmingDelete ? (
                        <form onSubmit={handleDelete}>
                            <fieldset disabled={deleting || savingComment}>
                                <legend>게시글을 삭제할까요? 댓글도 함께 삭제됩니다.</legend>
                                <label>비밀번호 <input name="password" type="password" required /></label>
                                <button className="danger" type="submit">{deleting ? "삭제 중…" : "삭제 확인"}</button>
                                <button type="button" onClick={() => {
                                    setConfirmingDelete(false);
                                    setDeleteError(null);
                                }}>취소</button>
                            </fieldset>
                            {deleteError && <p role="alert">{deleteError}</p>}
                        </form>
                    ) : (
                        <div>
                            <button type="button" disabled={savingComment} onClick={() => setEditing(true)}>수정</button>
                            <button type="button" disabled={savingComment} onClick={() => setConfirmingDelete(true)}>삭제</button>
                        </div>
                    )}

                    <hr />
                    <CommentSection
                        postId={postId}
                        comments={post.comments}
                        submitting={savingComment || deleting}
                        onSubmittingChange={setSavingComment}
                        onChange={(update) => {
                            setPost((current) => current && { ...current, comments: update(current.comments) });
                        }}
                    />
                </article>
            )}
        </section>
    );
}
