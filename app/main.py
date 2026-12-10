import re
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app import sequencer
from app.errors import ApiError
from app.validation import parse_event

app = FastAPI(title="Night Watch", redirect_slashes=False)


@app.middleware("http")
async def normalize_path(request: Request, call_next):
    # "/decide/" and "//decide" (base URL with a trailing slash) both reach "/decide".
    path = re.sub(r"/+", "/", request.scope["path"])
    request.scope["path"] = path.rstrip("/") or "/"
    return await call_next(request)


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
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/decide")
async def decide(request: Request) -> JSONResponse:
    # Raw body on purpose: a Pydantic model would answer bad input with FastAPI's 422.
    event = parse_event(await request.body())
    status, body = await sequencer.submit(event)
    return JSONResponse(body, status_code=status)
