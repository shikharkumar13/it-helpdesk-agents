"""
The web app: the page, the API, the password and the limits.

Run it on your computer:  uvicorn app.main:app --reload
"""

import logging
import os
import secrets
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, Field

from app import desk, tracing
from app.tracing import error_kinds

MAX_MESSAGE = 2000      # characters
MAX_BODY = 20_000       # bytes, checked before the request is read
DAILY_LIMIT = 50        # messages a day, for everyone together
TRACE_SECONDS = 5       # how long a reply may wait for its traces to be sent

USERNAME = os.getenv("APP_USERNAME") or "helpdesk"
PASSWORD = os.getenv("APP_PASSWORD")
if not PASSWORD:
    raise RuntimeError("APP_PASSWORD is not set. The app will not start without a password.")

# Only our own lines reach the log. CrewAI's errors can contain the whole employee message.
log = logging.getLogger("it_helpdesk")
log.setLevel(logging.INFO)
handler = logging.StreamHandler()
handler.addFilter(logging.Filter("it_helpdesk"))
logging.basicConfig(handlers=[handler], format="%(asctime)s %(levelname)s %(message)s")


tracing.start()  # does nothing without the Langfuse keys


@asynccontextmanager
async def lifespan(app):
    yield
    tracing.finish(TRACE_SECONDS)  # the server is stopping, so send the traces that are still waiting


app = FastAPI(title="IT Helpdesk", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


# ---------------------------------------------------------------- Password

def check_password(login: HTTPBasicCredentials = Depends(HTTPBasic())):
    # compare_digest takes the same time for every wrong password, so timing gives nothing away
    right_name = secrets.compare_digest(login.username.encode(), USERNAME.encode())
    right_password = secrets.compare_digest(login.password.encode(), PASSWORD.encode())
    if not (right_name and right_password):
        raise HTTPException(401, "Wrong username or password.", {"WWW-Authenticate": "Basic"})


LOGIN = [Depends(check_password)]


# ---------------------------------------------------------------- Limits

class DailyLimit:
    """Counts messages in memory. The count starts again each day (UTC) and on every restart."""

    def __init__(self):
        self.day, self.count, self.lock = None, 0, threading.Lock()

    def take(self):
        """Use up one message. Returns False if there are none left today."""
        with self.lock:
            today = datetime.now(timezone.utc).date()
            if today != self.day:
                self.day, self.count = today, 0
            if self.count >= DAILY_LIMIT:
                return False
            self.count += 1
            return True


daily_limit = DailyLimit()


@app.middleware("http")
async def refuse_large_requests(request: Request, call_next):
    if request.method == "POST":
        size = request.headers.get("content-length", "")
        if not size.isdecimal():
            return JSONResponse({"detail": "The request must state its size."}, 411)
        if int(size) > MAX_BODY:
            return JSONResponse({"detail": "The request is too large."}, 413)
    return await call_next(request)


@app.exception_handler(RequestValidationError)
async def invalid_input(request, error):
    """A plain message. FastAPI's own version would repeat the employee's message."""
    return JSONResponse({"detail": "Please give a valid email address and a message of "
                                   f"1 to {MAX_MESSAGE:,} characters."}, 422)


# ---------------------------------------------------------------- Addresses

class Ticket(BaseModel):
    email: str = Field(max_length=254, pattern=r"^\s*[^@\s]+@[^@\s]+\s*$")
    message: str = Field(max_length=MAX_MESSAGE, pattern=r"\S")


@app.get("/health", response_class=PlainTextResponse)
def health():
    return "ok"


@app.get("/", dependencies=LOGIN)
def page():
    # no-cache: the browser may keep the page, but must check for a newer one before showing it
    return FileResponse(Path(__file__).parent / "page.html", headers={"Cache-Control": "no-cache"})


@app.get("/openapi.json", dependencies=LOGIN, include_in_schema=False)
def api_description():
    return app.openapi()


@app.get("/docs", dependencies=LOGIN, include_in_schema=False)
def api_docs():
    return get_swagger_ui_html(openapi_url="/openapi.json", title="IT Helpdesk API")


@app.post("/api/tickets", dependencies=LOGIN)
def create_ticket(ticket: Ticket):
    if not daily_limit.take():
        raise HTTPException(429, "The daily limit has been reached. Please try again tomorrow.")
    started = time.monotonic()
    try:
        result = desk.handle_ticket(ticket.email.strip(), ticket.message.strip())
    except Exception as e:  # OpenAI is down, wrong key, time limit, ...
        log.error("ticket failed: %s after %.1f s", error_kinds(e), time.monotonic() - started)
        raise HTTPException(503, "The assistant is not available right now. Please try again later.")
    finally:
        tracing.finish(TRACE_SECONDS)  # Cloud Run can cut the CPU after the reply
    log.info("ticket %s: topics=%s tools=%s time=%.1f s", result["status"],
             ",".join(result["topics"]) or "none", ",".join(result["tools"]) or "none",
             time.monotonic() - started)
    return result
