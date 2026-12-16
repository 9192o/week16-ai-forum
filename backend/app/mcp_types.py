from pydantic import BaseModel, ConfigDict


class ToolFailure(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
