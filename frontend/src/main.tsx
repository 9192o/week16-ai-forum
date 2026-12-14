import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { PostDetail } from "./components/PostDetail";
import { PostList } from "./components/PostList";

function App() {
  const [selectedPostId, setSelectedPostId] = useState<number | null>(null);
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

  return (
    <main>
      <h1>AI 게시판</h1>
      <p role="status">{status}</p>
      <div hidden={selectedPostId !== null}>
        <PostList onSelectPost={setSelectedPostId} />
      </div>
      {selectedPostId !== null && (
        <PostDetail
          postId={selectedPostId}
          onBack={() => setSelectedPostId(null)}
        />
      )}
    </main>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
