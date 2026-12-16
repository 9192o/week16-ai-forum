from typing import Annotated
from urllib.parse import unquote

from fastapi import Header, HTTPException

from ..forum.passwords import verify_password

ResourcePasswordHeader = Annotated[
    str | None,
    Header(
        alias="Resource-Password",
        description=(
            "작성할 때 설정한 비밀번호를 UTF-8로 퍼센트 인코딩한 값입니다. "
            "예를 들어 JavaScript에서는 encodeURIComponent를 사용합니다. "
            "대상이 존재할 때 이 헤더를 생략하면 403을 반환합니다."
        ),
        examples=["example-password"],
    ),
]


def require_resource_password(
    encoded_password: str | None, stored_password_hash: str
) -> None:
    if not encoded_password:
        raise HTTPException(status_code=403, detail="Invalid password")

    try:
        password = unquote(encoded_password, encoding="utf-8", errors="strict")
    except UnicodeDecodeError:
        raise HTTPException(status_code=403, detail="Invalid password") from None

    if not verify_password(password, stored_password_hash):
        raise HTTPException(status_code=403, detail="Invalid password")
