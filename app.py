import os

from flask import Flask, jsonify

from routes.posts import bp as posts_bp
from routes.rag import bp as rag_bp
from rag.embedder import warm_up

app = Flask(__name__, static_folder="static", static_url_path="")
app.json.ensure_ascii = False

app.register_blueprint(posts_bp)
app.register_blueprint(rag_bp) 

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
    debug = os.environ.get("FLASK_DEBUG", "1") == "1"
    # 실제 서버에서만 예열
    if not debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        warm_up()
    app.run(host="127.0.0.1", port=5000, debug=debug)
