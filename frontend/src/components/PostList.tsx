import { useState, useEffect } from "react";
import { PostSummary } from "../types/post";

interface PostListProps {
    onSelectPost: (postId: number) => void;
}

export function PostList({ onSelectPost }: PostListProps) {
    const [posts, setPosts] = useState<PostSummary[]>([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        const controller = new AbortController();

        async function fetchPosts() {
            try {
                setLoading(true);
                setError(null);

                const response = await fetch("/api/posts", { signal: controller.signal });
                if (!response.ok) {
                    throw new Error(`게시글을 불러오지 못했습니다. (${response.status})`);
                }

                const data: PostSummary[] = await response.json();
                setPosts(data);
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

        fetchPosts();
        return () => controller.abort();
    }, []);

    if (loading) return <p>불러오는 중...</p>;
    if (error) return <p>{error}</p>;
    if (posts.length === 0) return <p>등록된 게시글이 없습니다.</p>;

    return (
        <ul>
            {posts.map((post) => (
                <li key={post.id}>
                    <button type="button" onClick={() => onSelectPost(post.id)}>{post.title}</button>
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
                </li>
            ))}
        </ul>
    );
}