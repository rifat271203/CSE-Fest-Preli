import re
from contextlib import asynccontextmanager
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app import sequencer
from app.errors import ApiError
from app.validation import parse_event


@asynccontextmanager
async def lifespan(app: FastAPI):
    sequencer.open_journal()  # restore the nights a restart would otherwise lose
    yield


app = FastAPI(title="Night Watch", redirect_slashes=False, lifespan=lifespan)


class NormalizePath:
    """Plain ASGI middleware: cheaper than @app.middleware("http"), which wraps every request in a task."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        # "/decide/" and "//decide" (base URL with a trailing slash) both reach "/decide".
        if scope["type"] == "http":
            scope["path"] = re.sub(r"/+", "/", scope["path"]).rstrip("/") or "/"
        await self.app(scope, receive, send)


app.add_middleware(NormalizePath)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse({"error": HTTPStatus(exc.status_code).name}, status_code=exc.status_code)


@app.exception_handler(ApiError)
async def api_error(request: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse({"error": exc.code}, status_code=exc.status)


@app.exception_handler(Exception)
async def server_error(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse({"error": "INTERNAL_ERROR"}, status_code=500)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/decide")
async def decide(request: Request) -> JSONResponse:
    # Raw body on purpose: a Pydantic model would answer bad input with FastAPI's 422.
    event = parse_event(await request.body())
    status, body = await sequencer.submit(event)
    return JSONResponse(body, status_code=status)
