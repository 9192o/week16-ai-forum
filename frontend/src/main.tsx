import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { PostDetail } from "./components/PostDetail";
import { PostForm } from "./components/PostForm";
import { PostList } from "./components/PostList";
import { RagPanel } from "./components/RagPanel";

function App() {
  const [selectedPostId, setSelectedPostId] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const [listRefreshVersion, setListRefreshVersion] = useState(0);
  const [notice, setNotice] = useState("");
  const [status, setStatus] = useState(
    "API와 SQLite 연결을 확인하는 중입니다.",
  );

  useEffect(() => {
    async function checkConnection() {
      try {
        const response = await fetch("/api/health");
        if (!response.ok) throw new Error(`HTTP ${response.status}`);

        const data = await response.json();
        if (data.status !== "ok") throw new Error("Unexpected health response");

        setStatus("API와 SQLite에 연결되었습니다.");
      } catch {
        setStatus(
          "API에 연결하지 못했습니다. 백엔드 실행 상태를 확인한 뒤 새로고침하세요.",
        );
      }
    }

    void checkConnection();
  }, []);

  function refreshList(message: string) {
    setListRefreshVersion((version) => version + 1);
    setNotice(message);
  }

  function openPost(id: number) {
    setNotice("");
    setSelectedPostId(id);
  }

  return (
    <main>
      <h1>AI 게시판</h1>
      <p role="status">{status}</p>
      {notice && <p role="status">{notice}</p>}
      <div hidden={creating || selectedPostId !== null}>
        <RagPanel onSelectPost={openPost} />
        <button type="button" onClick={() => { setNotice(""); setCreating(true); }}>
          글쓰기
        </button>
        <PostList
          onSelectPost={openPost}
          refreshVersion={listRefreshVersion}
        />
      </div>
      {creating && (
        <PostForm
          onCancel={() => setCreating(false)}
          onSaved={(post) => {
            setCreating(false);
            setSelectedPostId(post.id);
            refreshList("게시글을 작성했습니다.");
          }}
        />
      )}
      {selectedPostId !== null && (
        <PostDetail
          key={selectedPostId}
          postId={selectedPostId}
          onBack={() => setSelectedPostId(null)}
          onUpdated={() => refreshList("게시글을 수정했습니다.")}
          onDeleted={() => {
            setSelectedPostId(null);
            refreshList("게시글을 삭제했습니다.");
          }}
        />
      )}
    </main>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
