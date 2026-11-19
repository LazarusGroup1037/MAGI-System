"""Точка входа MAGI System (Starlette).

Запуск из корня репозитория:
    uvicorn backend.app.main:app --reload
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import config, rag
from .evaluation import run_eval
from .knowledge import TOPIC_LABEL, get_kb, reload_kb
from .llm import get_service
from .params import PARAM_META
from .pipeline import run_check
from .ratelimit import RateLimiter
from .schemas import CheckRequest

log = logging.getLogger("magi")

check_limiter = RateLimiter(limit=30, window_sec=60)
ask_limiter = RateLimiter(limit=12, window_sec=60)

CSP = (
    "default-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src https://fonts.gstatic.com; "
    "img-src 'self' data:; "
    "script-src 'self'; "
    "connect-src 'self'; "
    "object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "unknown"


def _error(message: str, status: int, **extra: Any) -> JSONResponse:
    return JSONResponse({"error": message, **extra}, status_code=status)


def _friendly(exc: ValidationError) -> str:
    first = exc.errors()[0]
    loc = [str(p) for p in first.get("loc", ())]
    if "params" in loc and loc[-1] in PARAM_META:
        return f"«{PARAM_META[loc[-1]]['label']}»: значение недопустимо или вне границ."
    msg = str(first.get("msg", "некорректные данные"))
    return msg.removeprefix("Value error, ")


async def _json_body(request: Request) -> dict[str, Any] | JSONResponse:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > config.MAX_BODY_BYTES:
        return _error("Запрос слишком большой.", 413)
    raw = await request.body()
    if len(raw) > config.MAX_BODY_BYTES:
        return _error("Запрос слишком большой.", 413)
    try:
        data = json.loads(raw or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _error("Тело запроса должно быть корректным JSON.", 400)
    if not isinstance(data, dict):
        return _error("Ожидался JSON-объект.", 400)
    return data


def _limited(limiter: RateLimiter, request: Request) -> JSONResponse | None:
    allowed, retry = limiter.allow(_client_ip(request))
    if allowed:
        return None
    response = _error("Слишком много запросов. Подождите немного и повторите.", 429, retry_after=retry)
    response.headers["Retry-After"] = str(retry)
    return response


# ------------------------------------------------------------------ обработчики


async def health(request: Request) -> Response:
    return JSONResponse({"status": "ok"})


async def meta(request: Request) -> Response:
    service = get_service()
    stats = get_kb().stats()
    return JSONResponse(
        {
            "name": config.APP_NAME,
            "version": config.VERSION,
            "commit": config.commit_sha(),
            "team": config.TEAM_NAME,
            "ai_enabled": service.status()["enabled"],
            "demo_data": any(d.get("demo") for d in stats["datasets"]),
            "unverified_data": not (
                stats["norms"]["total"] and stats["norms"]["verified"] == stats["norms"]["total"]
                and stats["materials"]["verified"] == stats["materials"]["concrete_classes"] + stats["materials"]["constants"]
            ),
            "topics": TOPIC_LABEL,
        }
    )


async def check(request: Request) -> Response:
    if (limited := _limited(check_limiter, request)) is not None:
        return limited
    body = await _json_body(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        payload = CheckRequest.model_validate(body)
    except ValidationError as exc:
        return _error(_friendly(exc), 422)
    try:
        result = await run_in_threadpool(run_check, payload)
    except Exception:
        log.exception("Сбой проверки")
        return _error("Не удалось выполнить проверку. Попробуйте ещё раз.", 500)
    return JSONResponse(result.model_dump(mode="json"))


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    use_ai: bool = True


async def ask(request: Request) -> Response:
    if (limited := _limited(ask_limiter, request)) is not None:
        return limited
    body = await _json_body(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        payload = AskRequest.model_validate(body)
    except ValidationError:
        return _error("Вопрос должен быть от 3 до 1000 символов.", 422)
    try:
        result = await run_in_threadpool(rag.ask, get_service(), get_kb(), payload.question.strip(), payload.use_ai)
    except Exception:
        log.exception("Сбой ответа по нормам")
        return _error("Не удалось ответить на вопрос. Попробуйте ещё раз.", 500)
    return JSONResponse(result)


async def kb_stats(request: Request) -> Response:
    return JSONResponse(get_kb().stats())


async def kb_norms(request: Request) -> Response:
    kb = get_kb()
    query = request.query_params.get("q", "").strip()[:200]
    topic = request.query_params.get("topic") or None
    if query:
        rows = kb.search(query, k=50, topic=topic)
    else:
        rows = [e for e in kb.norms if not topic or e.get("topic") == topic]
    return JSONResponse({"norms": rows, "topics": TOPIC_LABEL, "total": len(kb.norms)})


async def kb_materials(request: Request) -> Response:
    return JSONResponse(get_kb().materials)


async def kb_prices(request: Request) -> Response:
    kb = get_kb()
    return JSONResponse({"items": kb.prices, "consumption": kb.consumption})


async def ai_status(request: Request) -> Response:
    return JSONResponse(get_service().status())


async def evaluation(request: Request) -> Response:
    try:
        result = await run_in_threadpool(run_eval)
    except Exception:
        log.exception("Сбой оценки качества")
        return _error("Не удалось выполнить оценку качества.", 500)
    return JSONResponse(result)


async def kb_reload(request: Request) -> Response:
    """Перечитать data/ без перезапуска. Доступно только локально (127.0.0.1)."""
    if _client_ip(request) not in ("127.0.0.1", "::1"):
        return _error("Недоступно.", 404)
    return JSONResponse(reload_kb().stats())


async def index(request: Request) -> Response:
    return FileResponse(config.FRONTEND_DIR / "index.html")


async def not_found(request: Request, exc: Exception) -> Response:
    if request.url.path.startswith("/api/"):
        return _error("Такого адреса нет.", 404)
    return FileResponse(config.FRONTEND_DIR / "index.html", status_code=200)


# ------------------------------------------------------------------ защита


class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        else:
            response.headers["Cache-Control"] = "no-cache"
        return response


@asynccontextmanager
async def lifespan(app: Starlette):
    kb = get_kb()
    if kb.problems:
        log.warning("Проблемы в данных: %s", "; ".join(kb.problems))
    yield


routes = [
    Route("/", index),
    Route("/api/health", health),
    Route("/api/meta", meta),
    Route("/api/check", check, methods=["POST"]),
    Route("/api/ask", ask, methods=["POST"]),
    Route("/api/kb/stats", kb_stats),
    Route("/api/kb/norms", kb_norms),
    Route("/api/kb/materials", kb_materials),
    Route("/api/kb/prices", kb_prices),
    Route("/api/kb/reload", kb_reload, methods=["POST"]),
    Route("/api/ai/status", ai_status),
    Route("/api/eval", evaluation),
    Mount("/static", StaticFiles(directory=config.FRONTEND_DIR), name="static"),
]

app = Starlette(
    routes=routes,
    middleware=[Middleware(SecurityHeaders)],
    exception_handlers={404: not_found},
    lifespan=lifespan,
)
