import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { PostDetail } from "./components/PostDetail";
import { PostForm } from "./components/PostForm";
import { PostList } from "./components/PostList";
import { RagPanel } from "./components/RagPanel";
import "./forum.css";

function App() {
  const [selectedPostId, setSelectedPostId] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const [listRefreshVersion, setListRefreshVersion] = useState(0);
  const [notice, setNotice] = useState("");
  const [connectionError, setConnectionError] = useState(false);
  const helperDialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    async function checkConnection() {
      try {
        const response = await fetch("/api/health");
        if (!response.ok) throw new Error(`HTTP ${response.status}`);

        const data = await response.json();
        if (data.status !== "ok") throw new Error("Unexpected health response");
      } catch {
        setConnectionError(true);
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
    window.scrollTo(0, 0);
  }

  const browsing = !creating && selectedPostId === null;

  return (
    <>
      <header className="site-header">
        <div className="site-header-inner">
          <div className="wordmark"><span aria-hidden="true">&gt;_</span> 코드게시판</div>
          {browsing && (
            <div className="header-actions">
              <button type="button" aria-haspopup="dialog" aria-controls="forum-helper" onClick={() => helperDialog.current?.showModal()}>
                게시판 도우미
              </button>
              <button className="primary" type="button" onClick={() => {
                setNotice("");
                setCreating(true);
                window.scrollTo(0, 0);
              }}>
                <span aria-hidden="true">＋</span> 글쓰기
              </button>
            </div>
          )}
        </div>
      </header>
      <main className="page">
        {connectionError && <p role="alert">서버에 연결하지 못했습니다. 실행 상태를 확인한 뒤 새로고침해 주세요.</p>}
        {notice && <p className="notice" role="status">{notice}</p>}
        <div hidden={!browsing}>
          <header className="board-header">
            <h1>개발 Q&A</h1>
            <p>코드에서 막힌 곳을 묻고, 해결한 방법을 나누는 익명 게시판입니다.</p>
          </header>
          <section aria-labelledby="post-list-heading">
            <PostList onSelectPost={openPost} refreshVersion={listRefreshVersion} />
          </section>
        </div>
        <div className="reading-view" hidden={browsing}>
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
        </div>
      </main>
      <dialog id="forum-helper" className="helper-dialog" ref={helperDialog} aria-labelledby="helper-heading" closedby="any">
        <header className="helper-header">
          <h2 id="helper-heading">게시판 도우미</h2>
          <button type="button" onClick={() => helperDialog.current?.close()}>닫기</button>
        </header>
        <RagPanel onSelectPost={(id) => {
          helperDialog.current?.close();
          openPost(id);
        }} />
      </dialog>
    </>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
