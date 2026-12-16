EMBED_MODEL = "intfloat/multilingual-e5-small"
TARGET_TOKENS = 300     # chunk 목표크기
MAX_TOKENS = 465        # 상한 = 512 - 특수토큰 2 - 머릿말(passage:) 2 - 머릿말 최대 43

# 검색 (측정: experiments/threshold_test.py)
SEARCH_CHUNKS = 20      # 먼저 가져올 chunk 수 (한 글이 독차지해도 다른 글이 들어올 만큼)
TOP_POSTS = 3           # context에 넣을 글 수
CHUNKS_PER_POST = 2     # 글마다 context에 넣을 chunk 수
MIN_MARGIN = 0.04       # 1등 - 중앙값이 이보다 작으면 LLM 안 부르고 근거 부족