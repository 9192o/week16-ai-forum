import { useState, useEffect } from "react";
import type { PostDetail as PostDetailData } from "../types/post";

interface PostDetailProps {
    postId: number,
    onBack: () => void;
}

export function PostDetail({ postId, onBack }: PostDetailProps) {
    const [post, setPost] = useState<PostDetailData | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);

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

    return (
        <section>
            <button type="button" onClick={onBack}>
                목록으로
            </button>

            {loading && <p role="status">게시글을 불러오는 중...</p>}
            {error && <p role="alert">{error}</p>}

            {!loading && !error && post && (
                <article>
                    <h2>{post.title}</h2>
                    <div>
                        <span>{post.author}</span>
                        {" · "}
                        <time dateTime={post.created_at}>
                            {new Date(post.created_at).toLocaleString("ko-KR")}
                        </time>
                    </div>

                    {post.tags.length > 0 && (
                        <div>
                            {post.tags.map((tag) => (
                                <span key={tag}>#{tag} </span>
                            ))}
                        </div>
                    )}

                    <p style={{ whiteSpace: "pre-wrap" }}>{post.content}</p>

                    <hr />
                    <h3>댓글 ({post.comments.length})</h3>
                    {post.comments.length === 0 ? (
                        <p>아직 댓글이 없습니다.</p>
                    ) : (
                        <ul>
                            {post.comments.map((comment) => (
                                <li key={comment.id}>
                                    <div>
                                        <strong>{comment.author}</strong>
                                        {" · "}
                                        <time dateTime={comment.created_at}>
                                            {new Date(comment.created_at).toLocaleString("ko-KR")}
                                        </time>
                                    </div>
                                    <p style={{ whiteSpace: "pre-wrap" }}>{comment.content}</p>
                                </li>
                            ))}
                        </ul>
                    )}
                </article>
            )}
        </section>
    );
}
