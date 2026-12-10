class ApiError(Exception):
    """An error answer: HTTP status plus {"error": code} (Problem Statement §8.4)."""

    def __init__(self, status: int, code: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code


def missing() -> ApiError:
    return ApiError(400, "MISSING_FIELD")


def invalid() -> ApiError:
    return ApiError(400, "INVALID_FIELD")
