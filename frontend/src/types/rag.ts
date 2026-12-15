export interface SourceExcerpt {
    post_id: number;
    post_title: string;
    comment_id: number | null;
    excerpt: string;
}

export interface SearchResponse {
    mode: "semantic" | "keyword";
    fallback_reason: "index_preparing" | "model_unavailable" | "model_timeout" | null;
    results: { post_id: number; post_title: string; excerpts: SourceExcerpt[] }[];
}
