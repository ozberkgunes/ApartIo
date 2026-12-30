import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from . import models  # noqa: F401 — model tablolarının kaydı için
from .auth import AuthRedirect
from .config import REMINDERS_ENABLED, TRUSTED_PROXIES
from .database import Base, SessionLocal, engine
from .services import reminders as reminder_service
from .routers import (
    account,
    announcements,
    auth,
    dashboard,
    documents,
    dues,
    finance,
    invites,
    messages,
    notifications,
    reports,
    residents,
    setup,
    staff,
    structure,
    tasks,
    tickets,
    users,
)
from .templating import templates


def _run_reminders_once() -> None:
    db = SessionLocal()
    try:
        reminder_service.send_due_reminders(db)
    finally:
        db.close()


async def _reminder_loop() -> None:
    await asyncio.sleep(reminder_service.REMINDER_STARTUP_DELAY_SECONDS)
    while True:
        try:
            await asyncio.to_thread(_run_reminders_once)
        except Exception:  # zamanlayıcı tek hatayla ölmesin
            logging.getLogger("apartio.reminders").exception("Hatırlatma turu başarısız")
        await asyncio.sleep(reminder_service.REMINDER_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    reminder_task = asyncio.create_task(_reminder_loop()) if REMINDERS_ENABLED else None
    yield
    if reminder_task:
        reminder_task.cancel()
        with suppress(asyncio.CancelledError):
            await reminder_task


class CachedStaticFiles(StaticFiles):
    """Kütüphanelerin dosya adında sürüm var: tarayıcı kalıcı saklar. Bizim CSS/JS her seferinde
    değişti mi diye sorulur (değişmediyse 304), böylece güncelleme sonrası eski dosya kalmaz."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code in (200, 304):
            vendor = path.replace("\\", "/").startswith("vendor/")
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if vendor else "no-cache"
            if path == "sw.js":
                response.headers["Service-Worker-Allowed"] = "/"  # /static altında durur, bütün sayfalarda çalışır
        return response


app = FastAPI(title="Apartio", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=6)
app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=TRUSTED_PROXIES)
app.mount("/static", CachedStaticFiles(directory=str(Path(__file__).parent / "static")), name="static")

app.include_router(auth.router)
app.include_router(account.router)
app.include_router(dashboard.router)
app.include_router(users.router)
app.include_router(structure.router)
app.include_router(setup.router)
app.include_router(residents.router)
app.include_router(invites.router)
app.include_router(dues.router)
app.include_router(finance.router)
app.include_router(announcements.router)
app.include_router(tickets.router)
app.include_router(staff.router)
app.include_router(tasks.router)
app.include_router(messages.router)
app.include_router(notifications.router)
app.include_router(documents.router)
app.include_router(reports.router)


@app.exception_handler(AuthRedirect)
async def auth_redirect_handler(request: Request, exc: AuthRedirect):
    return RedirectResponse("/login", status_code=303)


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    return templates.TemplateResponse(
        request,
        "error.html",
        {"user": None, "status_code": exc.status_code, "detail": exc.detail},
        status_code=exc.status_code,
    )
