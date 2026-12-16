import { useState, useEffect } from "react";
import type { SubmitEvent } from "react";
import type { PostSummary } from "../types/post";

interface PostListProps {
    onSelectPost: (postId: number) => void;
    refreshVersion: number;
}

export function PostList({ onSelectPost, refreshVersion }: PostListProps) {
    const [posts, setPosts] = useState<PostSummary[]>([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [query, setQuery] = useState("");

    function handleSearch(event: SubmitEvent<HTMLFormElement>) {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        const params = new URLSearchParams();
        const keyword = String(fields.get("q")).trim();
        const tag = String(fields.get("tag")).trim();

        if (keyword) {
            params.set("q", keyword);
            params.set("scope", String(fields.get("scope")));
        }
        if (tag) params.set("tag", tag);

        setQuery(params.toString());
    }

    useEffect(() => {
        const controller = new AbortController();

        async function fetchPosts() {
            try {
                setLoading(true);
                setError(null);

                const url = query ? `/api/posts?${query}` : "/api/posts";
                const response = await fetch(url, { signal: controller.signal });
                if (!response.ok) {
                    throw new Error(`게시글을 불러오지 못했습니다. (${response.status})`);
                }

                const data: PostSummary[] = await response.json();
                setPosts(data);
            }
            catch (error) {
                if (!controller.signal.aborted) {
                    setError(error instanceof Error ? error.message : "알 수 없는 오류");
                }
            }
            finally {
                if (!controller.signal.aborted) setLoading(false);
            }
        }

        fetchPosts();
        return () => controller.abort();
    }, [query, refreshVersion]);

    return (
        <>
            <form id="post-filters" className="post-filters" onSubmit={handleSearch} onReset={() => setQuery("")}>
                <label>
                    검색 범위{" "}
                    <select name="scope" defaultValue="all">
                        <option value="all">제목 또는 본문</option>
                        <option value="title">제목</option>
                        <option value="content">본문</option>
                    </select>
                </label>
                <label>
                    검색어 <input name="q" type="search" placeholder="제목이나 본문에서 찾기" />
                </label>
                <label>
                    태그 <input name="tag" placeholder="예: python" />
                </label>
                <button type="submit">검색</button>
            </form>

            <div className="list-heading">
                <h2 id="post-list-heading">{query ? "검색 결과" : "최근 게시글"}</h2>
                {query && <button className="text-button" type="reset" form="post-filters">필터 초기화</button>}
            </div>
            {loading && <p role="status">게시글을 불러오는 중...</p>}
            {error && <p role="alert">{error}</p>}
            {!loading && !error && posts.length === 0 && (
                <p role="status">{query ? "검색 결과가 없습니다." : "등록된 게시글이 없습니다."}</p>
            )}
            {!loading && !error && posts.length > 0 && (
                <ul className="post-list">
                    {posts.map((post) => (
                        <li key={post.id}>
                            <button className="post-title text-button" type="button" onClick={() => onSelectPost(post.id)}>
                                {post.title}
                            </button>
                            <div className="post-meta">
                                <span>{post.author}</span>
                                {" · "}
                                <time dateTime={post.created_at}>
                                    {new Date(post.created_at).toLocaleDateString("ko-KR")}
                                </time>
                            </div>
                            {post.tags.length > 0 && (
                                <div className="tags">
                                    {post.tags.map((tag) => (
                                        <span key={tag}>#{tag}</span>
                                    ))}
                                </div>
                            )}
                        </li>
                    ))}
                </ul>
            )}
        </>
    );
}
