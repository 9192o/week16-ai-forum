"""AI 게시판 도우미 - Flask 진입점.

실행: .venv\\Scripts\\python app.py  →  http://localhost:5000
화면은 static/ 의 HTML 파일이고, 화면이 fetch 로 /api/... 를 부른다.
"""
import os

from flask import Flask, jsonify

from routes.posts import bp as posts_bp

# static_url_path="" : static/post.html 을 /post.html 주소로 바로 연다
app = Flask(__name__, static_folder="static", static_url_path="")
app.json.ensure_ascii = False  # 응답 JSON의 한글을 \uXXXX 로 바꾸지 않는다

app.register_blueprint(posts_bp)
# Day 3: /api/rag/ask, Day 5: /api/agent/run 블루프린트를 여기 등록한다


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.errorhandler(404)
def not_found(e):
    return jsonify({"error": "요청한 주소가 없습니다"}), 404


@app.errorhandler(500)
def server_error(e):
    return jsonify({"error": "서버 오류가 발생했습니다"}), 500


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=os.environ.get("FLASK_DEBUG", "1") == "1")
