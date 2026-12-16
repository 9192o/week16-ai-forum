export interface CommentDetail {
  id: number;
  post_id: number;
  author: string;
  content: string;
  created_at: string;
}

export interface PostSummary {
  id: number;
  title: string;
  author: string;
  tags: string[];
  created_at: string;
}

export interface PostDetail extends PostSummary {
  content: string;
  comments: CommentDetail[];
}
