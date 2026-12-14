"""환경 변수를 한곳에서 읽는다.

왜 따로 두나: API 키·모델 이름·DB 경로를 코드 여기저기서 os.environ으로 읽으면
어떤 값이 필요한지 한눈에 안 보인다. 이 파일만 보면 프로젝트가 쓰는 설정이 다 보인다.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

# .env는 커밋하지 않는다(키가 들어 있음). `flask run`뿐 아니라 seed 스크립트·테스트에서도
# 같은 값을 쓰도록 여기서 직접 읽는다.
load_dotenv(BASE_DIR / ".env")

# DB 파일 위치. 상대 경로면 프로젝트 폴더 기준으로 바꾼다(어디서 실행해도 같은 파일을 보게).
_db_path = Path(os.getenv("DATABASE_PATH", "instance/board.db"))
DATABASE_PATH = _db_path if _db_path.is_absolute() else BASE_DIR / _db_path

# LLM·임베딩 (4단계에서 사용). 키가 없어도 1~3단계는 돌아가야 하므로 여기서는 빈 값 허용.
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_CHAT_MODEL = os.getenv("OPENAI_CHAT_MODEL", "")
OPENAI_EMBEDDING_MODEL = os.getenv("OPENAI_EMBEDDING_MODEL", "")
