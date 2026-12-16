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

export interface AskResponse {
    status: "answered" | "partial" | "insufficient_evidence";
    items: {
        kind: "explanation" | "cause" | "solution" | "code_example";
        text: string;
        excerpts: SourceExcerpt[];
    }[];
    message: string | null;
}
