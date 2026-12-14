"""MySQL persistence layer."""

from logger import ErrorCode


class DatabaseError(RuntimeError):
    def __init__(self, error_code: ErrorCode, message: str) -> None:
        self.error_code = error_code.value
        self.message = message
        super().__init__(message)

    def as_dict(self) -> dict[str, str]:
        return {"error_code": self.error_code, "message": self.message}
